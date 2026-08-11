from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.user import User, UserSkill
from app.schemas.user_skill import normalize_skill_name


class UserSkillUpdateConflictError(Exception):
    """Raised when concurrent writes prevent an atomic skill replacement."""


class UserSkillService:
    def __init__(self, db: Session, user: User) -> None:
        self.db = db
        self.user = user

    def list_skills(self) -> list[UserSkill]:
        query = (
            select(UserSkill)
            .where(UserSkill.user_id == self.user.id)
            .order_by(UserSkill.normalized_name, UserSkill.id)
        )
        return list(self.db.scalars(query))

    def replace_skills(self, names: list[str]) -> list[UserSkill]:
        """Replace all of the current user's skills in one transaction."""
        try:
            # Serialize replacements for this user so concurrent PUT requests remain atomic.
            self.db.execute(
                select(User.id).where(User.id == self.user.id).with_for_update()
            ).scalar_one()
            self.db.execute(delete(UserSkill).where(UserSkill.user_id == self.user.id))
            self.db.add_all(
                UserSkill(
                    user_id=self.user.id,
                    name=name,
                    normalized_name=normalize_skill_name(name),
                )
                for name in names
            )
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise UserSkillUpdateConflictError(
                "Skills changed concurrently; reload them and try again"
            ) from error

        return self.list_skills()
