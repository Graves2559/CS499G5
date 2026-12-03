-- 02-user-db-schema.sql
-- Schema for UserDatabaseAdapter (backend/Security/Database.py).
-- Mirrors User.py's persisted fields: username (the unique identifier -- there
-- is no separate user ID; usernames cannot be changed after registration),
-- email, and (hashed)
-- security-question answers set up via HelpDesk.setupSecurityQuestions.
--
-- IMPORTANT: the user's private key passphrase (User.privateKey) is NEVER
-- stored here, or anywhere -- that is the entire point of the zero-knowledge
-- design in KeyManager/Cypher. Only a login password hash belongs here, and
-- it must be hashed by the application (e.g. Argon2id) before being passed
-- to this table; this schema does not do any hashing itself.

\c user_db

CREATE TABLE users (
    username        TEXT PRIMARY KEY,               -- unique; the identifier every other table references
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,                   -- hashed login credential; NOT the private key passphrase
    encrypt_choice  BOOLEAN NOT NULL DEFAULT true,   -- whether this user's journal entries get encrypted
                                                      -- (see User.py/EncryptionManager.Encrypt -- encrypt()
                                                      -- refuses when false; decrypt() persists content back
                                                      -- to plaintext_data when false, read-only when true)
    -- Mirrors VerificationCode's fields exactly (see User.getPendingVerification/loadPendingVerification).
    -- Every HTTP request builds a fresh User from this row, so the code/expiry/attempt-count issued by
    -- requestEmailVerification, and the RQ7 resend-cooldown/24h-lockout counters, must live here, not only
    -- in memory, or the very next request (e.g. the one verifying it) would never see it.
    pending_email             TEXT,
    pending_code_hash         BYTEA,
    pending_expiry            TIMESTAMPTZ,
    pending_attempts          INTEGER NOT NULL DEFAULT 0,
    pending_last_sent_at      TIMESTAMPTZ,       -- RQ7: 60s must pass since this before another code is sent
    pending_codes_issued      INTEGER NOT NULL DEFAULT 0,  -- RQ7: resets once pending_window_started_at is 24h old
    pending_window_started_at TIMESTAMPTZ,
    -- RQ8: H(H(q1+a1) || H(q2+a2) || ... || H(qk+ak)) over every configured security question, in a fixed
    -- (sorted) order -- see UserManager.setupSecurityQuestions/verifySecurityAnswers. Empty until the user
    -- sets up at least one security question.
    security_answers_verifier BYTEA NOT NULL DEFAULT '',
    -- RQ6: phone number bound as the fallback identity proof when security questions are forgotten/locked
    -- out. pending_phone_* mirrors the pending_* email columns above exactly (its own VerificationCode slot;
    -- see User.getPendingPhoneVerification/loadPendingPhoneVerification) -- reused both to bind a new number
    -- and to re-verify the already-bound one as a one-off identity check (requestPhoneIdentityCode).
    phone_number                    TEXT,
    pending_phone                   TEXT,
    pending_phone_code_hash         BYTEA,
    pending_phone_expiry            TIMESTAMPTZ,
    pending_phone_attempts          INTEGER NOT NULL DEFAULT 0,
    pending_phone_last_sent_at      TIMESTAMPTZ,
    pending_phone_codes_issued      INTEGER NOT NULL DEFAULT 0,
    pending_phone_window_started_at TIMESTAMPTZ,
    -- RQ6: lifetime (not per-session) count of wrong security-question answers -- past
    -- User.MAX_SECURITY_QUESTION_ATTEMPTS, the security-question option is removed and only the phone
    -- fallback can still prove identity. Reset to 0 whenever the questions themselves are (re)configured.
    security_question_attempts INTEGER NOT NULL DEFAULT 0,
    -- RQ12 (half hold): while true, decrypting files, resetting the symmetric key, and changing the bound
    -- email are blocked -- see UserManager.placeAccountOnHold/liftAccountHold.
    on_hold BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Usernames and emails are unique ignoring case ("Bob" and "bob" are the same account).
CREATE UNIQUE INDEX uq_users_username_lower ON users (lower(username));
CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email));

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

-- RQ1 (strict reading): nothing goes into `users` until the email is actually bound -- a signup that is
-- never verified (wrong email typo, abandoned, etc.) must leave no account behind at all, not just an
-- unusable one. Holds exactly what a confirmed account needs (username, email, password hash) plus a
-- VerificationCode slot, same shape as the one on `users` -- see UserManager.beginRegistration/
-- completeRegistration/resendRegistrationCode. Deleted (not just marked done) once completeRegistration
-- actually creates the row in `users`.
CREATE TABLE pending_registrations (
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
);

-- Only an unexpired pending registration blocks a username/email from being (re)claimed -- see
-- UserDatabaseAdapter.findPendingUsername. Once its code has expired, anyone (including the original signup,
-- via "resend") is free to start over on that username.
CREATE INDEX idx_pending_registrations_username_lower ON pending_registrations (lower(username));
CREATE INDEX idx_pending_registrations_email_lower ON pending_registrations (lower(email));
