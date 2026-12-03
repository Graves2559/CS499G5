'''
AuthService.py

Use cases for signing in: password login, registration, and sessions.
The accounts themselves come through the Accounts port (UserLogin's UserManager implements it); this adds sessions,
abuse limits, and "what happens when someone signs in" on top.

# RQ1 (Security/README.md): an email is bound to the account only once the user enters the code sent to it.
#   register() creates the account and emails a code but does not sign in; verifyRegistration() does.
# RQ2 (Security/README.md): there is no Google sign-in. Every account logs in with its own password.
'''
from datetime import datetime
from typing import Callable, Optional

from CommonErrors.Errors import TooManyRequestsError, UnauthorizedError, ValidationError
from WI29_Server.application.Ports import Account, Accounts, AttemptLimiter, EmailSender, SessionStore


class _NoEmailSender:
    '''Default used only when a test builds an AuthService without caring about email. Production always
    passes a real EmailSender (Container.py) -- this never actually sends anything.'''

    def send(self, to: str, subject: str, body: str) -> None:
        pass


class AuthService:
    # onSignedIn(username) runs every time a session starts, e.g. to give a new user their default folders.
    def __init__(self, accounts: Accounts, sessions: SessionStore,
                 loginLimiter: AttemptLimiter, registerLimiter: AttemptLimiter,
                 emailSender: Optional[EmailSender] = None, resendLimiter: Optional[AttemptLimiter] = None,
                 onSignedIn: Optional[Callable[[str], None]] = None):
        self.accounts = accounts
        self.sessions = sessions
        self.loginLimiter = loginLimiter
        self.registerLimiter = registerLimiter
        self.emailSender = emailSender or _NoEmailSender()
        self.resendLimiter = resendLimiter
        self.onSignedIn = onSignedIn

    # Creates the account if it does not exist yet. The registration password rule is not applied to it.
    def seedAccount(self, username: str, email: str, password: str):
        self.accounts.seedUser(username, email, password)

    # Returns a session token. `identifier` is a username or an email address.
    def login(self, identifier: str, password: str) -> str:
        key = identifier.strip().lower()
        if self.loginLimiter.blocked(key):
            raise TooManyRequestsError("Too many failed attempts. Try again in a minute.")
        user = self.accounts.authenticateUser(identifier, password)
        if user is None:
            self.loginLimiter.record(key)
            raise UnauthorizedError("Incorrect username or password.")
        self.loginLimiter.reset(key)
        return self._startSession(user.getUsername())

    # Creates the account and emails a verification code (RQ1). Does NOT sign in yet -- verifyRegistration()
    # does that once the code is confirmed.
    def register(self, username: str, email: str, password: str) -> None:
        username, email = username.strip(), email.strip()
        self.accounts.checkNewAccount(username, email)
        if self.registerLimiter.blocked("register"):
            raise TooManyRequestsError("Too many accounts created recently. Try again in a minute.")
        self.registerLimiter.record("register")
        user = self.accounts.registerUser(username, email, password)
        self._sendVerificationCode(user, email)

    # Confirms the code from register() and signs in. Raises ValidationError on a wrong/expired code.
    def verifyRegistration(self, username: str, code: str) -> str:
        user = self._pendingUser(username)
        self.accounts.verifyEmail(user, code)
        return self._startSession(user.getUsername())

    # Sends a fresh code to the same pending email (e.g. "Resend code"). Throttled separately from
    # registerLimiter so repeatedly asking for a new code cannot be used to bypass it.
    # `now`, when given, replaces the real clock for RQ7's 60s resend cooldown (tests).
    def resendVerificationCode(self, username: str, now: Optional[datetime] = None):
        key = username.strip().lower()
        if self.resendLimiter and self.resendLimiter.blocked(key):
            raise TooManyRequestsError("Please wait a bit before requesting another code.")
        user = self._pendingUser(username)
        if self.resendLimiter:
            self.resendLimiter.record(key)
        self._sendVerificationCode(user, user.getPendingEmail(), now)

    def _pendingUser(self, username: str) -> Account:
        user = self.accounts.getUser(username.strip())
        if user is None:
            raise ValidationError("No pending registration for that account.")
        return user

    def _sendVerificationCode(self, user: Account, email: str, now: Optional[datetime] = None) -> str:
        code = self.accounts.requestEmailVerification(user, email, now)
        self.emailSender.send(email, "Your verification code",
                              f"Your verification code is {code}. It expires in 10 minutes.")
        return code

    def username(self, token: Optional[str]) -> Optional[str]:
        return self.sessions.username(token)

    def logout(self, token: Optional[str]):
        self.sessions.delete(token)

    # Profile information for the signed-in user (e.g. the encryption preference). The password is never
    # exposed, and the symmetric-key passphrase is never stored here or anywhere server-side.
    def getUser(self, username: str) -> Optional[Account]:
        return self.accounts.getUser(username)

    def setEncryptChoice(self, user: Account, encryptChoice: bool):
        self.accounts.setEncryptChoice(user, encryptChoice)

    # ===================== RQ1/RQ7: binding an email =====================
    def requestEmailVerification(self, user: Account, email: str) -> str:
        return self._sendVerificationCode(user, email)

    def verifyEmail(self, user: Account, code: str):
        self.accounts.verifyEmail(user, code)

    # ===================== RQ6/RQ10/RQ14: binding/replacing a phone =====================
    def requestPhoneVerification(self, user: Account, phone: str) -> str:
        return self.accounts.requestPhoneVerification(user, phone)

    def verifyPhone(self, user: Account, code: str, probationWeeks: int = 2):
        self.accounts.verifyPhone(user, code, probationWeeks)

    def _startSession(self, username: str) -> str:
        if self.onSignedIn:
            self.onSignedIn(username)
        return self.sessions.create(username)
