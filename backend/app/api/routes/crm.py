import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_org_membership
from app.core.database import get_db
from app.models.organization import OrganizationMember
from app.schemas.crm import CustomerDetailOut, CustomerUpdateRequest, PaginatedCustomersOut
from app.services import crm_service

router = APIRouter(prefix="/organizations/{org_id}/customers", tags=["CRM"])


@router.get("", response_model=PaginatedCustomersOut)
def list_customers(
    org_id: uuid.UUID,
    search: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> PaginatedCustomersOut:
    return crm_service.list_customers(
        db=db,
        org_id=org_id,
        search=search,
        platform=platform,
        tag_name=tag,
        limit=limit,
        offset=offset,
    )


@router.get("/{customer_id}", response_model=CustomerDetailOut)
def get_customer_detail(
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> CustomerDetailOut:
    return crm_service.get_customer_detail(db=db, org_id=org_id, customer_id=customer_id)


@router.patch("/{customer_id}", response_model=CustomerDetailOut)
def update_customer(
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> CustomerDetailOut:
    return crm_service.update_customer(
        db=db,
        org_id=org_id,
        customer_id=customer_id,
        payload=payload,
    )
