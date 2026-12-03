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
        ADD COLUMN IF NOT EXISTS pending_attempts INTEGER NOT NULL DEFAULT 0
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
                    "INSERT INTO users (username, email, phone, password_hash, encrypt_choice) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (user.getUsername(), user.getEmail(), user.phone, stored, user.getEncryptChoice()),
                )
                for question, qa in user.getSecurityQuestions().items():
                    conn.execute(
                        "INSERT INTO security_questions (username, question, salt, answer_hash) VALUES (%s, %s, %s, %s)",
                        (user.getUsername(), question, qa["salt"], qa["answerHash"]),
                    )
        except UniqueViolation:
            # username is the PRIMARY KEY and email/phone are UNIQUE -- any of them can collide.
            raise ConflictError("That username, email or phone number is already in use.")

    # Returns a User with its password hash, security questions and pending email verification loaded, or
    # None if it doesn't exist.
    def get(self, username: str):
        conn = self.connect()
        row = conn.execute(
            "SELECT username, email, phone, scheduled_phone, scheduled_phone_effective_at, password_hash, "
            "encrypt_choice, pending_email, pending_code_hash, pending_expiry, pending_attempts "
            "FROM users WHERE username = %s",
            (username,),
        ).fetchone()
        if row is None:
            return None
        (dbUsername, email, phone, scheduledPhone, scheduledPhoneEffectiveAt, stored, encryptChoice,
         pendingEmail, pendingCodeHash, pendingExpiry, pendingAttempts) = row
        user = User(dbUsername, email)
        user.phone = phone
        user.loadScheduledPhone(scheduledPhone, scheduledPhoneEffectiveAt)
        user.setEncryptChoice(encryptChoice)
        if stored:
            user.setPasswordHash(*decodePasswordHash(stored))
        if pendingEmail is not None:
            user.loadPendingVerification(pendingEmail, bytes(pendingCodeHash), pendingExpiry, pendingAttempts)
        for question, salt, answerHash in conn.execute(
            "SELECT question, salt, answer_hash FROM security_questions WHERE username = %s", (username,)
        ).fetchall():
            user.setSecurityAnswerHash(question, bytes(salt), bytes(answerHash))
        return user

    # Usernames, emails and phone numbers are unique ignoring case. Returns the stored username, or None.
    def findUsername(self, identifier: str):
        if "@" in identifier:
            column = "email"
        elif identifier.lstrip("+").isdigit():
            column = "phone"
        else:
            column = "username"
        row = self.connect().execute(
            f"SELECT username FROM users WHERE lower({column}) = lower(%s)", (identifier,)
        ).fetchone()
        return row[0] if row else None

    # The username itself is never updated -- it is the primary key every other table references.
    def update(self, username: str, email: str = None, phone: str = None, encryptChoice: bool = None):
        conn = self.connect()
        try:
            if email is not None:
                conn.execute("UPDATE users SET email = %s WHERE username = %s", (email, username))
            if phone is not None:
                conn.execute("UPDATE users SET phone = %s WHERE username = %s", (phone, username))
        except UniqueViolation:
            raise ConflictError("That email or phone number is already in use.")
        if encryptChoice is not None:
            conn.execute("UPDATE users SET encrypt_choice = %s WHERE username = %s", (encryptChoice, username))

    # RQ10 Case A: persists a verified replacement phone number and its probation deadline. Does not touch
    # the current `phone` -- applyScheduledPhone does that once the deadline passes.
    def schedulePhoneChange(self, username: str, phone: str, effectiveAt):
        try:
            self.connect().execute(
                "UPDATE users SET scheduled_phone = %s, scheduled_phone_effective_at = %s WHERE username = %s",
                (phone, effectiveAt, username),
            )
        except UniqueViolation:
            raise ConflictError("That phone number is already in use.")

    # Applies a due scheduled phone change: makes it the current phone and clears the schedule.
    def applyScheduledPhone(self, username: str, phone: str):
        try:
            self.connect().execute(
                "UPDATE users SET phone = %s, scheduled_phone = NULL, scheduled_phone_effective_at = NULL "
                "WHERE username = %s",
                (phone, username),
            )
        except UniqueViolation:
            # Someone else claimed this number in the meantime -- leave the schedule in place rather than
            # silently drop the user's replacement; it is retried the next time this account is loaded.
            raise ConflictError("That phone number is already in use.")

    def updatePassword(self, user: User):
        salt, passwordHash = user.getPasswordHash()
        self.connect().execute(
            "UPDATE users SET password_hash = %s WHERE username = %s",
            (encodePasswordHash(salt, passwordHash), user.getUsername()),
        )

    # Persists user.getPendingVerification() exactly as-is: None clears the columns (code consumed, expired,
    # or exhausted), a tuple stores the fresh code hash/expiry/attempts -- so the next get() for this
    # username reconstructs a User with the same pending state, across whatever request calls it.
    def syncPendingVerification(self, user: User):
        pending = user.getPendingVerification()
        conn = self.connect()
        if pending is None:
            conn.execute(
                "UPDATE users SET pending_email = NULL, pending_code_hash = NULL, "
                "pending_expiry = NULL, pending_attempts = 0 WHERE username = %s",
                (user.getUsername(),),
            )
        else:
            pendingEmail, codeHash, expiry, attempts = pending
            conn.execute(
                "UPDATE users SET pending_email = %s, pending_code_hash = %s, "
                "pending_expiry = %s, pending_attempts = %s WHERE username = %s",
                (pendingEmail, codeHash, expiry, attempts, user.getUsername()),
            )

    # Replaces every security question/answer-hash this user has.
    def replaceSecurityQuestions(self, username: str, questions: dict):
        conn = self.connect()
        with conn.transaction():
            conn.execute("DELETE FROM security_questions WHERE username = %s", (username,))
            for question, qa in questions.items():
                conn.execute(
                    "INSERT INTO security_questions (username, question, salt, answer_hash) VALUES (%s, %s, %s, %s)",
                    (username, question, qa["salt"], qa["answerHash"]),
                )

    def delete(self, username: str):
        self.connect().execute("DELETE FROM users WHERE username = %s", (username,))
