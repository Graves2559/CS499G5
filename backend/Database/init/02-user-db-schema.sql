-- 02-user-db-schema.sql
-- Schema for UserDatabaseAdapter (backend/Database/UserDatabaseAdapter.py).
-- Mirrors User.py's persisted fields: username (the unique identifier -- there
-- is no separate user ID; usernames cannot be changed after registration),
-- email, phone (RQ6/RQ10/RQ14 -- optional; NULL means the account cannot be
-- placed on hold, see User.canBePlacedOnHold), and (hashed)
-- security-question answers set up via HelpDesk.setupSecurityQuestions.
--
-- IMPORTANT: the user's private key passphrase (User.privateKey) is NEVER
-- stored here, or anywhere -- that is the entire point of the zero-knowledge
-- design in KeyManager/Cypher. Only a login password hash belongs here, and
-- it must be hashed by the application (e.g. Argon2id) before being passed
-- to this table; this schema does not do any hashing itself.

\c user_db

CREATE TABLE users (
    username                      TEXT PRIMARY KEY,  -- unique; the identifier every other table references
    email                         TEXT NOT NULL UNIQUE,
    phone                         TEXT UNIQUE,       -- optional (RQ14); NULL until the user binds one
    -- RQ10 Case A: a verified replacement phone number, waiting out its 2- or 4-week probation period
    -- before it becomes `phone` -- irreversible once scheduled. Persisted because this genuinely has to
    -- survive weeks of requests/restarts.
    scheduled_phone               TEXT,
    scheduled_phone_effective_at  TIMESTAMPTZ,
    password_hash                 TEXT NOT NULL,     -- hashed login credential; NOT the private key passphrase
    encrypt_choice                BOOLEAN NOT NULL DEFAULT true,   -- whether this user's journal entries get
                                                      -- encrypted (see User.py/EncryptionManager.Encrypt --
                                                      -- encrypt() refuses when false; decrypt() persists
                                                      -- content back to plaintext_data when false, read-only
                                                      -- when true)
    -- Pending email verification, as returned by User.getPendingVerification/loadPendingVerification. Every
    -- HTTP request builds a fresh User from this row, so the code hash/expiry/attempt-count issued by
    -- requestEmailVerification must live here, not only in memory, or the very next request (e.g. the one
    -- verifying it) would never see it.
    pending_email     TEXT,
    pending_code_hash BYTEA,
    pending_expiry    TIMESTAMPTZ,
    pending_attempts  INTEGER NOT NULL DEFAULT 0,
    created_at                    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Usernames, emails and phone numbers are unique ignoring case ("Bob" and "bob" are the same account).
CREATE UNIQUE INDEX uq_users_username_lower ON users (lower(username));
CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email));
CREATE UNIQUE INDEX uq_users_phone_lower ON users (lower(phone));

-- One row per security question set up via HelpDesk.setupSecurityQuestions.
-- salt/answer_hash mirror User.setSecurityAnswerHash(question, salt, answerHash)
-- exactly -- plaintext answers are never computed or stored past the hashing step.
CREATE TABLE security_questions (
    username     TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    question     TEXT NOT NULL,
    salt         BYTEA NOT NULL,
    answer_hash  BYTEA NOT NULL,
    PRIMARY KEY (username, question)
);
