"""Load a CSV dataset of support tickets into the database.

Usage:
    python -m scripts.load_dataset data/sample_tickets.csv
    python -m scripts.load_dataset path/to/customer_support_tickets.csv --limit 500 --triage

Works with: the bundled sample, the Kaggle "Customer Support Ticket Dataset",
and the Bitext Customer Support dataset (columns: instruction, category, intent).
Use --triage to let the AI service label tickets instead of using dataset labels.
"""
import argparse
import csv
import secrets

from sqlalchemy import select

from app.database import SessionLocal
from app.migrate import run_migrations
from app.models import Category, Priority, Role, Ticket, User
from app.security import hash_password
from app.services import ai_service

TITLE_COLS = ["subject", "Ticket Subject", "title", "intent"]
DESC_COLS = ["description", "Ticket Description", "instruction", "text", "body"]
CAT_COLS = ["category", "Ticket Type", "type"]
PRIO_COLS = ["priority", "Ticket Priority"]

CATEGORY_MAP = {
    "billing": Category.billing, "refund": Category.billing, "payment": Category.billing, "invoice": Category.billing,
    "technical": Category.technical, "product inquiry": Category.technical,
    "account": Category.account, "cancellation": Category.account,
    "shipping": Category.shipping, "delivery": Category.shipping, "order": Category.shipping,
}
PRIORITY_MAP = {"low": Priority.low, "medium": Priority.medium, "high": Priority.high,
                "urgent": Priority.urgent, "critical": Priority.urgent}


def pick(row: dict, cols: list[str]) -> str | None:
    for c in cols:
        if row.get(c):
            return row[c].strip()
    return None


def map_category(raw: str | None) -> Category:
    raw = (raw or "").lower()
    for key, cat in CATEGORY_MAP.items():
        if key in raw:
            return cat
    return Category.general


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_path")
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--triage", action="store_true", help="label tickets with the AI service")
    args = parser.parse_args()

    run_migrations()
    with SessionLocal() as db:
        customer = db.scalar(select(User).where(User.email == "demo.customer@example.com"))
        password = None
        if not customer:
            password = secrets.token_urlsafe(12)
            customer = User(email="demo.customer@example.com", full_name="Demo Customer",
                            hashed_password=hash_password(password), role=Role.customer)
            db.add(customer)
            db.commit()
            db.refresh(customer)

        count = 0
        with open(args.csv_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if count >= args.limit:
                    break
                title = pick(row, TITLE_COLS)
                desc = pick(row, DESC_COLS)
                if not title or not desc:
                    continue
                title, desc = title[:200], desc[:5000]
                if len(title) < 5 or len(desc) < 10:
                    continue
                if args.triage:
                    r = ai_service.triage_ticket(title, desc)
                    ticket = Ticket(title=title, description=desc, customer_id=customer.id, ai_triaged=True,
                                    category=r["category"], priority=r["priority"], sentiment=r["sentiment"])
                else:
                    ticket = Ticket(title=title, description=desc, customer_id=customer.id,
                                    category=map_category(pick(row, CAT_COLS)),
                                    priority=PRIORITY_MAP.get((pick(row, PRIO_COLS) or "").lower(), Priority.medium))
                db.add(ticket)
                count += 1
        db.commit()
    print(f"Loaded {count} tickets. Demo customer: demo.customer@example.com")
    if password:
        print(f"Demo customer password (shown only once): {password}")


if __name__ == "__main__":
    main()
