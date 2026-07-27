import jwt
from fastapi import APIRouter, HTTPException, status

from app.core.dependencies import CurrentUser, DatabaseSession
from app.core.security import decode_token
from app.models.user import User
from app.schemas.auth import TokenPair, TokenRefresh, UserLogin, UserRegister, UserResponse
from app.services.auth import AuthService


router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(data: UserRegister, db: DatabaseSession) -> User:
    try:
        return AuthService(db).register(data)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error


@router.post("/login", response_model=TokenPair)
def login(data: UserLogin, db: DatabaseSession) -> TokenPair:
    try:
        return AuthService(db).login(data)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(error)) from error


@router.post("/refresh", response_model=TokenPair)
def refresh_tokens(data: TokenRefresh, db: DatabaseSession) -> TokenPair:
    try:
        user_id = decode_token(data.refresh_token, expected_type="refresh")
    except (ValueError, jwt.InvalidTokenError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token") from None

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    return AuthService(db).refresh(user)


@router.get("/me", response_model=UserResponse)
def get_me(current_user: CurrentUser) -> User:
    return current_user
