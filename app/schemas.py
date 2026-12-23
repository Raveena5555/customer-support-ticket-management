from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import Category, Priority, Role, Sentiment, TicketStatus


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth / Users ----------
class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=72)


class UserOut(ORMModel):
    id: int
    email: EmailStr
    full_name: str
    role: Role
    created_at: datetime


class RoleUpdate(BaseModel):
    role: Role


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ---------- Tickets ----------
class TicketCreate(BaseModel):
    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=5000)


class TicketUpdate(BaseModel):
    status: TicketStatus | None = None
    priority: Priority | None = None
    category: Category | None = None


class AssignIn(BaseModel):
    assignee_id: int


class TicketOut(ORMModel):
    id: int
    title: str
    description: str
    status: TicketStatus
    priority: Priority
    category: Category
    sentiment: Sentiment
    ai_triaged: bool
    ai_summary: str | None
    customer_id: int
    assignee_id: int | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class TicketList(BaseModel):
    items: list[TicketOut]
    total: int
    page: int
    size: int


# ---------- Comments ----------
class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=3000)
    is_internal: bool = False


class CommentOut(ORMModel):
    id: int
    ticket_id: int
    author_id: int
    body: str
    is_internal: bool
    created_at: datetime


class EventOut(ORMModel):
    id: int
    field: str
    old_value: str | None
    new_value: str
    actor_name: str
    created_at: datetime


class AttachmentOut(ORMModel):
    id: int
    filename: str
    content_type: str
    size: int
    created_at: datetime


# ---------- AI ----------
class SummaryOut(BaseModel):
    ticket_id: int
    summary: str


class ReplySuggestion(BaseModel):
    ticket_id: int
    suggested_reply: str


class SimilarTicket(BaseModel):
    id: int
    title: str
    status: TicketStatus
    similarity: float


# ---------- Analytics ----------
class AnalyticsOverview(BaseModel):
    total_tickets: int
    unassigned: int
    by_status: dict[str, int]
    by_priority: dict[str, int]
    by_category: dict[str, int]
    by_sentiment: dict[str, int]
    avg_resolution_hours: float | None
