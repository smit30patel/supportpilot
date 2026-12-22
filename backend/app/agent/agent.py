"""The agent: one customer message in, one reply out, with every step recorded.

    message -> scope check -> [ model -> tools (each behind its guardrails) ] x n -> reply check

The loop is written by hand, rather than with an SDK helper, because every tool call has to pass
through guardrails and into the trace, and because it has to work with more than one AI provider.
"""

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.acme.service import today_utc
from app.agent import guardrails, prompt
from app.agent.acme_client import AcmeClient, AcmeRefused, AcmeUnavailable
from app.agent.citations import check_citations
from app.agent.guardrails import Check
from app.agent.tools import (
    TOOL_SPECS,
    TOOLS,
    CreateReturn,
    EscalateToHuman,
    GetOrder,
    ListOrders,
    SearchHelpCenter,
)
from app.llm.base import ChatMessage, LLMClient, LLMRefusal, LLMResult, ToolCall, ToolResult
from app.llm.cost import log_call
from app.models import Conversation, Message, Ticket, Trace
from app.services.embeddings import Embedder
from app.services.retrieval import search

MEMORY_MESSAGES = 12


class ToolFailed(Exception):
    """The tool didn't do what was asked. The code and message go back to the model."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _is_tool(step: Trace) -> bool:
    return step.type in ("tool_call", "retrieval")


def _for_model(output: dict[str, Any]) -> dict[str, Any]:
    """Technical details of an outage are for the trace, not for the model."""
    return {k: v for k, v in output.items() if k != "detail"}


@dataclass
class TurnResult:
    conversation_id: str
    message_id: int
    reply: str
    citations: list[str]
    steps: list[Trace] = field(default_factory=list)

    @property
    def cost_usd(self) -> float:
        return sum(s.cost_usd for s in self.steps)

    @property
    def tools_called(self) -> list[str]:
        return [s.name for s in self.steps if _is_tool(s)]


class Agent:
    def __init__(
        self,
        db: Session,
        llm: LLMClient,
        acme: AcmeClient | None = None,
        embedder: Embedder | None = None,
        today: date | None = None,
    ):
        self.db = db
        self.llm = llm
        self.acme = acme or AcmeClient()
        self.embedder = embedder
        self.today = today or today_utc()

    def reply(self, message: str, conversation_id: str | None = None) -> TurnResult:
        """Handle one customer message. Raises LLMError if the AI provider fails; whatever was
        done and spent up to that point is still saved."""
        conversation = self._conversation(conversation_id)
        turn = _Turn(self, conversation, message)
        try:
            return turn.run()
        finally:
            self.db.commit()

    def _conversation(self, conversation_id: str | None) -> Conversation:
        found = self.db.get(Conversation, conversation_id) if conversation_id else None
        if found is None:
            found = Conversation(id=conversation_id or str(uuid.uuid4()))
            self.db.add(found)
            self.db.flush()
        return found


class _Turn:
    """Everything that belongs to handling one message."""

    def __init__(self, agent: Agent, conversation: Conversation, text: str):
        self.db, self.llm, self.acme = agent.db, agent.llm, agent.acme
        self.embedder, self.today = agent.embedder, agent.today
        self.conversation = conversation
        self.text = text.strip()

        earlier = self.db.scalars(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)
        ).all()
        self.history = [
            ChatMessage("user" if m.role == "user" else "assistant", m.content) for m in earlier
        ]
        self.earlier_steps = self.db.scalars(
            select(Trace).where(Trace.conversation_id == conversation.id).order_by(Trace.step_index)
        ).all()
        self.customer_text = "\n".join(
            [m.content for m in self.history if m.role == "user"] + [self.text]
        )
        self.turn_number = sum(m.role == "user" for m in self.history) + 1
        self.steps: list[Trace] = []
        self.db.add(Message(conversation_id=conversation.id, role="user", content=self.text))

    # ---- The turn

    def run(self) -> TurnResult:
        refusal = self._scope_refusal()
        if refusal:
            return self._finish(refusal, [])
        try:
            draft = self._loop()
        except LLMRefusal:
            self._record_check(Check("model_refusal", False, "refused", "The model declined."))
            return self._finish(prompt.BLOCKED_REPLY, [])

        text, cited, rejected = check_citations(draft, self._titles_shown())
        if rejected:
            message = f"Removed: {', '.join(rejected)}"
            self._record_check(Check("citations", False, "article_not_shown", message))
        elif cited:
            self._record_check(Check("citations", True), {"cited": cited})

        check = guardrails.check_reply(text, self._known_text())
        self._record_check(check, None if check.passed else {"held_back": text})
        if not check.passed or not text:
            return self._finish(prompt.BLOCKED_REPLY, [])
        return self._finish(text, cited)

    def _scope_refusal(self) -> str | None:
        """A separate, tiny AI call sorts the message first. Off-topic messages and attempts to
        change the rules get a fixed reply and never reach the agent or its tools."""
        recent = "\n".join(f"{m.role}: {m.content[:500]}" for m in self.history[-4:])
        question = (
            f"<earlier>\n{recent}\n</earlier>\n\n<newest_message>\n{self.text}\n</newest_message>"
        )
        try:
            result = self.llm.structured(
                prompt.SCOPE_PROMPT, question, prompt.SCOPE_SCHEMA, "scope", max_tokens=1024
            )
        except LLMRefusal:
            self._record_check(Check("scope", False, "refused", "The model declined."))
            return prompt.BLOCKED_REPLY
        log_call(self.db, result, self.conversation.id)
        category = (result.parsed or {}).get("category", "")
        blocked = category in ("off_topic", "manipulation")
        self._record_check(
            Check("scope", not blocked, category or "ok"), {"message": self.text}, llm=result
        )
        if category == "off_topic":
            return prompt.OFF_TOPIC_REPLY
        return prompt.MANIPULATION_REPLY if category == "manipulation" else None

    def _loop(self) -> str:
        messages = [*self._memory(), ChatMessage("user", self.text)]
        system = prompt.system_prompt(self.today)
        calls = 0
        while True:
            # Out of tool calls: the model has to answer with what it has, so the loop always ends.
            result = self.llm.chat(
                system,
                messages,
                tools=TOOL_SPECS,
                allow_tools=calls < guardrails.MAX_TOOL_CALLS,
            )
            log_call(self.db, result, self.conversation.id)
            wanted = [{"tool": c.name, "arguments": c.arguments} for c in result.tool_calls]
            self._record(
                "llm",
                result.model,
                {"messages": len(messages)},
                {"tool_calls": wanted} if wanted else {"text": result.text},
                llm=result,
            )
            if not result.tool_calls:
                return result.text
            results = []
            for call in result.tool_calls:
                results.append(self._use_tool(call, calls))
                calls += 1
            messages += [
                ChatMessage(
                    "assistant", result.text, tool_calls=tuple(result.tool_calls), raw=result.raw
                ),
                ChatMessage("user", tool_results=tuple(results)),
            ]

    def _memory(self) -> list[ChatMessage]:
        """The last 12 messages, plus what the tools returned in those turns. Without the tool
        results, the model starts to doubt facts it looked up a moment ago."""
        memory: list[ChatMessage] = []
        turn = 0
        for n, message in enumerate(self.history):
            turn += message.role == "user"
            if n < len(self.history) - MEMORY_MESSAGES or (not memory and message.role != "user"):
                continue
            memory.append(message)
            if message.role == "user":
                for step in self.earlier_steps:
                    if step.turn == turn and _is_tool(step) and step.name in TOOLS:
                        call = ToolCall(f"step_{step.step_index}", step.name, step.input_json)
                        output = json.dumps(_for_model(step.output_json), ensure_ascii=False)
                        result = ToolResult(call.id, output, "error" in step.output_json)
                        memory += [
                            ChatMessage("assistant", tool_calls=(call,)),
                            ChatMessage("user", tool_results=(result,)),
                        ]
        return memory

    def _finish(self, reply: str, citations: list[str]) -> TurnResult:
        row = Message(
            conversation_id=self.conversation.id,
            role="assistant",
            content=reply,
            citations_json=citations,
        )
        self.db.add(row)
        self.db.flush()
        return TurnResult(self.conversation.id, row.id, reply, citations, self.steps)

    # ---- Tools

    def _use_tool(self, call: ToolCall, calls_so_far: int) -> ToolResult:
        started = time.perf_counter()
        output: dict[str, Any]
        failed = True
        try:
            self._require(guardrails.check_tool_limit(calls_so_far), only_failures=True)
            model = TOOLS.get(call.name)
            if model is None:
                raise ToolFailed("unknown_tool", f"There is no tool called {call.name}.")
            output = self._run_tool(model.model_validate(call.arguments))
            failed = False
        except ValidationError as exc:
            problems = "; ".join(f"{e['loc']}: {e['msg']}" for e in exc.errors())
            output = {"error": "invalid_arguments", "message": problems}
        except (ToolFailed, AcmeRefused) as exc:
            output = {"error": exc.code, "message": exc.message}
        except AcmeUnavailable as exc:
            output = {
                "error": "system_unavailable",
                "message": "The order system isn't responding. Apologize and offer to pass this to "
                "the team.",
                "detail": str(exc),
            }
        kind = "retrieval" if call.name == "search_help_center" else "tool_call"
        ms = int((time.perf_counter() - started) * 1000)
        self._record(kind, call.name, call.arguments, output, latency_ms=ms)
        shown = json.dumps(_for_model(output), ensure_ascii=False)
        return ToolResult(call.id, shown, is_error=failed)

    def _run_tool(self, args: Any) -> dict[str, Any]:
        match args:
            case SearchHelpCenter():
                hits = search(self.db, args.query, embedder=self.embedder)
                return {
                    "articles": [
                        {"title": h.article_title, "text": h.text, "score": h.score} for h in hits
                    ]
                }
            case GetOrder():
                email = self._require_identity(args.email)
                order = self._fetch_order(args.order_id, email)
                for item in order["items"]:
                    decision = guardrails.return_decision(order, item, self.today)
                    item["can_be_returned"] = decision.passed
                    item["return_note"] = decision.message
                return order
            case ListOrders():
                email = self._require_identity(args.email)
                orders = self.acme.list_orders(email)
                if not orders:
                    raise ToolFailed("no_orders", "There are no orders under this email address.")
                self.conversation.customer_email = email
                return {"orders": orders}
            case CreateReturn():
                email = self._require_identity(args.email)
                order = self._fetch_order(args.order_id, email)
                self._require(guardrails.check_return_request(order, args.item_id, self.today))
                return self.acme.create_return(order["order_id"], args.item_id, args.reason, email)
            case EscalateToHuman():
                return self._escalate(args)
        raise ToolFailed("unknown_tool", "This tool isn't available.")

    def _fetch_order(self, order_id: str, email: str) -> dict[str, Any]:
        order = self.acme.get_order(order_id, email)
        self.conversation.customer_email = email  # it matched a real order: this is our customer
        return order

    def _escalate(self, args: EscalateToHuman) -> dict[str, Any]:
        given = sorted(guardrails.emails_in(self.customer_text))
        email = self.conversation.customer_email or (given[-1] if given else None)
        ticket = self.db.scalar(
            select(Ticket).where(
                Ticket.conversation_id == self.conversation.id, Ticket.reason == args.reason
            )
        )
        if ticket is None:
            ticket = Ticket(
                conversation_id=self.conversation.id,
                customer_email=email,
                reason=args.reason,
                summary=args.summary,
            )
            self.db.add(ticket)
            self.db.flush()
            done = "Ticket opened."
        else:  # same topic, so the team gets one ticket with everything in it
            if args.summary not in ticket.summary:
                ticket.summary += f"\n\nUpdate: {args.summary}"
            ticket.customer_email = ticket.customer_email or email
            done = "Added to the ticket that is already open."
        return {
            "ticket_id": f"TKT-{ticket.id:04d}",
            "reply_to": email,
            "message": f"{done} The team replies by email within 1 business day."
            if email
            else f"{done} There is no email address to reply to. Ask for one.",
        }

    # ---- Guardrails

    def _require(self, check: Check, only_failures: bool = False) -> None:
        if not check.passed or not only_failures:
            self._record_check(check)
        if not check.passed:
            raise ToolFailed(check.code, check.message)

    def _require_identity(self, email: str) -> str:
        self._require(
            guardrails.check_identity(
                email,
                guardrails.emails_in(self.customer_text),
                self.conversation.customer_email,
            )
        )
        return email.strip().lower()

    def _titles_shown(self) -> list[str]:
        return [
            article["title"]
            for step in [*self.earlier_steps, *self.steps]
            if step.type == "retrieval"
            for article in (step.output_json or {}).get("articles", [])
        ]

    def _known_text(self) -> str:
        results = [
            json.dumps(s.output_json, ensure_ascii=False)
            for s in [*self.earlier_steps, *self.steps]
            if _is_tool(s)
        ]
        return "\n".join([self.customer_text, *results])

    # ---- Trace

    def _record_check(
        self, check: Check, details: dict[str, Any] | None = None, llm: LLMResult | None = None
    ) -> None:
        output = {"passed": check.passed, "code": check.code, "message": check.message}
        self._record("guardrail", check.name, details or {}, output, llm=llm)

    def _record(
        self,
        kind: str,
        name: str,
        input_json: dict[str, Any],
        output_json: dict[str, Any],
        latency_ms: int = 0,
        llm: LLMResult | None = None,
    ) -> None:
        step = Trace(
            conversation_id=self.conversation.id,
            turn=self.turn_number,
            step_index=len(self.earlier_steps) + len(self.steps) + 1,
            type=kind,
            name=name,
            input_json=input_json,
            output_json=output_json,
            latency_ms=llm.latency_ms if llm else latency_ms,
            tokens=llm.input_tokens + llm.output_tokens if llm else 0,
            cost_usd=llm.cost_usd if llm else 0.0,
        )
        self.db.add(step)
        self.steps.append(step)
