"""Runs the graph in the background.

With REDIS_URL set, a Celery worker does the work. Without it (free hosting),
a thread inside the web app does the work.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import redis
from celery import Celery
from langgraph.types import Command

from db import log_step
from graph import REDIS_URL, get_graph

celery_app = Celery("tickets", broker=REDIS_URL or "memory://")
store = redis.from_url(REDIS_URL) if REDIS_URL else None
pool = ThreadPoolExecutor(max_workers=4)
decided: set[str] = set()
lock = Lock()


def config(ticket_id: str):
    return {"configurable": {"thread_id": ticket_id}}


def is_decided(ticket_id: str) -> bool:
    return bool(store.exists(f"decided:{ticket_id}")) if store else ticket_id in decided


def claim_decision(ticket_id: str) -> bool:
    if store:
        return bool(store.set(f"decided:{ticket_id}", 1, nx=True))
    with lock:
        if ticket_id in decided:
            return False
        decided.add(ticket_id)
        return True


def run(ticket_id: str, value):
    try:
        get_graph().invoke(value, config(ticket_id))
    except Exception as error:
        log_step(ticket_id, "error", {"message": str(error)[:300]})
        raise


@celery_app.task(name="start")
def start_job(ticket_id: str, ticket: str):
    run(ticket_id, {"ticket_id": ticket_id, "ticket": ticket})


@celery_app.task(name="resume")
def resume_job(ticket_id: str, approved: bool):
    run(ticket_id, Command(resume=approved))


def dispatch(job, *args):
    if REDIS_URL:
        job.delay(*args)
    else:
        pool.submit(job.run, *args)


def start_ticket(ticket_id: str, ticket: str):
    dispatch(start_job, ticket_id, ticket)


def resume_ticket(ticket_id: str, approved: bool):
    dispatch(resume_job, ticket_id, approved)
