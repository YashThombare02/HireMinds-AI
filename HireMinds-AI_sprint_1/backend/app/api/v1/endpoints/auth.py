"""
Authentication and User Management endpoints for HireMinds AI
Supports candidate/recruiter registration, login, profile inspection, and RBAC demonstration.
"""
from datetime import timedelta
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import client_ip, login_limiter, reset_limiter
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    create_refresh_token,
    decode_password_reset_token,
    decode_refresh_token,
    get_password_hash,
    password_fingerprint,
    verify_password,
)
from app.api.deps import (
    get_current_user,
    require_candidate,
    require_recruiter,
    check_resource_owner,
)
from app.models.user import User, UserRole
from app.schemas.user import UserRegister, UserLogin, UserResponse
from app.schemas.auth import (
    MessageResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    RefreshRequest,
    TokenResponse,
)
from app.services import notification_service

router = APIRouter()


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new Candidate or Recruiter",
    description="Registers a new user account. Validates email uniqueness and hashes password with Argon2id.",
)
def register(
    user_in: UserRegister,
    db: Session = Depends(get_db),
) -> User:
    # Check if email is already taken
    existing_user = db.query(User).filter(User.email == user_in.email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    # Disallow self-registration as ADMIN for security
    if user_in.role == UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admin accounts cannot be self-registered.",
        )

    # Hash password with Argon2
    hashed_pwd = get_password_hash(user_in.password)

    # Create user entity
    new_user = User(
        email=user_in.email,
        hashed_password=hashed_pwd,
        full_name=user_in.full_name,
        role=user_in.role,
        is_active=True,
        is_verified=False,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


def _token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(subject=user.email, role=user.role.value, user_id=user.id),
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
        refresh_token=create_refresh_token(user),
        refresh_expires_in=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many attempts. Please wait and try again.",
        headers={"Retry-After": str(retry_after)},
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="User Login",
    description="Authenticates user using email and password, returning a signed JWT access token "
    "and a refresh token. Repeated failures from one client are answered with 429.",
)
def login(
    login_data: UserLogin,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    window = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
    limit = settings.LOGIN_RATE_LIMIT_ATTEMPTS
    ip = client_ip(request)
    pair_key = f"{ip}|{login_data.email.lower()}"
    ip_key = f"ip:{ip}"
    wait = max(
        login_limiter.retry_after(pair_key, limit, window),
        login_limiter.retry_after(ip_key, limit * 4, window),
    )
    if wait:
        raise _too_many(wait)

    user = db.query(User).filter(User.email == login_data.email).first()
    # Unknown emails count too, so the limiter does not reveal which accounts exist.
    if not user or not verify_password(login_data.password, user.hashed_password):
        login_limiter.record(pair_key, window)
        login_limiter.record(ip_key, window)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive. Please contact support.",
        )

    login_limiter.reset(pair_key)
    return _token_response(user)


@router.post(
    "/login/oauth",
    response_model=TokenResponse,
    include_in_schema=True,
    summary="OAuth2 compatible Login for Swagger UI",
)
def login_oauth(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    Standard OAuth2 password form handler for interactive Swagger UI authentication.
    """
    return login(UserLogin(email=form_data.username, password=form_data.password), request=request, db=db)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh the access token",
    description="Exchanges a valid refresh token for a new access token and a new refresh token. "
    "Refresh tokens stop working when the password changes.",
)
def refresh_token(body: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_refresh_token(body.refresh_token)
    if payload is None:
        raise invalid
    user = db.query(User).filter(User.id == payload.get("user_id"), User.email == payload.get("sub")).first()
    if user is None or payload.get("pwd") != password_fingerprint(user.hashed_password):
        raise invalid
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive. Please contact support.")
    return _token_response(user)


_RESET_ACK = "If an account exists for that email, a password reset link has been sent."


@router.post(
    "/password-reset/request",
    response_model=MessageResponse,
    summary="Request a password reset email",
    description="Always answers the same way, whether or not the email is registered. "
    "The email is only sent when SMTP is configured.",
)
def request_password_reset(
    body: PasswordResetRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> MessageResponse:
    window = settings.PASSWORD_RESET_RATE_LIMIT_WINDOW_SECONDS
    key = f"{client_ip(request)}|{body.email.lower()}"
    wait = reset_limiter.retry_after(key, settings.PASSWORD_RESET_RATE_LIMIT_ATTEMPTS, window)
    if wait:
        raise _too_many(wait)
    reset_limiter.record(key, window)

    user = db.query(User).filter(User.email == body.email).first()
    if user is not None and user.is_active:
        token = create_password_reset_token(user)
        notification_service.notify(
            db,
            user.id,
            "password_reset",
            "Reset your HireMinds AI password",
            f"We received a request to reset your password. The link works once and expires in "
            f"{settings.PASSWORD_RESET_EXPIRE_MINUTES} minutes. If this was not you, ignore this message.",
            link=f"/reset-password?token={token}",
            email=True,
            background_tasks=background_tasks,
        )
    return MessageResponse(message=_RESET_ACK)


@router.post(
    "/password-reset/confirm",
    response_model=MessageResponse,
    summary="Set a new password with a reset token",
    description="The token works once: it is tied to the current password, so it stops working after use.",
)
def confirm_password_reset(body: PasswordResetConfirm, db: Session = Depends(get_db)) -> MessageResponse:
    invalid = HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")
    payload = decode_password_reset_token(body.token)
    if payload is None:
        raise invalid
    user = db.query(User).filter(User.id == payload.get("user_id"), User.email == payload.get("sub")).first()
    if user is None or not user.is_active or payload.get("pwd") != password_fingerprint(user.hashed_password):
        raise invalid
    user.hashed_password = get_password_hash(body.new_password)
    db.commit()
    return MessageResponse(message="Password updated. Please sign in with your new password.")


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Current User Profile",
    description="Returns the profile details of the currently authenticated user.",
)
def read_current_user_profile(
    current_user: User = Depends(get_current_user),
) -> User:
    return current_user


@router.get(
    "/candidate/profile",
    status_code=status.HTTP_200_OK,
    summary="Candidate Protected Route",
    description="Protected route accessible only by users with the Candidate or Admin role.",
)
def get_candidate_dashboard_info(
    current_user: User = Depends(require_candidate),
) -> dict:
    return {
        "message": f"Welcome to candidate portal, {current_user.full_name}",
        "role": current_user.role.value,
        "email": current_user.email,
    }


@router.get(
    "/recruiter/profile",
    status_code=status.HTTP_200_OK,
    summary="Recruiter Protected Route",
    description="Protected route accessible only by users with the Recruiter or Admin role.",
)
def get_recruiter_dashboard_info(
    current_user: User = Depends(require_recruiter),
) -> dict:
    return {
        "message": f"Welcome to recruiter portal, {current_user.full_name}",
        "role": current_user.role.value,
        "email": current_user.email,
    }


@router.get(
    "/users/{user_id}/private-data",
    status_code=status.HTTP_200_OK,
    summary="Access Private User Resource",
    description="Demonstrates strict ownership check: users can only access their own private data.",
)
def get_private_user_resource(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    # Enforce resource ownership
    check_resource_owner(resource_owner_id=user_id, current_user=current_user)

    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    return {
        "user_id": target_user.id,
        "email": target_user.email,
        "full_name": target_user.full_name,
        "private_data": "CONFIDENTIAL: Only authorized owner or admin can read this.",
    }
