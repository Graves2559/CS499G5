'''
AccountRoutes.py

HTTP routes for a signed-in user's contact-info verification (all need the session cookie):
    POST /api/me/email/request   {email}                       RQ1/RQ7: emails a verification code
    POST /api/me/email/verify    {code}                        binds the email once the code is correct
    POST /api/me/phone/request   {phone}                        RQ6/RQ14: texts a verification code (optional)
    POST /api/me/phone/verify    {code, probationWeeks}          binds (first time) or schedules (RQ10 Case A)

Routes only translate HTTP to use-case calls and back; the rules live in the application layer.
'''
from fastapi import APIRouter, Depends

from CommonErrors.Errors import UnauthorizedError
from WI29_Server.application.AuthService import AuthService
from WI29_Server.interface.Schemas import (
    RequestEmailVerificationBody, RequestPhoneVerificationBody, VerifyCodeBody, VerifyPhoneBody,
)
from WI29_Server.interface.Session import makeCurrentUser


def buildAccountRouter(auth: AuthService) -> APIRouter:
    router = APIRouter()
    currentUser = makeCurrentUser(auth)

    def currentAccount(username: str):
        user = auth.getUser(username)
        if user is None:
            raise UnauthorizedError("Please sign in.")
        return user

    @router.post("/api/me/email/request")
    def requestEmailVerification(body: RequestEmailVerificationBody, username: str = Depends(currentUser)):
        auth.requestEmailVerification(currentAccount(username), body.email)
        return {"message": "A verification code has been sent to that email address."}

    @router.post("/api/me/email/verify")
    def verifyEmail(body: VerifyCodeBody, username: str = Depends(currentUser)):
        account = currentAccount(username)
        auth.verifyEmail(account, body.code)
        return {"email": account.getEmail()}

    # RQ14: phone binding is always optional -- nothing here is required before using the rest of the app.
    @router.post("/api/me/phone/request")
    def requestPhoneVerification(body: RequestPhoneVerificationBody, username: str = Depends(currentUser)):
        auth.requestPhoneVerification(currentAccount(username), body.phone)
        return {"message": "A verification code has been sent to that phone number."}

    @router.post("/api/me/phone/verify")
    def verifyPhone(body: VerifyPhoneBody, username: str = Depends(currentUser)):
        account = currentAccount(username)
        auth.verifyPhone(account, body.code, body.probationWeeks)
        return {"phone": account.getPhone(), "scheduledPhone": account.getScheduledPhone(),
                "scheduledPhoneEffectiveAt": account.getScheduledPhoneEffectiveAt()}

    return router
