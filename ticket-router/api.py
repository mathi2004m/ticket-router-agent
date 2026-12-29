"""FastAPI endpoints and the web dashboard."""
import os
import secrets
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from db import add_ticket, get_logs, init_db, list_tickets
from graph import get_graph
from tasks import claim_decision, config, is_decided, resume_ticket, start_ticket

ADMIN_KEY = os.getenv("ADMIN_KEY", "")
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Support Ticket Router")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
init_db()


def staff(x_admin_key: str = Header("")):
    if ADMIN_KEY and not secrets.compare_digest(x_admin_key.encode(), ADMIN_KEY.encode()):
        raise HTTPException(401, "Enter the staff key to do this")


class Ticket(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class Decision(BaseModel):
    approved: bool


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/config")
def app_config():
    return {"needs_key": bool(ADMIN_KEY)}


@app.post("/tickets")
def create(ticket: Ticket):
    ticket_id = str(uuid.uuid4())
    add_ticket(ticket_id, ticket.text)
    start_ticket(ticket_id, ticket.text)
    return {"ticket_id": ticket_id}


@app.get("/tickets", dependencies=[Depends(staff)])
def recent():
    return list_tickets()


@app.get("/tickets/{ticket_id}")
def status(ticket_id: str):
    logs = get_logs(ticket_id)
    steps = [log["step"] for log in logs]
    tool = next((log["data"]["tool"] for log in reversed(logs) if log["step"] == "plan"), None)
    snapshot = get_graph().get_state(config(ticket_id))
    result = {"steps": steps, "tool": tool}
    if steps and steps[-1] == "error":
        return {**result, "status": "failed"}
    if not snapshot.values:
        return {**result, "status": "lost" if steps else "queued"}
    pending = [i.value for t in snapshot.tasks for i in t.interrupts]
    if pending and not is_decided(ticket_id):
        return {**result, "status": "waiting_for_approval", "action": pending[0]}
    if snapshot.next:
        return {**result, "status": "running"}
    return {**result, "status": "done", "reply": snapshot.values.get("reply")}


@app.post("/tickets/{ticket_id}/approve", dependencies=[Depends(staff)])
def approve(ticket_id: str, decision: Decision):
    snapshot = get_graph().get_state(config(ticket_id))
    if not any(t.interrupts for t in snapshot.tasks):
        raise HTTPException(409, "Nothing is waiting for approval")
    # Accept one decision only, so a double click cannot refund twice
    if not claim_decision(ticket_id):
        raise HTTPException(409, "Already decided")
    resume_ticket(ticket_id, decision.approved)
    return {"status": "resumed"}


@app.get("/tickets/{ticket_id}/logs", dependencies=[Depends(staff)])
def logs(ticket_id: str):
    return get_logs(ticket_id)
