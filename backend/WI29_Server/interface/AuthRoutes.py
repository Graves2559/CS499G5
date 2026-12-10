'''
AuthRoutes.py

HTTP routes for signing in:
    POST  /api/login             {username (or email), password}
    POST  /api/register          {username, email, password}   -- creates the account and emails a code (RQ1);
                                                                    does not sign in yet
    POST  /api/register/verify   {username, code}               -- confirms the code and signs in
    POST  /api/register/resend   {username}                     -- sends a fresh code to the same email
    POST  /api/password-reset/request   {identifier}                       -- RQ3: emails a reset code
    POST  /api/password-reset/confirm   {identifier, code, newPassword}    -- RQ3: resets it, logs everyone out
    POST  /api/logout
    GET   /api/me
Routes only translate HTTP to use-case calls and back; the rules live in the application layer.

# RQ2 (Security/README.md): there is no Google sign-in. Every account signs in with its own password.
'''
from fastapi import APIRouter, Request, Response

from WI29_Server.application.AuthService import AuthService
from WI29_Server.interface.Schemas import (
    LoginBody, PasswordResetConfirmBody, PasswordResetRequestBody, RegisterBody, ResendCodeBody,
    VerifyRegistrationBody,
)
from WI29_Server.interface.Session import SESSION_COOKIE, setSessionCookie


# Behind the Cloudflare tunnel the TCP peer is the tunnel, so the visitor's address is in a header.
def clientIp(request: Request) -> str:
    forwarded = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "")


def buildAuthRouter(auth: AuthService, sessionSeconds: int) -> APIRouter:
    router = APIRouter()

    def startSession(request: Request, response: Response, token: str) -> dict:
        setSessionCookie(request, response, token, sessionSeconds)
        return {"username": auth.username(token)}

    @router.post("/api/login")
    def login(body: LoginBody, request: Request, response: Response):
        return startSession(request, response, auth.login(body.username, body.password, clientIp(request)))

    @router.post("/api/register")
    def register(body: RegisterBody):
        auth.register(body.username, body.email, body.password)
        return {"ok": True}

    @router.post("/api/register/verify")
    def verifyRegistration(body: VerifyRegistrationBody, request: Request, response: Response):
        return startSession(request, response, auth.verifyRegistration(body.username, body.code, clientIp(request)))

    @router.post("/api/register/resend")
    def resendRegistrationCode(body: ResendCodeBody):
        auth.resendVerificationCode(body.username)
        return {"ok": True}

    # RQ3: always the same response, whether or not `identifier` matches an account -- the account's
    # existence is never revealed through this route.
    @router.post("/api/password-reset/request")
    def requestPasswordReset(body: PasswordResetRequestBody):
        auth.requestPasswordReset(body.identifier)
        return {"message": "If an account exists for that username or email, a reset code has been sent to it."}

    @router.post("/api/password-reset/confirm")
    def confirmPasswordReset(body: PasswordResetConfirmBody):
        auth.resetPassword(body.identifier, body.code, body.newPassword)
        return {"ok": True}

    @router.post("/api/logout")
    def logout(request: Request, response: Response):
        auth.logout(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    @router.get("/api/me")
    def me(request: Request):
        return {"username": auth.username(request.cookies.get(SESSION_COOKIE))}

    return router
