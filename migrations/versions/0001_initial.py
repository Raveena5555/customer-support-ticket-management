"""Initial tables. Tables that already exist (from before migrations) are left as they are."""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    def table(name, *columns, indexes=(), unique=()):
        if name in existing:
            return
        op.create_table(name, sa.Column("id", sa.Integer, primary_key=True), *columns)
        for col in indexes:
            op.create_index(f"ix_{name}_{col}", name, [col])
        for col in unique:
            op.create_index(f"ix_{name}_{col}", name, [col], unique=True)

    def ref(name, target, nullable=False):
        return sa.Column(name, sa.Integer, sa.ForeignKey(f"{target}.id"), nullable=nullable)

    def col(name, type_, nullable=False):
        return sa.Column(name, type_, nullable=nullable)

    table("users",
          col("email", sa.String(255)), col("full_name", sa.String(120)), col("hashed_password", sa.String(255)),
          col("role", sa.Enum("customer", "agent", "admin", name="role")), col("created_at", TZ),
          unique=["email"])
    table("tickets",
          col("title", sa.String(200)), col("description", sa.Text),
          col("status", sa.Enum("open", "in_progress", "resolved", "closed", name="ticketstatus")),
          col("priority", sa.Enum("low", "medium", "high", "urgent", name="priority")),
          col("category", sa.Enum("billing", "technical", "account", "shipping", "general", name="category")),
          col("sentiment", sa.Enum("positive", "neutral", "negative", name="sentiment")),
          col("ai_triaged", sa.Boolean), col("ai_summary", sa.Text, True),
          ref("customer_id", "users"), ref("assignee_id", "users", True),
          col("created_at", TZ), col("updated_at", TZ), col("resolved_at", TZ, True),
          indexes=["status", "priority", "category", "customer_id", "assignee_id"])
    table("comments",
          ref("ticket_id", "tickets"), ref("author_id", "users"), col("body", sa.Text),
          col("is_internal", sa.Boolean), col("created_at", TZ), indexes=["ticket_id"])
    table("ticket_events",
          ref("ticket_id", "tickets"), ref("actor_id", "users"), col("field", sa.String(20)),
          col("old_value", sa.String(120), True), col("new_value", sa.String(120)), col("created_at", TZ),
          indexes=["ticket_id"])
    table("attachments",
          ref("ticket_id", "tickets"), ref("uploader_id", "users"), col("filename", sa.String(200)),
          col("content_type", sa.String(100)), col("size", sa.Integer), col("data", sa.LargeBinary),
          col("created_at", TZ), indexes=["ticket_id"])


def downgrade() -> None:
    for name in ("attachments", "ticket_events", "comments", "tickets", "users"):
        op.drop_table(name)
