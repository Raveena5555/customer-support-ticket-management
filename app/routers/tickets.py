import logging
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.deps import get_current_user, rate_limit, require_admin, require_staff
from app.models import Category, Comment, Priority, Role, Ticket, TicketEvent, TicketStatus, User
from app.schemas import (
    AssignIn,
    CommentCreate,
    CommentOut,
    EventOut,
    ReplySuggestion,
    SimilarTicket,
    SummaryOut,
    TicketCreate,
    TicketList,
    TicketOut,
    TicketUpdate,
)
from app.services import ai_service, email_service

log = logging.getLogger(__name__)
router = APIRouter(prefix="/tickets", tags=["tickets"])


# ---------- helpers ----------
def get_ticket_or_404(db: Session, ticket_id: int, user: User) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    # Customers may only see their own tickets; hide existence of others with 404.
    if not ticket or (user.role == Role.customer and ticket.customer_id != user.id):
        raise HTTPException(404, "Ticket not found")
    return ticket


def visible_comments(ticket: Ticket, user: User) -> list[Comment]:
    if user.role == Role.customer:
        return [c for c in ticket.comments if not c.is_internal]
    return list(ticket.comments)


# ---------- background jobs (own DB session!) ----------
def run_ai_triage(ticket_id: int) -> None:
    db = SessionLocal()
    try:
        ticket = db.get(Ticket, ticket_id)
        if not ticket:
            return
        result = ai_service.triage_ticket(ticket.title, ticket.description)
        ticket.category = result["category"]
        ticket.priority = result["priority"]
        ticket.sentiment = result["sentiment"]
        ticket.ai_triaged = True
        db.commit()
        log.info("Ticket %s triaged: %s", ticket_id, result)
    finally:
        db.close()


def notify(background: BackgroundTasks, recipient: User | None, actor: User, ticket: Ticket, what: str) -> None:
    """Email someone about a ticket after the response is sent. Nobody is told about their own action."""
    if recipient and recipient.id != actor.id:
        background.add_task(
            email_service.send_email,
            recipient.email,
            f"Ticket #{ticket.id}: {what}",
            f"Ticket #{ticket.id} ({ticket.title}): {what}.\n\nSign in to HelpDesk to see it.",
        )


def record(ticket: Ticket, actor: User, field: str, old: str | None, new: str) -> None:
    ticket.events.append(TicketEvent(actor_id=actor.id, field=field, old_value=old, new_value=new))


# ---------- endpoints ----------
@router.post("", response_model=TicketOut, status_code=201)
def create_ticket(
    data: TicketCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(rate_limit),
):
    ticket = Ticket(title=data.title, description=data.description, customer_id=user.id)
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    background.add_task(run_ai_triage, ticket.id)  # runs after the response is sent
    return ticket


@router.get("", response_model=TicketList)
def list_tickets(
    status: TicketStatus | None = None,
    priority: Priority | None = None,
    category: Category | None = None,
    assignee_id: int | None = None,
    q: str | None = Query(None, description="Search in title/description"),
    sort: Literal["newest", "oldest", "priority"] = "newest",
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Ticket)
    if user.role == Role.customer:
        stmt = stmt.where(Ticket.customer_id == user.id)
    if status:
        stmt = stmt.where(Ticket.status == status)
    if priority:
        stmt = stmt.where(Ticket.priority == priority)
    if category:
        stmt = stmt.where(Ticket.category == category)
    if assignee_id:
        stmt = stmt.where(Ticket.assignee_id == assignee_id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Ticket.title.ilike(like), Ticket.description.ilike(like)))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    if sort == "oldest":
        stmt = stmt.order_by(Ticket.created_at.asc())
    elif sort == "priority":
        rank = case(
            (Ticket.priority == Priority.urgent, 4),
            (Ticket.priority == Priority.high, 3),
            (Ticket.priority == Priority.medium, 2),
            else_=1,
        )
        stmt = stmt.order_by(rank.desc(), Ticket.created_at.desc())
    else:
        stmt = stmt.order_by(Ticket.created_at.desc())

    items = db.scalars(stmt.offset((page - 1) * size).limit(size)).all()
    return TicketList(items=items, total=total, page=page, size=size)


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return get_ticket_or_404(db, ticket_id, user)


