'''
UserDatabaseAdapter.py

Implements the UserRepository port: stores User() information in the user_db Postgres database
(users and security_questions tables, see Database/init/02-user-db-schema.sql).
'''
import psycopg
from psycopg.errors import UniqueViolation

from CommonErrors.Errors import ConflictError
from UserLogin.domain.User import User

_HASH_PREFIX = "scrypt"
_PENDING_VERIFICATION_MIGRATION = """
    ALTER TABLE users
        ADD COLUMN IF NOT EXISTS pending_email TEXT,
        ADD COLUMN IF NOT EXISTS pending_code_hash BYTEA,
        ADD COLUMN IF NOT EXISTS pending_expiry TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS pending_attempts INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS pending_last_sent_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS pending_codes_issued INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS pending_window_started_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS security_answers_verifier BYTEA NOT NULL DEFAULT ''
"""
# RQ6/RQ9/RQ12: phone binding (mirrors the email pending-verification columns above, its own slot), the
# lifetime wrong-security-answer counter, and the half-hold flag.
_IDENTITY_MIGRATION = """
    ALTER TABLE users
        ADD COLUMN IF NOT EXISTS phone_number TEXT,
        ADD COLUMN IF NOT EXISTS pending_phone TEXT,
        ADD COLUMN IF NOT EXISTS pending_phone_code_hash BYTEA,
        ADD COLUMN IF NOT EXISTS pending_phone_expiry TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS pending_phone_attempts INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS pending_phone_last_sent_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS pending_phone_codes_issued INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS pending_phone_window_started_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS security_question_attempts INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS on_hold BOOLEAN NOT NULL DEFAULT false
"""
# RQ1 (strict): self-healing, like the migration above -- lets an existing deployment (whose empty volume
# already ran the old 02-user-db-schema.sql) pick up pending_registrations without a `docker compose down -v`.
_PENDING_REGISTRATIONS_MIGRATION = """
    CREATE TABLE IF NOT EXISTS pending_registrations (
        username                   TEXT PRIMARY KEY,
        email                      TEXT NOT NULL,
        password_hash              TEXT NOT NULL,
        pending_code_hash          BYTEA NOT NULL,
        pending_expiry             TIMESTAMPTZ NOT NULL,
        pending_attempts           INTEGER NOT NULL DEFAULT 0,
        pending_last_sent_at       TIMESTAMPTZ NOT NULL,
        pending_codes_issued       INTEGER NOT NULL DEFAULT 1,
        pending_window_started_at  TIMESTAMPTZ NOT NULL,
        created_at                 TIMESTAMPTZ NOT NULL DEFAULT now()
    )
"""


# password_hash is a TEXT column: "scrypt$<salt hex>$<hash hex>". Only the hash is stored, never the password.
def encodePasswordHash(salt: bytes, passwordHash: bytes) -> str:
    return f"{_HASH_PREFIX}${salt.hex()}${passwordHash.hex()}"


def decodePasswordHash(stored: str) -> tuple:
    prefix, saltHex, hashHex = stored.split("$")
    if prefix != _HASH_PREFIX:
        raise ValueError("Unsupported password hash format.")
    return bytes.fromhex(saltHex), bytes.fromhex(hashHex)


