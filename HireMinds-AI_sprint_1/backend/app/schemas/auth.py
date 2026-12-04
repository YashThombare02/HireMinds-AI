"""
Pydantic schemas for Authentication Tokens and JWT payloads.
"""
from typing import Optional
from pydantic import BaseModel, EmailStr, Field
from app.schemas.user import UserResponse


class TokenResponse(BaseModel):
    """
    Schema returned upon successful authentication.
    """
    access_token: str = Field(..., description="Signed JWT Bearer access token")
    token_type: str = Field("bearer", description="Token type (bearer)")
    expires_in: int = Field(..., description="Access token expiration in seconds")
    user: UserResponse = Field(..., description="Authenticated user details")
    refresh_token: Optional[str] = Field(None, description="Use POST /auth/refresh to get a new access token")
    refresh_expires_in: Optional[int] = Field(None, description="Refresh token lifetime in seconds")


class TokenPayload(BaseModel):
    """
    Schema for decoded claims inside the JWT token.
    """
    sub: Optional[str] = None
    user_id: Optional[int] = None
    role: Optional[str] = None
    exp: Optional[int] = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=8, max_length=128)


class MessageResponse(BaseModel):
    message: str