@router.patch("/{ticket_id}", response_model=TicketOut)
def update_ticket(
    ticket_id: int,
    data: TicketUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    ticket = get_ticket_or_404(db, ticket_id, user)
    changes = data.model_dump(exclude_unset=True)
    old_status = ticket.status
    for field, value in changes.items():
        old = getattr(ticket, field)
        if value is not None and value != old:
            record(ticket, user, field, old.value, value.value)
        setattr(ticket, field, value)
    if "status" in changes:
        done = changes["status"] in (TicketStatus.resolved, TicketStatus.closed)
        ticket.resolved_at = datetime.now(timezone.utc) if done else None
    db.commit()
    db.refresh(ticket)
    if ticket.status != old_status:
        notify(background, ticket.customer, user, ticket, f"status changed to {ticket.status.value.replace('_', ' ')}")
    return ticket


@router.patch("/{ticket_id}/assign", response_model=TicketOut)
def assign_ticket(
    ticket_id: int,
    data: AssignIn,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    ticket = get_ticket_or_404(db, ticket_id, user)
    assignee = db.get(User, data.assignee_id)
    if not assignee or assignee.role == Role.customer:
        raise HTTPException(400, "Assignee must be an agent or admin")
    changed = ticket.assignee_id != assignee.id
    started = ticket.status == TicketStatus.open
    if changed:
        record(ticket, user, "assignee", ticket.assignee and ticket.assignee.full_name, assignee.full_name)
        ticket.assignee_id = assignee.id
    if started:
        record(ticket, user, "status", ticket.status.value, TicketStatus.in_progress.value)
        ticket.status = TicketStatus.in_progress
    db.commit()
    db.refresh(ticket)
    if changed:
        notify(background, assignee, user, ticket, "assigned to you")
    if started:
        notify(background, ticket.customer, user, ticket, "status changed to in progress")
    return ticket


@router.delete("/{ticket_id}", status_code=204)
def delete_ticket(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    ticket = get_ticket_or_404(db, ticket_id, user)
    db.delete(ticket)
    db.commit()


# ---------- comments ----------
@router.post("/{ticket_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(
    ticket_id: int,
    data: CommentCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ticket = get_ticket_or_404(db, ticket_id, user)
    internal = data.is_internal and user.role != Role.customer  # customers can't write internal notes
    comment = Comment(ticket_id=ticket.id, author_id=user.id, body=data.body, is_internal=internal)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    if not internal:  # internal notes are never announced to anyone
        recipient = ticket.assignee if user.id == ticket.customer_id else ticket.customer
        notify(background, recipient, user, ticket, "new reply")
    return comment


@router.get("/{ticket_id}/history", response_model=list[EventOut])
def ticket_history(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ticket = get_ticket_or_404(db, ticket_id, user)
    # Customers only see status changes; the rest is internal to staff.
    return [e for e in ticket.events if user.role != Role.customer or e.field == "status"]


@router.get("/{ticket_id}/comments", response_model=list[CommentOut])
def list_comments(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ticket = get_ticket_or_404(db, ticket_id, user)
    return visible_comments(ticket, user)


# ---------- AI endpoints ----------
@router.get("/{ticket_id}/summary", response_model=SummaryOut)
def ticket_summary(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(rate_limit)):
    ticket = get_ticket_or_404(db, ticket_id, user)
    comments = [c.body for c in visible_comments(ticket, user)]
    summary = ai_service.summarize_ticket(ticket.title, ticket.description, comments)
    ticket.ai_summary = summary
    db.commit()
    return SummaryOut(ticket_id=ticket.id, summary=summary)


@router.post("/{ticket_id}/suggest-reply", response_model=ReplySuggestion)
def suggest_reply(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(require_staff)):
    ticket = get_ticket_or_404(db, ticket_id, user)
    comments = [c.body for c in ticket.comments if not c.is_internal]
    reply = ai_service.suggest_reply(ticket.title, ticket.description, ticket.category, comments)
    return ReplySuggestion(ticket_id=ticket.id, suggested_reply=reply)


@router.get("/{ticket_id}/similar", response_model=list[SimilarTicket])
def similar_tickets(
    ticket_id: int,
    threshold: float = Query(0.5, ge=0, le=1),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    """Duplicate detection. Simple text similarity; upgrade to embeddings later."""
    ticket = get_ticket_or_404(db, ticket_id, user)
    base = f"{ticket.title} {ticket.description}".lower()
    others = db.scalars(select(Ticket).where(Ticket.id != ticket.id).order_by(Ticket.id.desc()).limit(300)).all()
    results = []
    for other in others:
        score = SequenceMatcher(None, base, f"{other.title} {other.description}".lower()).ratio()
        if score >= threshold:
            results.append(SimilarTicket(id=other.id, title=other.title, status=other.status, similarity=round(score, 2)))
    return sorted(results, key=lambda r: r.similarity, reverse=True)[:5]
