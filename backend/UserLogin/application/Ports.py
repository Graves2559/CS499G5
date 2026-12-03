'''
Ports.py

The interfaces the user use cases depend on. Infrastructure (databases, hashing algorithms, sending email)
implements them; the application layer never imports an implementation.
'''
from datetime import datetime
from typing import Optional, Protocol

from UserLogin.domain.User import User


class UserRepository(Protocol):
    # A User with its password hash, security questions, and pending email-verification state (if any)
    # loaded, or None.
    def get(self, username: str) -> Optional[User]: ...

    # Usernames, emails and phone numbers are unique ignoring case. `identifier` is a username, email
    # address or phone number. Returns the stored username, or None.
    def findUsername(self, identifier: str) -> Optional[str]: ...

    # Raises CommonErrors.Errors.ConflictError when the username, email or phone is already in use.
    def add(self, user: User) -> None: ...

    # The username itself is never updated. Raises ConflictError when the email/phone is already in use.
    def update(self, username: str, email: Optional[str] = None, phone: Optional[str] = None,
               encryptChoice: Optional[bool] = None) -> None: ...

    def updatePassword(self, user: User) -> None: ...

    # Persists (or clears) user.getPendingVerification() so it survives across requests -- without this, a
    # fresh User built by the next get() would never see the code that requestEmailVerification just issued.
    def syncPendingVerification(self, user: User) -> None: ...

    # Replaces every security question/answer-hash this user has (an empty dict clears them all). Mirrors
    # User.setSecurityAnswerHash exactly -- plaintext answers are never passed here, only their hashes.
    def replaceSecurityQuestions(self, username: str, questions: dict) -> None: ...

    # RQ10 Case A: persists a verified replacement phone number and its probation deadline (it is not the
    # current phone yet). Raises ConflictError if the phone is already in use.
    def schedulePhoneChange(self, username: str, phone: str, effectiveAt: datetime) -> None: ...

    # Makes a due scheduled phone number the current one and clears the schedule.
    def applyScheduledPhone(self, username: str, phone: str) -> None: ...

    def delete(self, username: str) -> None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> tuple:
        '''Returns (salt, digest) for the password, with a new random salt.'''

    def verify(self, password: str, salt: bytes, digest: bytes) -> bool: ...


class EmailSender(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmsSender(Protocol):
    def send(self, to: str, body: str) -> None: ...
