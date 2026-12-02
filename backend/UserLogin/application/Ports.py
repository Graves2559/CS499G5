'''
Ports.py

The interfaces the user use cases depend on. Infrastructure (databases, hashing algorithms) implements them;
the application layer never imports an implementation.
'''
from typing import Optional, Protocol

from UserLogin.domain.User import User


class UserRepository(Protocol):
    # A User with its password hash, security questions, and pending email-verification state (if any)
    # loaded, or None.
    def get(self, username: str) -> Optional[User]: ...

    # Usernames and emails are unique ignoring case. `identifier` is a username or an email address
    # (it is an email when it contains "@"). Returns the stored username, or None.
    def findUsername(self, identifier: str) -> Optional[str]: ...

    # Raises CommonErrors.Errors.ConflictError when the username or email is already in use.
    def add(self, user: User) -> None: ...

    # The username itself is never updated. Raises ConflictError when the email is already in use.
    def update(self, username: str, email: Optional[str] = None, encryptChoice: Optional[bool] = None) -> None: ...

    def updatePassword(self, user: User) -> None: ...

    # Persists (or clears) user.getPendingVerification() so it survives across requests -- without this, a
    # fresh User built by the next get() would never see the code that requestEmailVerification just issued.
    def syncPendingVerification(self, user: User) -> None: ...

    # Replaces every security question/answer-hash this user has, plus the RQ8 combined verifier (an empty
    # dict clears them all). Mirrors User.setSecurityAnswerHash/setSecurityAnswersVerifier exactly --
    # plaintext answers are never passed here, only their hashes.
    def replaceSecurityQuestions(self, username: str, questions: dict, verifier: bytes) -> None: ...

    def delete(self, username: str) -> None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> tuple:
        '''Returns (salt, digest) for the password, with a new random salt.'''

    def verify(self, password: str, salt: bytes, digest: bytes) -> bool: ...

    # RQ8: lets a caller recompute the same digest for a *candidate* value against an *existing* salt (hash()
    # always picks a fresh random salt, which verify() needs anyway, but RQ8's combined hash must rebuild a
    # whole set of per-question digests under their original salts before concatenating and re-hashing them).
    def digestWithSalt(self, value: str, salt: bytes) -> bytes: ...
