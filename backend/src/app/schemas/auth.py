import uuid
from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field


def _fits_bcrypt(value: str) -> str:
    if len(value.encode()) > 72:
        raise ValueError("Password must be at most 72 bytes")
    return value


NewPassword = Annotated[str, Field(min_length=8), AfterValidator(_fits_bcrypt)]


class SignupRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    password: NewPassword


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: NewPassword


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: NewPassword


class EmailRequest(BaseModel):
    email: EmailStr


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str


class StatusOut(BaseModel):
    status: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_token: str | None
    refresh_expires_in: int | None


class LoginOut(TokenOut):
    user: UserOut


class VerifyCodeRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")

class GoogleSignInRequest(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    code_verifier: str = Field(min_length=43, max_length=128)
    nonce: str = Field(min_length=16, max_length=128)


class MeOut(UserOut):
    has_password: bool
    google_linked: bool

class DeleteAccountRequest(BaseModel):
    """Accounts with a password send current_password; accounts without one send the emailed code."""

    current_password: str | None = Field(default=None, min_length=1, max_length=1024)
    code: str | None = Field(default=None, pattern=r"^\d{6}$")
