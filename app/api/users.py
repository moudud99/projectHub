from fastapi import APIRouter, HTTPException, status

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.user_skill import UserSkillsResponse, UserSkillsUpdate
from app.services.user_skill import UserSkillService, UserSkillUpdateConflictError

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me/skills", response_model=UserSkillsResponse)
def get_my_skills(db: DatabaseSession, current_user: CurrentUser) -> UserSkillsResponse:
    skills = UserSkillService(db, current_user).list_skills()
    return UserSkillsResponse(skills=[skill.name for skill in skills])


@router.put("/me/skills", response_model=UserSkillsResponse)
def replace_my_skills(
    data: UserSkillsUpdate, db: DatabaseSession, current_user: CurrentUser
) -> UserSkillsResponse:
    try:
        skills = UserSkillService(db, current_user).replace_skills(data.skills)
    except UserSkillUpdateConflictError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    return UserSkillsResponse(skills=[skill.name for skill in skills])
