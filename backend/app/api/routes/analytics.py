import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_org_membership
from app.core.database import get_db
from app.models.organization import OrganizationMember
from app.schemas.analytics import AnalyticsOverviewOut
from app.services import analytics_service

router = APIRouter(prefix="/organizations/{org_id}/analytics", tags=["Analytics"])


@router.get("/overview", response_model=AnalyticsOverviewOut)
def get_analytics_overview(
    org_id: uuid.UUID,
    days: int | None = Query(default=30, ge=0, le=365),
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewOut:
    return analytics_service.get_analytics_overview(db=db, org_id=org_id, days=days or None)


@router.get("/export.csv")
def export_analytics_csv(
    org_id: uuid.UUID,
    days: int | None = Query(default=30, ge=0, le=365),
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> Response:
    csv_text = analytics_service.export_analytics_csv(db=db, org_id=org_id, days=days or None)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="omnidesk-analytics.csv"'},
    )
