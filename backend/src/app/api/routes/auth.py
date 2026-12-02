import uuid
from typing import Annotated, TypedDict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    Principal,
    get_current_principal,
    get_current_user_id,
    require_internal_key,
)
from app.core import ratelimit
from app.db.models import User
from app.db.session import get_session
from app.jobs.enqueue import EnqueueError
from app.schemas.auth import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    EmailRequest,
    GoogleSignInRequest,
    LoginOut,
    LoginRequest,
    MeOut,
    RefreshRequest,
    ResetPasswordRequest,
    SignupRequest,
    StatusOut,
    TokenOut,
    UserOut,
    VerifyCodeRequest,
    VerifyEmailRequest,
)
from app.services import account_deletion, google_signin
from app.services import auth as auth_service
from app.services import passwords as passwords_service
from app.services import sessions as sessions_service
from app.services import sign_in_codes as sign_in_codes_service

router = APIRouter(prefix="/auth", tags=["auth"])

Session = Annotated[AsyncSession, Depends(get_session)]
internal = [Depends(require_internal_key)]
  

@router.post("/signup", status_code=202, response_model=StatusOut, dependencies=internal)
async def signup(body: SignupRequest, request: Request, session: Session) -> StatusOut:
    await ratelimit.enforce(  
        (ratelimit.SIGNUP_IP, ratelimit.client_ip(request)),
        (ratelimit.SIGNUP_EMAIL, auth_service.normalize_email(body.email)),
    )
    try:
        await auth_service.signup(session, body.email, body.name, body.password)
    except EnqueueError as exc:
        raise HTTPException(502, "Could not queue the verification email") from exc
    return StatusOut(status="verification_sent")


@router.post(
    "/resend-verification", status_code=202, response_model=StatusOut, dependencies=internal
)
async def resend_verification(
    body: EmailRequest, request: Request, session: Session
) -> StatusOut:
    await ratelimit.enforce( 
        (ratelimit.RESEND_EMAIL, auth_service.normalize_email(body.email)),
        (ratelimit.RESEND_IP, ratelimit.client_ip(request)),
    )
    try:
        await auth_service.resend_verification(session, body.email)
    except EnqueueError as exc:
        raise HTTPException(502, "Could not queue the verification email") from exc
    return StatusOut(status="verification_sent")


@router.post("/verify-email", response_model=LoginOut, dependencies=internal)
async def verify_email(
    body: VerifyEmailRequest, request: Request, session: Session
) -> LoginOut:
    await ratelimit.enforce(
        (ratelimit.VERIFY_IP, ratelimit.client_ip(request)),
        (ratelimit.VERIFY_TOKEN, body.token),
    )
    user = await auth_service.verify_email(session, body.token)
    if user is None:
        raise HTTPException(400, "Invalid or expired verification link")

    tokens = await sessions_service.start_session(session, user)
    return LoginOut(
        **_token_out(tokens), user=UserOut(id=user.id, email=user.email, name=user.name)
    )

@router.post("/verify-email/code", response_model=LoginOut, dependencies=internal)
async def verify_email_code(body: VerifyCodeRequest, request: Request, session: Session) -> LoginOut:
    await ratelimit.enforce(
        (ratelimit.VERIFY_IP, ratelimit.client_ip(request)),
        (ratelimit.VERIFY_CODE_EMAIL, auth_service.normalize_email(body.email)),
    )
    user = await auth_service.verify_email_code(session, body.email, body.code)
    if user is None:
        raise HTTPException(400, "Invalid or expired code")

    tokens = await sessions_service.start_session(session, user)
    return LoginOut(
        **_token_out(tokens), user=UserOut(id=user.id, email=user.email, name=user.name)
    )

@router.post("/google", response_model=LoginOut, dependencies=internal)
async def google_sign_in(body: GoogleSignInRequest, request: Request, session: Session) -> LoginOut:
    await ratelimit.enforce((ratelimit.GOOGLE_IP, ratelimit.client_ip(request)))
    try:
        identity = await google_signin.exchange_code(body.code, body.code_verifier, body.nonce)
        user = await auth_service.sign_in_with_google(session, identity)
    except google_signin.GoogleSignInNotConfigured as exc:
        raise HTTPException(503, "Google sign-in is not configured") from exc
    except google_signin.GoogleSignInError as exc:
        raise HTTPException(400, exc.reason) from exc

    tokens = await sessions_service.start_session(session, user)
    return LoginOut(**_token_out(tokens), user=UserOut(id=user.id, email=user.email, name=user.name))


