'''
KeyRoutes.py

HTTP routes for a signed-in user's symmetric-key encryption, security questions, phone verification, and
account hold (all need the session cookie):
    PATCH /api/me/encryption                {encryptChoice}
    GET   /api/security/key                  whether this account has a symmetric key yet
    POST  /api/security/key                  {passphrase}       creates the account's first symmetric key
    GET   /api/security/questions            whether security questions are configured yet
    POST  /api/security/questions            {questions}        sets them up for the FIRST time only
                                              (ConflictError if already configured -- use the reset route)
    POST  /api/security/questions/reset      {confirmationCode, newQuestions, securityAnswers?, phoneCode?}
                                              RQ9: replaces existing questions (identity-gated)
    GET   /api/security/identity-options      {securityQuestionsUsable, hasPhoneNumber} for the gated routes
    POST  /api/security/phone/request        {phoneNumber}      RQ6: sends a code to bind a phone number
    POST  /api/security/phone/verify         {code}             binds the phone number
    POST  /api/security/identity/phone-code  re-sends a code to the ALREADY-bound phone, for an identity
                                              check in place of security questions
    POST  /api/security/reset/request        RQ4: emails a confirmation code, used by every route below
    POST  /api/security/reset/passphrase     {confirmationCode, oldPassphrase, newPassphrase, securityAnswers?}  (Case 1)
    POST  /api/security/recovery-code        {passphrase}        generates a one-time recovery code (not RQ4-gated)
    POST  /api/security/reset/recover        {confirmationCode, recoveryCode, newPassphrase}                     (Case 2)
    POST  /api/security/key/reset            {confirmationCode, newPassphrase, securityAnswers?, phoneCode?}
                                              Case 3 (identity-gated): new key; old files stay under their old key
    POST  /api/security/key/reset/current    {confirmationCode, currentKey, newKey}   Case 1: rotates all files
    POST  /api/security/key/reset/recovery   {confirmationCode, recoveryCode, newKey} Case 2: rotates all files
    POST  /api/account/hold                  places the account on (half) hold
    POST  /api/account/hold/lift             {confirmationCode, securityAnswers?, phoneCode?}   RQ5
    POST  /api/files/rotate-key              {symmetricKey}      re-encrypts every file under a fresh dataKey

Routes only translate HTTP to use-case calls and back; the rules live in the application layer.
'''
from fastapi import APIRouter, Depends

from CommonErrors.Errors import ConflictError, UnauthorizedError
from WI29_Server.application.AuthService import AuthService
from WI29_Server.application.FileService import FileService
from WI29_Server.application.KeyService import KeyService
from WI29_Server.application.Ports import SmsSender
from WI29_Server.interface.Schemas import (
    ChangePassphraseBody, CreateKeyBody, EncryptChoiceBody, GenerateRecoveryCodeBody, LiftHoldBody,
    PhoneCodeBody, PhoneNumberBody, RecoverWithCodeBody, ResetKeyWithCurrentBody, ResetKeyWithRecoveryBody,
    ResetSecurityQuestionsBody, ResetSymmetricKeyBody, RotateKeyBody, SecurityQuestionsBody,
)
from WI29_Server.interface.Session import makeCurrentUser


