import re
from langgraph.graph import StateGraph, START, END
from app.agents.state import Agentstate
from app.agents.nodes.retriever_node import RetrieverNode
from app.agents.nodes.generater_node import Generatenode
from app.agents.nodes.unified_node import UnifiedClassifierNode
from app.agents.nodes.tool_node import ToolNode
from app.agents.nodes.guard_node import GuardNode
from app.agents.nodes.planner_node import PlannerNode, after_planner, after_tool
from app.agents.pii import mask_pii, safety_notice
from app.agents.id_normalizer import normalize_ids
from app.agents.fallback_answer import fallback_answer


from app.agents.router import router
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import AIMessage, HumanMessage
from app.common.logger import get_logger

logger = get_logger(__name__)


# If a reply starts like this, the model is "calling a tool" in text
# ("Action: call_tool", "Tool Request", ```json ...), not answering the customer.
LEAK = re.compile(r"^\s*(```|\{|\[|\**\s*(action|tool[ _]?(request|name|call)|route)\b\s*\**\s*:)", re.IGNORECASE)
LEAK_CHECK_CHARS = 40



class AgentGraph:

    def __init__(self, retriever, generator, classify, llm, account_tool, card_tool, transaction_tool, kyc_tool, ticket_tool, user_tool):

        self.generator = generator  # keep reference for direct streaming
        self.graph_builder = StateGraph(Agentstate)

        fast_llm = classify or llm
        self.graph_builder.add_node("guard", GuardNode().guard_node)
        self.graph_builder.add_node("unified_classifier", UnifiedClassifierNode(fast_llm).unified_node)
        self.graph_builder.add_node("retriever", RetrieverNode(retriever).retriever_node)
        self.graph_builder.add_node("generator", Generatenode(generator).generate_node)
        self.graph_builder.add_node("tool", ToolNode(account_tool, card_tool, transaction_tool, kyc_tool, ticket_tool, user_tool, retriever=retriever).tool_node)

        self.graph_builder.add_node("planner", PlannerNode(fast_llm).planner_node)

        self.graph_builder.add_edge(START, "guard")
        self.graph_builder.add_conditional_edges("guard", lambda state: state["action"], {"blocked": "generator", "": "unified_classifier"})
        self.graph_builder.add_conditional_edges("unified_classifier", router, {"retrieve": "retriever", "call_tool": "tool", "clarify": "generator", "escalate": "generator", "respond": "generator", "out_of_scope": "generator"})
        self.graph_builder.add_edge("retriever", "generator")
        # Agent loop: read the tool result, run another tool if the message needs it
        self.graph_builder.add_conditional_edges("tool", after_tool, {"planner": "planner", "generator": "generator"})
        self.graph_builder.add_conditional_edges("planner", after_planner, {"tool": "tool", "generator": "generator"})
        self.graph_builder.add_edge("generator", END)


        # In-process memory: works on any Redis provider (no FT.* required)
        # State persists for the lifetime of the server process per thread_id.
        memory = MemorySaver()
        self.graph = self.graph_builder.compile(checkpointer=memory)



    def _build_initial_state(self, ticket: str, config: dict) -> dict:
        """Build initial state carrying forward entity IDs from the checkpoint."""
        current_state = self.graph.get_state(config).values

        # Mask PII at the very start, so the real card number / OTP never reaches
        # memory, an LLM prompt, a log line or a Langfuse trace.
        ticket, pii_found = mask_pii(ticket)
        # "acc- 1012" / "account 1012" -> "ACC-1012", so every node sees one format
        ticket = normalize_ids(ticket)

        return {
            "ticket": ticket,
            "pii_masked": pii_found,
            "messages": [HumanMessage(content=ticket)],
            "category": "",
            "urgency": "",
            "sentiment": "",
            "action": "",
            "tool_name": "",
            "also_tool": "none",
            "multi_step": False,
            "steps": [],
            "next_node": "",
            "documents": [],
            "tool_result": {},
            "response": "",
            # Persist entity IDs across turns
            "account_id": current_state.get("account_id") if current_state else None,
            "case_id":    current_state.get("case_id")    if current_state else None,
            "user_id":    current_state.get("user_id")    if current_state else None,
            "card_last4": current_state.get("card_last4") if current_state else None,
            "txn_id":     current_state.get("txn_id")     if current_state else None,
        }

    def run(self, ticket: str, thread_id: str = "default", callbacks=None):
        config = {"configurable": {"thread_id": thread_id}}
        if callbacks:
            config["callbacks"] = callbacks
        initial_state = self._build_initial_state(ticket, config)
        result = self.graph.invoke(initial_state, config=config)
        return result

    def prepare(self, ticket: str, thread_id: str = "default", callbacks=None):
        """Run Guard → Classify → Tool/Retriever and stop right before the generator.
        Returns (config, partial_state). The API sends the agent's decision as
        X-Agent-* headers first, then streams the answer with stream_answer().
        """
        config = {"configurable": {"thread_id": thread_id}}
        if callbacks:
            config["callbacks"] = callbacks

        initial_state = self._build_initial_state(ticket, config)

        # interrupt_before must be passed to invoke(). Inside the config dict
        # LangGraph ignores it, and the generator ran twice (one extra LLM call).
        partial = self.graph.invoke(initial_state, config=config, interrupt_before=["generator"])
        return config, partial

    @staticmethod
    def trace(partial: dict) -> dict:
        """Short summary of what the agent decided (sent as response headers)."""
        sources = []
        for doc in partial.get("documents") or []:
            src = (doc.metadata or {}).get("source")
            if src and src not in sources:
                sources.append(src)

        tool_result = partial.get("tool_result") or {}
        action = partial.get("action", "") or ""
        steps = partial.get("steps") or []
        tool = " > ".join(s["tool"] for s in steps) or partial.get("tool_name") or ""
        tool_ok = all(s["ok"] for s in steps) if steps else bool(tool_result.get("success"))

        return {
            "guard": "blocked" if action == "blocked" else "pass",
            "action": action,
            "category": partial.get("category", "") or "",
            "tool": tool if action in ("call_tool", "clarify") else "",
            "tool_ok": "" if not tool_result else str(tool_ok).lower(),
            "pii": ",".join(partial.get("pii_masked") or []),
            "sources": sources,
        }

    def stream_answer(self, config: dict, partial: dict):
        """Stream the generator's tokens, then save the turn to memory."""
        action = partial.get("action", "")

        # ── Step 1: Blocked by guard — no LLM needed ─────────────────────────
        if action == "blocked":
            blocked_msg = partial.get("response") or "I'm unable to process that request."
            self.graph.update_state(
                config,
                {"response": blocked_msg, "messages": [AIMessage(content=blocked_msg)]},
                as_node="generator",
            )
            yield blocked_msg
            return

        # ── Step 2: Safety note if the customer typed PII ────────────────────
        # Card number, Aadhaar, PAN, OTP... were already masked. Warn the
        # customer first, from code, so the warning never depends on the LLM.
        notice = safety_notice(partial.get("pii_masked") or [])
        if notice:
            notice += "\n\n"
            yield notice

        # ── Step 3: Stream directly from Generator ───────────────────────────
        # The first 40 characters are held back and checked. If the model
        # starts writing a tool request / JSON, we drop it and answer from the
        # tool result instead. After the check, tokens stream straight through.
        full_response = ""
        held = ""
        checked = False
        try:
            for token in self.generator.stream_generate(
                ticket=partial["ticket"],
                action=action,
                documents=partial.get("documents", []),
                tool_result=partial.get("tool_result"),
                history=partial.get("messages", [])[-4:],
                account_id=partial.get("account_id"),
                case_id=partial.get("case_id"),
                card_last4=partial.get("card_last4"),
                txn_id=partial.get("txn_id"),
            ):
                if not isinstance(token, str):
                    continue

                if not checked:
                    held += token
                    if len(held.lstrip()) < LEAK_CHECK_CHARS:
                        continue
                    checked = True
                    if LEAK.match(held):
                        logger.warning(f"Generator wrote a tool request instead of a reply: {held[:60]!r}")
                        break
                    token = held
                    held = ""

                full_response += token
                yield token

            if held and not LEAK.match(held):
                # short reply, ended before 40 characters
                full_response += held
                yield held
            elif not full_response:
                full_response = fallback_answer(partial)
                yield full_response

        # ── Step 4: Generator LLM failed — answer from tool / document ───────
        except Exception as e:
            # Rate limit, timeout or bad output. Tool or retriever already ran,
            # so the customer gets that data instead of an error.
            logger.warning(f"Generator failed, answering from tool/doc result: {e}")
            fallback = fallback_answer(partial)
            if full_response:
                fallback = "\n\n" + fallback
            full_response += fallback
            yield fallback

        # ── Step 5: Save the reply to memory ─────────────────────────────────
        # as_node="generator" moves the thread past the interrupt to END
        full_response = notice + full_response
        self.graph.update_state(
            config,
            {"response": full_response, "messages": [AIMessage(content=full_response)]},
            as_node="generator",
        )

    def stream_run(self, ticket: str, thread_id: str = "default", callbacks=None):
        config, partial = self.prepare(ticket, thread_id, callbacks)
        yield from self.stream_answer(config, partial)
