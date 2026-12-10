'''
AuthService.py

Use cases for signing in: password login, registration, and sessions.
The accounts themselves come through the Accounts port (UserLogin's UserManager implements it); this adds sessions,
abuse limits, and "what happens when someone signs in" on top.

# RQ1 (Security/README.md): an email is bound to the account only once the user enters the code sent to it.
#   register() creates the account and emails a code but does not sign in; verifyRegistration() does.
# RQ2 (Security/README.md): there is no Google sign-in. Every account logs in with its own password.
'''
from typing import Callable, Optional

from CommonErrors.Errors import TooManyRequestsError, UnauthorizedError
from WI29_Server.application.Ports import Account, Accounts, AttemptLimiter, EmailSender, LoginLog, SessionStore


class _NoEmailSender:
    '''Default used only when a test builds an AuthService without caring about email. Production always
    passes a real EmailSender (Container.py) -- this never actually sends anything.'''

    def send(self, to: str, subject: str, body: str) -> None:
        pass


class AuthService:
    # onSignedIn(username) runs every time a session starts, e.g. to give a new user their default folders.
    def __init__(self, accounts: Accounts, sessions: SessionStore,
                 loginLimiter: AttemptLimiter, registerLimiter: AttemptLimiter,
                 emailSender: Optional[EmailSender] = None, onSignedIn: Optional[Callable[[str], None]] = None,
                 loginLog: Optional[LoginLog] = None):
        self.accounts = accounts
        self.sessions = sessions
        self.loginLimiter = loginLimiter
        self.registerLimiter = registerLimiter
        self.emailSender = emailSender or _NoEmailSender()
        self.onSignedIn = onSignedIn
        self.loginLog = loginLog

    # Creates the account if it does not exist yet. The registration password rule is not applied to it.
    def seedAccount(self, username: str, email: str, password: str):
        self.accounts.seedUser(username, email, password)

    # Returns a session token. `identifier` is a username or an email address.
    # `ip` is only used for the login log (every attempt, successful or not, is recorded there).
    def login(self, identifier: str, password: str, ip: str = "") -> str:
        key = identifier.strip().lower()
        if self.loginLimiter.blocked(key):
            self._logLogin(identifier, ip, False)
            raise TooManyRequestsError("Too many failed attempts. Try again in a minute.")
        user = self.accounts.authenticateUser(identifier, password)
        if user is None:
            self.loginLimiter.record(key)
            self._logLogin(identifier, ip, False)
            raise UnauthorizedError("Incorrect username or password.")
        self.loginLimiter.reset(key)
        self._logLogin(user.getUsername(), ip, True)
        return self._startSession(user.getUsername())

    def _logLogin(self, username: str, ip: str, success: bool):
        # A logging problem (e.g. a read-only file) must never stop anyone from signing in.
        if self.loginLog is None:
            return
        try:
            self.loginLog.record(username, ip, success)
        except Exception as error:
            print(f"Could not write the login log ({error}).")

    # Creates a PENDING registration and emails a verification code (RQ1 strict reading: nothing is created
    # in `users` until completeRegistration succeeds). Does NOT sign in yet. The email goes out before the
    # pending registration is saved, so if sending fails the user can simply try again straight away.
    def register(self, username: str, email: str, password: str) -> None:
        username, email = username.strip(), email.strip()
        if self.registerLimiter.blocked("register"):
            raise TooManyRequestsError("Too many accounts created recently. Try again in a minute.")
        # Validates (and raises) before recording against the limiter, so a malformed/conflicting attempt
        # does not use up the quota -- only an attempt that actually creates a pending registration does.
        self.accounts.beginRegistration(username, email, password,
                                        deliver=lambda code: self._sendVerificationCode(email, code))
        self.registerLimiter.record("register")

    # Confirms the code from register() and signs in -- this is the moment the account actually starts
    # existing. Raises ValidationError on a wrong/expired code, or no such pending registration.
    def verifyRegistration(self, username: str, code: str, ip: str = "") -> str:
        user = self.accounts.completeRegistration(username.strip(), code)
        self._logLogin(user.getUsername(), ip, True)
        return self._startSession(user.getUsername())

    # Sends a fresh code to the same pending registration (e.g. "Resend code"). RQ7's 60s cooldown /
    # 10-per-24h lockout (enforced inside requestEmailVerification) is what actually throttles this.
    def resendVerificationCode(self, username: str):
        self.accounts.resendRegistrationCode(username.strip(), deliver=self._sendVerificationCode)

    def _sendVerificationCode(self, email: str, code: str):
        self.emailSender.send(email, "Your verification code",
                              f"Your verification code is {code}. It expires in 10 minutes.")

    # RQ3: emails a reset code to the account's bound email, if `identifier` (username or email) matches one.
    # Deliberately silent (no error, no distinguishable timing-independent signal) when it does not, so this
    # cannot be used to find out which usernames/emails have accounts.
    def requestPasswordReset(self, identifier: str):
        found = self.accounts.requestPasswordReset(identifier.strip())
        if found is None:
            return
        user, code = found
        self.emailSender.send(user.getEmail(), "Your password reset code",
                              f"Your password reset code is {code}. It expires in 10 minutes. "
                              "If you did not request this, you can ignore this email.")

    # RQ3: confirms the code and sets newPassword, then logs out every session on the account -- a
    # successful reset means nobody (including whoever had been signed in, if the account was compromised)
    # stays signed in under the old credentials.
    def resetPassword(self, identifier: str, code: str, newPassword: str):
        username = self.accounts.resetPassword(identifier.strip(), code, newPassword)
        self.sessions.deleteAllForUser(username)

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

    def _startSession(self, username: str) -> str:
        if self.onSignedIn:
            self.onSignedIn(username)
        return self.sessions.create(username)
