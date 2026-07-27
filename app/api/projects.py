from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate
from app.services.core import CoreService


router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    db: DatabaseSession, current_user: CurrentUser, organization_id: UUID | None = Query(default=None)
) -> list[ProjectResponse]:
    return CoreService(db, current_user).list_projects(organization_id)


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, db: DatabaseSession, current_user: CurrentUser) -> ProjectResponse:
    return CoreService(db, current_user).create_project(data)


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project_id: UUID, db: DatabaseSession, current_user: CurrentUser) -> ProjectResponse:
    return CoreService(db, current_user).get_project(project_id)


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: UUID, data: ProjectUpdate, db: DatabaseSession, current_user: CurrentUser
) -> ProjectResponse:
    return CoreService(db, current_user).update_project(project_id, data)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: UUID, db: DatabaseSession, current_user: CurrentUser) -> Response:
    CoreService(db, current_user).delete_project(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
