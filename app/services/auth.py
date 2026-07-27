from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, create_refresh_token, hash_password, verify_password
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.auth import TokenPair, UserLogin, UserRegister


class AuthService:
    def __init__(self, db: Session) -> None:
        self.users = UserRepository(db)

    def register(self, data: UserRegister) -> User:
        user = User(
            username=data.username,
            email=str(data.email),
            hashed_password=hash_password(data.password),
        )
        try:
            return self.users.save(user)
        except IntegrityError as error:
            self.users.db.rollback()
            constraint = str(error.orig)
            if "users_email_key" in constraint:
                raise ValueError("Email is already registered") from error
            raise ValueError("Username is already taken") from error

    def login(self, data: UserLogin) -> TokenPair:
        user = self.users.get_by_email(str(data.email))
        if user is None or not verify_password(data.password, user.hashed_password):
            raise ValueError("Invalid email or password")
        return self._tokens_for(user)

    def refresh(self, user: User) -> TokenPair:
        return self._tokens_for(user)

    @staticmethod
    def _tokens_for(user: User) -> TokenPair:
        return TokenPair(
            access_token=create_access_token(user.id),
            refresh_token=create_refresh_token(user.id),
        )
