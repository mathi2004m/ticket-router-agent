"""Steps 01, 04, 05: agent graph, Redis memory, human approval."""
import os
from functools import lru_cache
from typing import TypedDict

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.redis import RedisSaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from pydantic import BaseModel

from db import log_step
from tools import TOOLS, HIGH_RISK

load_dotenv()
REDIS_URL = os.getenv("REDIS_URL", "")


class State(TypedDict, total=False):
    ticket_id: str
    ticket: str
    tool: str
    args: dict
    result: str
    approved: bool
    feedback: str
    attempts: int
    reply: str
    done: bool


class Review(BaseModel):
    good: bool
    feedback: str
    reply: str


def llm():
    return ChatGroq(model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), temperature=0)


def plan(state: State):
    planner = llm().bind_tools(list(TOOLS.values()), tool_choice="required")
    message = planner.invoke(
        "You route support tickets. Pick exactly one tool.\n"
        f"Ticket: {state['ticket']}\n"
        f"Feedback on the last attempt: {state.get('feedback', 'none')}"
    )
    if message.tool_calls:
        name, args = message.tool_calls[0]["name"], message.tool_calls[0]["args"]
    else:
        name, args = "escalate_to_human", {"reason": "No tool was chosen"}
    log_step(state["ticket_id"], "plan", {"tool": name, "args": args})
    return {"tool": name, "args": args, "attempts": state.get("attempts", 0) + 1}


def approval(state: State):
    # Nothing with side effects goes above interrupt(): this node re-runs on resume
    approved = interrupt({"tool": state["tool"], "args": state["args"]})
    log_step(state["ticket_id"], "approval", {"approved": approved})
    return {"approved": approved}


def act(state: State):
    if state["tool"] in HIGH_RISK and not state.get("approved"):
        result = "A human rejected this action."
    else:
        try:
            result = TOOLS[state["tool"]].invoke(state["args"])
        except Exception as error:  # bad arguments, unknown tool, etc.
            result = f"Tool failed: {error}"
    log_step(state["ticket_id"], "act", {"result": result})
    return {"result": result}


def reflect(state: State):
    review = llm().with_structured_output(Review).invoke(
        "Check whether the result handles the ticket, then write a short reply "
        "to the customer. Never claim anything the result does not say.\n"
        f"Ticket: {state['ticket']}\nResult: {state['result']}"
    )
    # Retry only the read-only tool, so an action is never repeated
    retry = (not review.good and state["tool"] == "search_help_docs"
             and state["attempts"] < 2)
    log_step(state["ticket_id"], "reflect", review.model_dump())
    return {"reply": review.reply, "feedback": review.feedback, "done": not retry}


def after_plan(state: State):
    return "approval" if state["tool"] in HIGH_RISK else "act"


def after_reflect(state: State):
    return END if state["done"] else "plan"


def build_graph(checkpointer):
    builder = StateGraph(State)
    for node in (plan, approval, act, reflect):
        builder.add_node(node.__name__, node)
    builder.add_edge(START, "plan")
    builder.add_conditional_edges("plan", after_plan, ["approval", "act"])
    builder.add_edge("approval", "act")
    builder.add_edge("act", "reflect")
    builder.add_conditional_edges("reflect", after_reflect, ["plan", END])
    return builder.compile(checkpointer=checkpointer)


@lru_cache
def get_graph():
    if not REDIS_URL:
        return build_graph(InMemorySaver())
    saver = RedisSaver(redis_url=REDIS_URL)
    saver.setup()
    return build_graph(saver)