@router.post("/sign-in-code", status_code=202, response_model=StatusOut, dependencies=internal)
async def request_sign_in_code(body: EmailRequest, request: Request, session: Session) -> StatusOut:
    await ratelimit.enforce(
        (ratelimit.SIGNIN_CODE_REQUEST_IP, ratelimit.client_ip(request)),
        (ratelimit.SIGNIN_CODE_REQUEST_EMAIL, auth_service.normalize_email(body.email)),
    )
    await sign_in_codes_service.request_code(session, body.email)
    return StatusOut(status="code_requested")


@router.post("/sign-in-code/verify", response_model=LoginOut, dependencies=internal)
async def verify_sign_in_code(body: VerifyCodeRequest, request: Request, session: Session) -> LoginOut:
    await ratelimit.enforce(
        (ratelimit.SIGNIN_CODE_VERIFY_IP, ratelimit.client_ip(request)),
        (ratelimit.SIGNIN_CODE_VERIFY_EMAIL, auth_service.normalize_email(body.email)),
    )
    user = await sign_in_codes_service.verify_code(session, body.email, body.code)
    if user is None:
        raise HTTPException(400, "Invalid or expired code")

    tokens = await sessions_service.start_session(session, user)
    return LoginOut(**_token_out(tokens), user=UserOut(id=user.id, email=user.email, name=user.name))


@router.get("/me", response_model=MeOut)
async def me(user_id: Annotated[uuid.UUID, Depends(get_current_user_id)], session: Session) -> MeOut:
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(404, "User not found")
    return MeOut(
        id=user.id,
        email=user.email,
        name=user.name,
        has_password=user.password_hash is not None,
        google_linked=user.google_sub is not None,
    )

class _TokenFields(TypedDict):
    access_token: str
    expires_in: int
    refresh_token: str | None
    refresh_expires_in: int | None


def _token_out(tokens: sessions_service.IssuedTokens) -> _TokenFields:
    return {
        "access_token": tokens.access_token,
        "expires_in": tokens.expires_in,
        "refresh_token": tokens.refresh_token,
        "refresh_expires_in": tokens.refresh_expires_in,
    }


@router.post("/login", response_model=LoginOut, dependencies=internal)
async def login(body: LoginRequest, request: Request, session: Session) -> LoginOut:
    ip = ratelimit.client_ip(request)
    account = auth_service.normalize_email(body.email)
    await ratelimit.enforce_peek(
        (ratelimit.LOGIN_FAIL_ACCOUNT, account),
        (ratelimit.LOGIN_FAIL_IP, ip),
    )
    try:
        user = await auth_service.check_credentials(session, body.email, body.password)
    except auth_service.InvalidCredentials as exc:
        await ratelimit.consume(ratelimit.LOGIN_FAIL_ACCOUNT, account)
        await ratelimit.consume(ratelimit.LOGIN_FAIL_IP, ip)
        raise HTTPException(401, "Invalid email or password") from exc
    except auth_service.EmailNotVerified as exc:
        raise HTTPException(403, "Email not verified") from exc
    await ratelimit.reset(ratelimit.LOGIN_FAIL_ACCOUNT, account)

    tokens = await sessions_service.start_session(session, user)
    return LoginOut(
        **_token_out(tokens), user=UserOut(id=user.id, email=user.email, name=user.name)
    )


@router.post("/refresh", response_model=TokenOut, dependencies=internal)
async def refresh(body: RefreshRequest, request: Request, session: Session) -> TokenOut:
    await ratelimit.enforce((ratelimit.REFRESH_IP, ratelimit.client_ip(request)))
    try:
        tokens = await sessions_service.refresh(session, body.refresh_token)
    except sessions_service.InvalidRefreshToken as exc:
        raise HTTPException(401, "Invalid or expired refresh token") from exc
    return TokenOut(**_token_out(tokens))


@router.post("/logout", status_code=204, dependencies=internal)
async def logout(body: RefreshRequest, request: Request, session: Session) -> Response:
    await ratelimit.enforce((ratelimit.LOGOUT_IP, ratelimit.client_ip(request)))
    await sessions_service.logout(session, body.refresh_token)
    return Response(status_code=204)

