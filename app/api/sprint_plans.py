from uuid import UUID

from fastapi import APIRouter

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.sprint import (
    SprintPlanGenerateRequest,
    SprintPlanResponse,
    SprintPlanUpdate,
    SprintResponse,
)
from app.services.sprint_planning import SprintPlanningService

project_router = APIRouter(prefix="/projects/{project_id}/sprint-plans", tags=["sprint-plans"])
plan_router = APIRouter(prefix="/sprint-plans", tags=["sprint-plans"])


@project_router.post("", response_model=SprintPlanResponse, status_code=201)
def generate_sprint_plan(
    project_id: UUID,
    data: SprintPlanGenerateRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> SprintPlanResponse:
    return SprintPlanningService(db, current_user).generate_plan(project_id, data)


@project_router.get("", response_model=list[SprintPlanResponse])
def list_sprint_plans(
    project_id: UUID, db: DatabaseSession, current_user: CurrentUser
) -> list[SprintPlanResponse]:
    return SprintPlanningService(db, current_user).list_plans(project_id)


@plan_router.get("/{plan_id}", response_model=SprintPlanResponse)
def get_sprint_plan(
    plan_id: UUID, db: DatabaseSession, current_user: CurrentUser
) -> SprintPlanResponse:
    return SprintPlanningService(db, current_user).get_plan(plan_id)


@plan_router.patch("/{plan_id}", response_model=SprintPlanResponse)
def update_sprint_plan(
    plan_id: UUID, data: SprintPlanUpdate, db: DatabaseSession, current_user: CurrentUser
) -> SprintPlanResponse:
    return SprintPlanningService(db, current_user).update_plan(plan_id, data)


@plan_router.post("/{plan_id}/accept", response_model=SprintResponse)
def accept_sprint_plan(
    plan_id: UUID, db: DatabaseSession, current_user: CurrentUser
) -> SprintResponse:
    return SprintPlanningService(db, current_user).accept_plan(plan_id)


@plan_router.post("/{plan_id}/reject", response_model=SprintPlanResponse)
def reject_sprint_plan(
    plan_id: UUID, db: DatabaseSession, current_user: CurrentUser
) -> SprintPlanResponse:
    return SprintPlanningService(db, current_user).reject_plan(plan_id)
