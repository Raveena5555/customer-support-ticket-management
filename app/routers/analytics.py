from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_staff
from app.models import Ticket
from app.schemas import AnalyticsOverview

router = APIRouter(prefix="/analytics", tags=["analytics"], dependencies=[Depends(require_staff)])


def _group_count(db: Session, column) -> dict[str, int]:
    rows = db.execute(select(column, func.count()).group_by(column)).all()
    return {(k.value if hasattr(k, "value") else str(k)): n for k, n in rows}


@router.get("/overview", response_model=AnalyticsOverview)
def overview(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Ticket)) or 0
    unassigned = db.scalar(select(func.count()).select_from(Ticket).where(Ticket.assignee_id.is_(None))) or 0

    resolved = db.scalars(select(Ticket).where(Ticket.resolved_at.is_not(None))).all()
    hours = [
        (t.resolved_at.replace(tzinfo=None) - t.created_at.replace(tzinfo=None)).total_seconds() / 3600
        for t in resolved
    ]
    avg = round(sum(hours) / len(hours), 2) if hours else None

    return AnalyticsOverview(
        total_tickets=total,
        unassigned=unassigned,
        by_status=_group_count(db, Ticket.status),
        by_priority=_group_count(db, Ticket.priority),
        by_category=_group_count(db, Ticket.category),
        by_sentiment=_group_count(db, Ticket.sentiment),
        avg_resolution_hours=avg,
    )
