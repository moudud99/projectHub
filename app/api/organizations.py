from uuid import UUID

from fastapi import APIRouter, Response, status

from app.core.dependencies import CurrentUser, DatabaseSession
from app.schemas.organization import OrganizationCreate, OrganizationResponse, OrganizationUpdate
from app.services.core import CoreService


router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("", response_model=list[OrganizationResponse])
def list_organizations(db: DatabaseSession, current_user: CurrentUser) -> list[OrganizationResponse]:
    return CoreService(db, current_user).list_organizations()


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create_organization(
    data: OrganizationCreate, db: DatabaseSession, current_user: CurrentUser
) -> OrganizationResponse:
    return CoreService(db, current_user).create_organization(data)


@router.get("/{organization_id}", response_model=OrganizationResponse)
def get_organization(organization_id: UUID, db: DatabaseSession, current_user: CurrentUser) -> OrganizationResponse:
    return CoreService(db, current_user).get_organization(organization_id)


@router.patch("/{organization_id}", response_model=OrganizationResponse)
def update_organization(
    organization_id: UUID, data: OrganizationUpdate, db: DatabaseSession, current_user: CurrentUser
) -> OrganizationResponse:
    return CoreService(db, current_user).update_organization(organization_id, data)


@router.delete("/{organization_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_organization(organization_id: UUID, db: DatabaseSession, current_user: CurrentUser) -> Response:
    CoreService(db, current_user).delete_organization(organization_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
