"""AI features: triage, summary, reply suggestion.

Uses any OpenAI-compatible API (Groq, OpenAI, ...) when LLM_API_KEY is set.
Falls back to simple rule-based logic otherwise, so the project always runs.
"""
import json
import logging
import re

from openai import OpenAI

from app.config import settings
from app.models import Category, Priority, Sentiment

log = logging.getLogger(__name__)
_client: OpenAI | None = None


def _get_client() -> OpenAI | None:
    global _client
    if not settings.llm_api_key:
        return None
    if _client is None:
        _client = OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url, timeout=20)
    return _client


def _chat(system: str, user: str) -> str | None:
    client = _get_client()
    if client is None:
        return None
    try:
        resp = client.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0.2,
        )
        return resp.choices[0].message.content
    except Exception as exc:  # network, quota, etc. -> fall back
        log.warning("LLM call failed, using fallback: %s", exc)
        return None


# ---------------- Rule-based fallback ----------------
CATEGORY_KEYWORDS = {
    Category.billing: ["invoice", "charge", "charged", "refund", "payment", "billing", "subscription", "price"],
    Category.technical: ["error", "bug", "crash", "not working", "login fails", "slow", "outage", "down", "api"],
    Category.account: ["password", "account", "email change", "profile", "verify", "2fa", "locked", "sign in"],
    Category.shipping: ["delivery", "shipping", "package", "order", "tracking", "delayed", "courier"],
}
URGENT = ["urgent", "asap", "immediately", "outage", "fraud", "unauthorized", "hacked", "emergency"]
HIGH = ["not working", "cannot", "can't", "failed", "charged twice", "double charged", "crash", "error"]
LOW = ["question", "how to", "how do i", "feature request", "suggestion", "just wondering"]
NEGATIVE = ["angry", "terrible", "worst", "frustrated", "unacceptable", "disappointed", "horrible", "useless"]
POSITIVE = ["thanks", "thank you", "great", "love", "awesome", "happy"]


def _rule_based_triage(text: str) -> dict:
    t = text.lower()
    category = Category.general
    best = 0
    for cat, words in CATEGORY_KEYWORDS.items():
        score = sum(w in t for w in words)
        if score > best:
            best, category = score, cat

    if any(w in t for w in URGENT):
        priority = Priority.urgent
    elif any(w in t for w in HIGH):
        priority = Priority.high
    elif any(w in t for w in LOW):
        priority = Priority.low
    else:
        priority = Priority.medium

    if any(w in t for w in NEGATIVE):
        sentiment = Sentiment.negative
    elif any(w in t for w in POSITIVE):
        sentiment = Sentiment.positive
    else:
        sentiment = Sentiment.neutral
    return {"category": category, "priority": priority, "sentiment": sentiment}


# ---------------- Public functions ----------------
def triage_ticket(title: str, description: str) -> dict:
    text = f"{title}\n{description}"
    system = (
        "You triage customer support tickets. Reply with ONLY a JSON object with keys: "
        'category (billing|technical|account|shipping|general), '
        'priority (low|medium|high|urgent), sentiment (positive|neutral|negative).'
    )
    raw = _chat(system, text)
    if raw:
        try:
            data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            return {
                "category": Category(data["category"]),
                "priority": Priority(data["priority"]),
                "sentiment": Sentiment(data["sentiment"]),
            }
        except Exception as exc:
            log.warning("Could not parse LLM triage output (%s); using fallback", exc)
    return _rule_based_triage(text)


def summarize_ticket(title: str, description: str, comments: list[str]) -> str:
    thread = "\n".join(f"- {c}" for c in comments) or "(no comments yet)"
    raw = _chat(
        "Summarize this support ticket in 2-3 sentences: the problem, what has been tried, current state.",
        f"Title: {title}\nDescription: {description}\nComments:\n{thread}",
    )
    if raw:
        return raw.strip()
    short = description if len(description) <= 200 else description[:200] + "..."
    return f"{title}. {short} ({len(comments)} comment(s) so far.)"


def suggest_reply(title: str, description: str, category: Category, comments: list[str]) -> str:
    thread = "\n".join(f"- {c}" for c in comments) or "(no comments yet)"
    raw = _chat(
        "You are a polite, concise customer support agent. Draft a reply to the customer. "
        "Do not invent facts or promise refunds; ask for missing details if needed.",
        f"Category: {category.value}\nTitle: {title}\nDescription: {description}\nThread:\n{thread}",
    )
    if raw:
        return raw.strip()
    templates = {
        Category.billing: "We're sorry about the billing issue. Could you share the invoice number so we can review it right away?",
        Category.technical: "Sorry you're facing this problem. Could you share steps to reproduce it and any error message or screenshot?",
        Category.account: "Thanks for reaching out. For your security, please confirm the email on the account so we can help.",
        Category.shipping: "Apologies for the delay. Could you share your order number so we can check the delivery status?",
        Category.general: "Thanks for contacting us. Could you share a few more details so we can help you faster?",
    }
    return templates[category]