class UserDatabaseAdapter:
    def __init__(self, connectionString: str):
        self.connectionString = connectionString
        self._conn = None

    # autocommit: every statement takes effect immediately.
    def connect(self):
        if self._conn is None or self._conn.closed:
            conn = psycopg.connect(self.connectionString, autocommit=True)
            try:
                conn.execute(_PENDING_VERIFICATION_MIGRATION)
                conn.execute(_PENDING_REGISTRATIONS_MIGRATION)
                conn.execute(_IDENTITY_MIGRATION)
            except Exception:
                conn.close()
                raise
            self._conn = conn
        return self._conn

    def disconnect(self):
        if self._conn is not None and not self._conn.closed:
            self._conn.close()

    def add(self, user: User):
        conn = self.connect()
        salt, passwordHash = user.getPasswordHash()
        stored = encodePasswordHash(salt, passwordHash) if user.hasPassword() else None
        try:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO users (username, email, password_hash, encrypt_choice, security_answers_verifier) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (user.getUsername(), user.getEmail(), stored, user.getEncryptChoice(),
                     user.getSecurityAnswersVerifier()),
                )
                for question, qa in user.getSecurityQuestions().items():
                    conn.execute(
                        "INSERT INTO security_questions (username, question, salt, answer_hash) VALUES (%s, %s, %s, %s)",
                        (user.getUsername(), question, qa["salt"], qa["answerHash"]),
                    )
        except UniqueViolation:
            # username is the PRIMARY KEY and email is UNIQUE -- either can collide.
            raise ConflictError("That username or email is already in use.")

    # Returns a User with its password hash, security questions and pending email verification loaded, or
    # None if it doesn't exist.
    def get(self, username: str):
        conn = self.connect()
        row = conn.execute(
            "SELECT username, email, password_hash, encrypt_choice, "
            "pending_email, pending_code_hash, pending_expiry, pending_attempts, "
            "pending_last_sent_at, pending_codes_issued, pending_window_started_at, "
            "security_answers_verifier, phone_number, "
            "pending_phone, pending_phone_code_hash, pending_phone_expiry, pending_phone_attempts, "
            "pending_phone_last_sent_at, pending_phone_codes_issued, pending_phone_window_started_at, "
            "security_question_attempts, on_hold "
            "FROM users WHERE username = %s", (username,)
        ).fetchone()
        if row is None:
            return None
        (dbUsername, email, stored, encryptChoice,
         pendingEmail, pendingCodeHash, pendingExpiry, pendingAttempts,
         lastSentAt, codesIssued, windowStartedAt, securityAnswersVerifier, phoneNumber,
         pendingPhone, pendingPhoneCodeHash, pendingPhoneExpiry, pendingPhoneAttempts,
         phoneLastSentAt, phoneCodesIssued, phoneWindowStartedAt,
         securityQuestionAttempts, onHold) = row
        user = User(dbUsername, email)
        user.setEncryptChoice(encryptChoice)
        if stored:
            user.setPasswordHash(*decodePasswordHash(stored))
        if pendingEmail is not None or lastSentAt is not None or codesIssued:
            user.loadPendingVerification(pendingEmail, bytes(pendingCodeHash or b""), pendingExpiry,
                                         pendingAttempts, lastSentAt, codesIssued, windowStartedAt)
        if securityAnswersVerifier:
            user.setSecurityAnswersVerifier(bytes(securityAnswersVerifier))
        for question, salt, answerHash in conn.execute(
            "SELECT question, salt, answer_hash FROM security_questions WHERE username = %s", (username,)
        ).fetchall():
            user.setSecurityAnswerHash(question, bytes(salt), bytes(answerHash))
        user.phoneNumber = phoneNumber
        if pendingPhone is not None or phoneLastSentAt is not None or phoneCodesIssued:
            user.loadPendingPhoneVerification(pendingPhone, bytes(pendingPhoneCodeHash or b""), pendingPhoneExpiry,
                                              pendingPhoneAttempts, phoneLastSentAt, phoneCodesIssued,
                                              phoneWindowStartedAt)
        user.loadSecurityQuestionAttempts(securityQuestionAttempts)
        user.loadOnHold(onHold)
        return user

    # Usernames and emails are unique ignoring case. Returns the stored username, or None.
    def findUsername(self, identifier: str):
        column = "email" if "@" in identifier else "username"
        row = self.connect().execute(
            f"SELECT username FROM users WHERE lower({column}) = lower(%s)", (identifier,)
        ).fetchone()
        return row[0] if row else None

    # The username itself is never updated -- it is the primary key every other table references.
    def update(self, username: str, email: str = None, encryptChoice: bool = None, onHold: bool = None):
        conn = self.connect()
        try:
            if email is not None:
                conn.execute("UPDATE users SET email = %s WHERE username = %s", (email, username))
        except UniqueViolation:
            raise ConflictError("That email is already in use.")
        if encryptChoice is not None:
            conn.execute("UPDATE users SET encrypt_choice = %s WHERE username = %s", (encryptChoice, username))
        if onHold is not None:
            conn.execute("UPDATE users SET on_hold = %s WHERE username = %s", (onHold, username))

    def updatePassword(self, user: User):
        salt, passwordHash = user.getPasswordHash()
        self.connect().execute(
            "UPDATE users SET password_hash = %s WHERE username = %s",
            (encodePasswordHash(salt, passwordHash), user.getUsername()),
        )

    # Persists user.getPendingVerification() exactly as-is: None clears the columns (nothing has ever been
    # issued, or everything about it has been consumed), a tuple stores the fresh code hash/expiry/attempts
    # plus the RQ7 cooldown/lockout counters -- so the next get() for this username reconstructs a User with
    # the same state, across whatever request calls it.
    def syncPendingVerification(self, user: User):
        pending = user.getPendingVerification()
        conn = self.connect()
        if pending is None:
            conn.execute(
                "UPDATE users SET pending_email = NULL, pending_code_hash = NULL, pending_expiry = NULL, "
                "pending_attempts = 0, pending_last_sent_at = NULL, pending_codes_issued = 0, "
                "pending_window_started_at = NULL WHERE username = %s",
                (user.getUsername(),),
            )
        else:
            pendingEmail, codeHash, expiry, attempts, lastSentAt, codesIssued, windowStartedAt = pending
            conn.execute(
                "UPDATE users SET pending_email = %s, pending_code_hash = %s, pending_expiry = %s, "
                "pending_attempts = %s, pending_last_sent_at = %s, pending_codes_issued = %s, "
                "pending_window_started_at = %s WHERE username = %s",
                (pendingEmail, codeHash, expiry, attempts, lastSentAt, codesIssued, windowStartedAt,
                 user.getUsername()),
            )

    # Mirrors syncPendingVerification, but for the phone VerificationCode slot and the bound phone number.
    def syncPhoneVerification(self, user: User):
        pending = user.getPendingPhoneVerification()
        conn = self.connect()
        if pending is None:
            conn.execute(
                "UPDATE users SET phone_number = %s, pending_phone = NULL, pending_phone_code_hash = NULL, "
                "pending_phone_expiry = NULL, pending_phone_attempts = 0, pending_phone_last_sent_at = NULL, "
                "pending_phone_codes_issued = 0, pending_phone_window_started_at = NULL WHERE username = %s",
                (user.getPhoneNumber(), user.getUsername()),
            )
        else:
            pendingPhone, codeHash, expiry, attempts, lastSentAt, codesIssued, windowStartedAt = pending
            conn.execute(
                "UPDATE users SET phone_number = %s, pending_phone = %s, pending_phone_code_hash = %s, "
                "pending_phone_expiry = %s, pending_phone_attempts = %s, pending_phone_last_sent_at = %s, "
                "pending_phone_codes_issued = %s, pending_phone_window_started_at = %s WHERE username = %s",
                (user.getPhoneNumber(), pendingPhone, codeHash, expiry, attempts, lastSentAt, codesIssued,
                 windowStartedAt, user.getUsername()),
            )

    # Replaces every security question/answer-hash this user has, plus the RQ8 combined verifier. RQ9: also
    # resets the lifetime wrong-attempt counter, since the questions themselves just changed.
    def replaceSecurityQuestions(self, username: str, questions: dict, verifier: bytes):
        conn = self.connect()
        with conn.transaction():
            conn.execute(
                "UPDATE users SET security_answers_verifier = %s, security_question_attempts = 0 "
                "WHERE username = %s",
                (verifier, username),
            )
            conn.execute("DELETE FROM security_questions WHERE username = %s", (username,))
            for question, qa in questions.items():
                conn.execute(
                    "INSERT INTO security_questions (username, question, salt, answer_hash) VALUES (%s, %s, %s, %s)",
                    (username, question, qa["salt"], qa["answerHash"]),
                )

    # RQ6: persists the lifetime wrong-security-answer attempt count after a failed guess.
    def updateSecurityQuestionAttempts(self, username: str, attempts: int):
        self.connect().execute(
            "UPDATE users SET security_question_attempts = %s WHERE username = %s", (attempts, username)
        )

    def delete(self, username: str):
        self.connect().execute("DELETE FROM users WHERE username = %s", (username,))

    # RQ1 (strict): overwrites any existing pending registration for this exact username (a retry after a
    # typo'd email, or just clicking "sign up" again) -- the username/email conflict checks already ran in
    # UserManager.beginRegistration before this is called.
    def addPendingRegistration(self, user: User):
        salt, passwordHash = user.getPasswordHash()
        stored = encodePasswordHash(salt, passwordHash)
        _, codeHash, expiry, attempts, lastSentAt, codesIssued, windowStartedAt = user.getPendingVerification()
        self.connect().execute(
            "INSERT INTO pending_registrations (username, email, password_hash, pending_code_hash, "
            "pending_expiry, pending_attempts, pending_last_sent_at, pending_codes_issued, "
            "pending_window_started_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (username) DO UPDATE SET "
            "email = EXCLUDED.email, password_hash = EXCLUDED.password_hash, "
            "pending_code_hash = EXCLUDED.pending_code_hash, pending_expiry = EXCLUDED.pending_expiry, "
            "pending_attempts = EXCLUDED.pending_attempts, pending_last_sent_at = EXCLUDED.pending_last_sent_at, "
            "pending_codes_issued = EXCLUDED.pending_codes_issued, "
            "pending_window_started_at = EXCLUDED.pending_window_started_at",
            (user.getUsername(), user.getEmail(), stored, codeHash, expiry, attempts, lastSentAt, codesIssued,
             windowStartedAt),
        )

    def getPendingRegistration(self, username: str):
        row = self.connect().execute(
            "SELECT username, email, password_hash, pending_code_hash, pending_expiry, pending_attempts, "
            "pending_last_sent_at, pending_codes_issued, pending_window_started_at "
            "FROM pending_registrations WHERE username = %s", (username,)
        ).fetchone()
        if row is None:
            return None
        (dbUsername, email, stored, codeHash, expiry, attempts, lastSentAt, codesIssued, windowStartedAt) = row
        user = User(dbUsername, email)
        user.setPasswordHash(*decodePasswordHash(stored))
        user.loadPendingVerification(email, bytes(codeHash), expiry, attempts, lastSentAt, codesIssued,
                                     windowStartedAt)
        return user

    # Only matches an UNEXPIRED pending registration -- once its code has expired, the username/email is
    # free to claim again (including by the original signup, via a fresh register()/resend).
    def findPendingUsername(self, identifier: str):
        column = "email" if "@" in identifier else "username"
        row = self.connect().execute(
            f"SELECT username FROM pending_registrations WHERE lower({column}) = lower(%s) "
            "AND pending_expiry > now()",
            (identifier,),
        ).fetchone()
        return row[0] if row else None

    def syncPendingRegistration(self, user: User):
        pending = user.getPendingVerification()
        # A pending registration always has issue() called on it at least once (by beginRegistration), so
        # getPendingVerification() cannot actually be None here -- but handled defensively all the same.
        if pending is None:
            return
        _, codeHash, expiry, attempts, lastSentAt, codesIssued, windowStartedAt = pending
        self.connect().execute(
            "UPDATE pending_registrations SET pending_code_hash = %s, pending_expiry = %s, pending_attempts = %s, "
            "pending_last_sent_at = %s, pending_codes_issued = %s, pending_window_started_at = %s "
            "WHERE username = %s",
            (codeHash, expiry, attempts, lastSentAt, codesIssued, windowStartedAt, user.getUsername()),
        )

    def deletePendingRegistration(self, username: str):
        self.connect().execute("DELETE FROM pending_registrations WHERE username = %s", (username,))