@router.post("/password/forgot", status_code=202, response_model=StatusOut, dependencies=internal)
async def forgot_password(body: EmailRequest, request: Request, session: Session) -> StatusOut:
    await ratelimit.enforce(
        (ratelimit.RESET_REQUEST_IP, ratelimit.client_ip(request)),
        (ratelimit.RESET_REQUEST_EMAIL, auth_service.normalize_email(body.email)),
    )
    await passwords_service.request_reset(session, body.email)
    return StatusOut(status="reset_requested")


@router.post("/password/reset", response_model=LoginOut, dependencies=internal)
async def reset_password(body: ResetPasswordRequest, request: Request, session: Session) -> LoginOut:
    await ratelimit.enforce(
        (ratelimit.RESET_IP, ratelimit.client_ip(request)),
        (ratelimit.RESET_TOKEN, body.token),
    )
    try:
        user = await passwords_service.reset_password(session, body.token, body.password)
    except passwords_service.InvalidResetToken as exc:
        raise HTTPException(400, "Invalid or expired reset link") from exc

    tokens = await sessions_service.start_session(session, user)
    return LoginOut(**_token_out(tokens), user=UserOut(id=user.id, email=user.email, name=user.name))


@router.post("/password/change", status_code=204)
async def change_password(
    body: ChangePasswordRequest,
    principal: Annotated[Principal, Depends(get_current_principal)],
    session: Session,
) -> Response:
    user_key = str(principal.user_id)
    await ratelimit.enforce_peek((ratelimit.PASSWORD_CHANGE_FAIL, user_key))
    try:
        await passwords_service.change_password(
            session, principal.user_id, principal.session_id, body.current_password, body.new_password
        )
    except passwords_service.WrongPassword as exc:
        await ratelimit.consume(ratelimit.PASSWORD_CHANGE_FAIL, user_key)
        raise HTTPException(400, "Current password is incorrect") from exc
    except passwords_service.SamePassword as exc:
        raise HTTPException(409, "New password must be different") from exc
    return Response(status_code=204)


@router.post("/logout-all", status_code=204)
async def logout_all(
    principal: Annotated[Principal, Depends(get_current_principal)], session: Session
) -> Response:
    await ratelimit.enforce((ratelimit.ACCOUNT_SECURITY, str(principal.user_id)))
    await sessions_service.revoke_all_sessions(session, principal.user_id)
    return Response(status_code=204)


# ---------- account deletion ----------


@router.post("/account/deletion-code", status_code=202, response_model=StatusOut)
async def request_account_deletion_code(
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)], session: Session
) -> StatusOut:
    """Only for accounts without a password, which confirm deletion with an emailed code."""
    await ratelimit.enforce((ratelimit.DELETION_CODE_REQUEST, str(user_id)))
    try:
        await account_deletion.request_code(session, user_id)
    except account_deletion.UserNotFound as exc:
        raise HTTPException(404, "User not found") from exc
    except account_deletion.HasPassword as exc:
        raise HTTPException(409, "This account confirms deletion with its password") from exc
    except EnqueueError as exc:
        raise HTTPException(502, "Could not queue the email") from exc
    return StatusOut(status="code_requested")


@router.delete("/account", status_code=204)
async def delete_account(
    body: DeleteAccountRequest,
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
    session: Session,
) -> Response:
    user_key = str(user_id)
    await ratelimit.enforce_peek((ratelimit.ACCOUNT_DELETE_FAIL, user_key))
    try:
        await account_deletion.verify_proof(session, user_id, body.current_password, body.code)
    except account_deletion.UserNotFound as exc:
        raise HTTPException(404, "User not found") from exc
    except account_deletion.ProofRequired as exc:
        raise HTTPException(422, f"{exc.needed} is required for this account") from exc
    except account_deletion.WrongProof as exc:
        await ratelimit.consume(ratelimit.ACCOUNT_DELETE_FAIL, user_key)
        detail = "Current password is incorrect" if exc.kind == "current_password" else "Invalid or expired code"
        raise HTTPException(400, detail) from exc
    await account_deletion.delete_account(session, user_id)
    return Response(status_code=204)