def buildKeyRouter(auth: AuthService, keys: KeyService, files: FileService, sms: SmsSender) -> APIRouter:
    router = APIRouter()
    currentUser = makeCurrentUser(auth)

    def currentAccount(username: str):
        user = auth.getUser(username)
        if user is None:
            raise UnauthorizedError("Please sign in.")
        return user

    @router.patch("/api/me/encryption")
    def setEncryptChoice(body: EncryptChoiceBody, username: str = Depends(currentUser)):
        auth.setEncryptChoice(currentAccount(username), body.encryptChoice)
        return {"encryptChoice": body.encryptChoice}

    @router.get("/api/security/key")
    def keyStatus(username: str = Depends(currentUser)):
        return {"hasKey": keys.hasKey(username)}

    # Not RQ4-gated: there is nothing yet to protect by requiring a confirmation code. Rejected
    # (ConflictError) if a key already exists -- use /api/security/key/reset to replace one instead.
    @router.post("/api/security/key")
    def createKey(body: CreateKeyBody, username: str = Depends(currentUser)):
        keys.createKey(currentAccount(username), body.passphrase)
        return {"ok": True}

    @router.get("/api/security/questions")
    def securityQuestionsStatus(username: str = Depends(currentUser)):
        account = currentAccount(username)
        return {"hasSecurityQuestions": keys.hasSecurityQuestions(account),
                "questions": keys.securityQuestionTexts(account)}

    # First-time setup only -- rejected (ConflictError) once questions already exist; use the reset route
    # (RQ9) to replace them instead, which requires proving identity first.
    @router.post("/api/security/questions")
    def setupSecurityQuestions(body: SecurityQuestionsBody, username: str = Depends(currentUser)):
        account = currentAccount(username)
        if keys.hasSecurityQuestions(account):
            raise ConflictError("Security questions are already set up. Use the reset flow to change them.")
        keys.setupSecurityQuestions(account, body.questions)
        return {"ok": True}

    # RQ9: replaces existing security questions. If remembered, pass securityAnswers; if forgotten (and the
    # account is not on hold), pass phoneCode from /api/security/identity/phone-code instead.
    @router.post("/api/security/questions/reset")
    def resetSecurityQuestions(body: ResetSecurityQuestionsBody, username: str = Depends(currentUser)):
        keys.resetSecurityQuestions(currentAccount(username), body.confirmationCode, body.newQuestions,
                                    body.securityAnswers, body.phoneCode)
        return {"ok": True}

    @router.get("/api/security/identity-options")
    def identityOptions(username: str = Depends(currentUser)):
        return keys.identityOptions(currentAccount(username))

    # RQ6: binds a phone number as the fallback identity proof for the gated routes below.
    @router.post("/api/security/phone/request")
    def requestPhoneVerification(body: PhoneNumberBody, username: str = Depends(currentUser)):
        code = keys.requestPhoneVerification(currentAccount(username), body.phoneNumber)
        sms.send(body.phoneNumber, f"Your verification code is {code}. It expires in 10 minutes.")
        return {"message": "A verification code has been sent to that phone number."}

    @router.post("/api/security/phone/verify")
    def verifyPhoneNumber(body: PhoneCodeBody, username: str = Depends(currentUser)):
        keys.verifyPhoneNumber(currentAccount(username), body.code)
        return {"ok": True}

    # Re-sends a code to the ALREADY-bound phone, as a one-off identity proof in place of security
    # questions -- used by the reset-key, lift-hold, and reset-questions flows.
    @router.post("/api/security/identity/phone-code")
    def requestPhoneIdentityCode(username: str = Depends(currentUser)):
        account = currentAccount(username)
        code = keys.requestPhoneIdentityCode(account)
        sms.send(account.getPhoneNumber(), f"Your identity verification code is {code}. It expires in 10 minutes.")
        return {"message": "A verification code has been sent to your phone."}

    # RQ4: the code itself is never returned here -- it must reach the user only through their bound email.
    @router.post("/api/security/reset/request")
    def requestResetConfirmation(username: str = Depends(currentUser)):
        account = currentAccount(username)
        code = keys.requestResetConfirmation(username)
        auth.emailSender.send(account.getEmail(), "Your symmetric-key reset confirmation code",
                              f"Your confirmation code is {code}. Enter it to continue resetting your key.")
        return {"message": "A confirmation code has been sent to your bound email."}

    @router.post("/api/security/reset/passphrase")
    def changePassphrase(body: ChangePassphraseBody, username: str = Depends(currentUser)):
        keys.changePassphrase(currentAccount(username), body.confirmationCode, body.oldPassphrase,
                              body.newPassphrase, body.securityAnswers)
        return {"ok": True}

    # Not RQ4-gated: the user still knows their passphrase, so this cannot reset anything on its own.
    @router.post("/api/security/recovery-code")
    def generateRecoveryCode(body: GenerateRecoveryCodeBody, username: str = Depends(currentUser)):
        return {"recoveryCode": keys.generateRecoveryCode(currentAccount(username), body.passphrase)}

    @router.post("/api/security/reset/recover")
    def recoverWithRecoveryCode(body: RecoverWithCodeBody, username: str = Depends(currentUser)):
        keys.recoverWithRecoveryCode(currentAccount(username), body.confirmationCode, body.recoveryCode,
                                     body.newPassphrase)
        return {"ok": True}

    # RQ4/RQ5/RQ6: the identity-gated reset -- Case 3, when neither the current key nor the recovery code is
    # known. The new key applies to everything encrypted from now on; files already encrypted STAY encrypted
    # under their respective old key. Rejected if the account is on hold (RQ12) -- lift the hold first.
    @router.post("/api/security/key/reset")
    def resetSymmetricKey(body: ResetSymmetricKeyBody, username: str = Depends(currentUser)):
        recoveryCode = keys.resetSymmetricKey(currentAccount(username), body.confirmationCode,
                                              body.newPassphrase, body.securityAnswers, body.phoneCode)
        return {"recoveryCode": recoveryCode}

    def requireNotOnHold(username: str):
        account = currentAccount(username)
        if account.isOnHold():
            raise UnauthorizedError("This account is on hold. Lift the hold before resetting your symmetric key.")
        return account

    # Case 1: the current symmetric key IS known. Confirms it (plus RQ4's email code), then every encrypted
    # file is decrypted and re-encrypted under the new key. Returns the new one-time recovery (master) code.
    @router.post("/api/security/key/reset/current")
    def resetKeyWithCurrentKey(body: ResetKeyWithCurrentBody, username: str = Depends(currentUser)):
        requireNotOnHold(username)
        recoveryCode = files.resetKeyWithCurrentKey(username, body.confirmationCode, body.currentKey, body.newKey)
        return {"recoveryCode": recoveryCode}

    # Case 2: the current key is lost but the one-time recovery (master) code is known. Same rotation as
    # Case 1; the used-up recovery code is replaced by the returned new one.
    @router.post("/api/security/key/reset/recovery")
    def resetKeyWithRecoveryCode(body: ResetKeyWithRecoveryBody, username: str = Depends(currentUser)):
        requireNotOnHold(username)
        recoveryCode = files.resetKeyWithRecoveryCode(username, body.confirmationCode, body.recoveryCode, body.newKey)
        return {"recoveryCode": recoveryCode}

    # RQ12: places the account on (half) hold -- no identity gate, the user does this to themselves.
    @router.post("/api/account/hold")
    def placeAccountOnHold(username: str = Depends(currentUser)):
        keys.placeAccountOnHold(currentAccount(username))
        return {"onHold": True}

    # RQ5: lifts the hold once the bound email AND identity (security questions, or phone) are confirmed.
    @router.post("/api/account/hold/lift")
    def liftAccountHold(body: LiftHoldBody, username: str = Depends(currentUser)):
        keys.liftAccountHold(currentAccount(username), body.confirmationCode, body.securityAnswers, body.phoneCode)
        return {"onHold": False}

    @router.post("/api/files/rotate-key")
    def rotateEncryptionKey(body: RotateKeyBody, username: str = Depends(currentUser)):
        files.rotateEncryptionKey(username, body.symmetricKey)
        return {"ok": True}

    return router
