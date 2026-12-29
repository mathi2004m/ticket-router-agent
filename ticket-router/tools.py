"""Step 02: every tool has a typed input schema. Includes hybrid search."""
import os
from functools import lru_cache
from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi

DOCS = [
    "Refunds reach your bank account in 5 to 7 working days.",
    "To reset your password, click 'Forgot password' on the login page.",
    "Support is open Monday to Friday, 9 am to 6 pm IST.",
    "If the app crashes, update to the latest version and restart your phone.",
    "You can download invoices from Account > Billing.",
]


def tokens(text: str) -> list[str]:
    return [w.strip(".,?!'\"").lower() for w in text.split()]


@lru_cache
def index():
    bm25 = BM25Okapi([tokens(d) for d in DOCS])
    if os.getenv("SEARCH_MODE") == "keyword":   # for hosts with little memory
        return bm25, None, []
    from fastembed import TextEmbedding
    model = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=os.getenv("MODEL_CACHE"))
    return bm25, model, list(model.embed(DOCS))


def hybrid_search(query: str, k: int = 2) -> list[str]:
    """Keyword (BM25) and vector search, merged with reciprocal rank fusion."""
    bm25, model, vectors = index()
    keyword = bm25.get_scores(tokens(query))
    rankings = [keyword]
    if model:
        query_vector = next(iter(model.embed([query])))
        rankings.append([float(query_vector @ v) for v in vectors])

    fused = [0.0] * len(DOCS)
    for scores in rankings:
        ranked = sorted(range(len(DOCS)), key=lambda i: scores[i], reverse=True)
        for rank, i in enumerate(ranked):
            fused[i] += 1 / (60 + rank)
    best = sorted(range(len(DOCS)), key=lambda i: fused[i], reverse=True)[:k]
    return [DOCS[i] for i in best]


class SearchInput(BaseModel):
    query: str = Field(description="What to look up in the help docs")


class BugInput(BaseModel):
    summary: str = Field(description="One-line description of the bug")
    severity: Literal["low", "medium", "high"]


class RefundInput(BaseModel):
    order_id: str = Field(description="Order ID written in the ticket")
    amount: float = Field(gt=0, le=10000, description="Amount in rupees")


class EscalateInput(BaseModel):
    reason: str = Field(description="Why a person needs to handle this")


@tool(args_schema=SearchInput)
def search_help_docs(query: str) -> str:
    """Answer general questions using the help docs."""
    return "\n".join(hybrid_search(query))


@tool(args_schema=BugInput)
def create_bug_ticket(summary: str, severity: str) -> str:
    """File a bug for the technical team."""
    return f"Bug filed ({severity}): {summary}"


@tool(args_schema=RefundInput)
def issue_refund(order_id: str, amount: float) -> str:
    """Refund money. Use only if the ticket gives an order ID and amount."""
    return f"Refund of Rs {amount} issued for order {order_id} (simulated)"


@tool(args_schema=EscalateInput)
def escalate_to_human(reason: str) -> str:
    """Hand the ticket to a support agent when no other tool fits."""
    return f"Escalated: {reason}"


TOOLS = {t.name: t for t in (search_help_docs, create_bug_ticket, issue_refund, escalate_to_human)}
HIGH_RISK = {"issue_refund"}
