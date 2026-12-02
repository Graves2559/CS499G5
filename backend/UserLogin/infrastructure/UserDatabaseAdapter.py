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
            "security_answers_verifier "
            "FROM users WHERE username = %s", (username,)
        ).fetchone()
        if row is None:
            return None
        (dbUsername, email, stored, encryptChoice,
         pendingEmail, pendingCodeHash, pendingExpiry, pendingAttempts,
         lastSentAt, codesIssued, windowStartedAt, securityAnswersVerifier) = row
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
        return user

    # Usernames and emails are unique ignoring case. Returns the stored username, or None.
    def findUsername(self, identifier: str):
        column = "email" if "@" in identifier else "username"
        row = self.connect().execute(
            f"SELECT username FROM users WHERE lower({column}) = lower(%s)", (identifier,)
        ).fetchone()
        return row[0] if row else None

    # The username itself is never updated -- it is the primary key every other table references.
    def update(self, username: str, email: str = None, encryptChoice: bool = None):
        conn = self.connect()
        try:
            if email is not None:
                conn.execute("UPDATE users SET email = %s WHERE username = %s", (email, username))
        except UniqueViolation:
            raise ConflictError("That email is already in use.")
        if encryptChoice is not None:
            conn.execute("UPDATE users SET encrypt_choice = %s WHERE username = %s", (encryptChoice, username))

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

    # Replaces every security question/answer-hash this user has, plus the RQ8 combined verifier.
    def replaceSecurityQuestions(self, username: str, questions: dict, verifier: bytes):
        conn = self.connect()
        with conn.transaction():
            conn.execute("UPDATE users SET security_answers_verifier = %s WHERE username = %s", (verifier, username))
            conn.execute("DELETE FROM security_questions WHERE username = %s", (username,))
            for question, qa in questions.items():
                conn.execute(
                    "INSERT INTO security_questions (username, question, salt, answer_hash) VALUES (%s, %s, %s, %s)",
                    (username, question, qa["salt"], qa["answerHash"]),
                )

    def delete(self, username: str):
        self.connect().execute("DELETE FROM users WHERE username = %s", (username,))
