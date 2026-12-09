from langgraph.graph import StateGraph, START, END
from app.agents.state import Agentstate
from app.agents.nodes.retriever_node import RetrieverNode
from app.agents.nodes.generater_node import Generatenode
from app.agents.nodes.unified_node import UnifiedClassifierNode
from app.agents.nodes.tool_node import ToolNode
from app.agents.nodes.guard_node import GuardNode


from app.agents.router import router
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import AIMessage, HumanMessage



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

        self.graph_builder.add_edge(START, "guard")
        self.graph_builder.add_conditional_edges("guard", lambda state: state["action"], {"blocked": "generator", "": "unified_classifier"})
        self.graph_builder.add_conditional_edges("unified_classifier", router, {"retrieve": "retriever", "call_tool": "tool", "clarify": "generator", "escalate": "generator", "respond": "generator"})
        self.graph_builder.add_edge("retriever", "generator")
        self.graph_builder.add_edge("tool", "generator")
        self.graph_builder.add_edge("generator", END)

        
        # In-process memory: works on any Redis provider (no FT.* required)
        # State persists for the lifetime of the server process per thread_id.
        memory = MemorySaver()
        self.graph = self.graph_builder.compile(checkpointer=memory)
        
        
      
    def _build_initial_state(self, ticket: str, config: dict) -> dict:
        """Build initial state carrying forward entity IDs from Redis checkpoint."""
        current_state = self.graph.get_state(config).values
        return {
            "ticket": ticket,
            "messages": [HumanMessage(content=ticket)],
            "category": "",
            "urgency": "",
            "sentiment": "",
            "action": "",
            "tool_name": "",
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

        Returns (config, partial_state). Splitting this from streaming lets the API
        send the agent's real routing decision as response headers before the
        first token.
        """
        config = {"configurable": {"thread_id": thread_id}}
        if callbacks:
            config["callbacks"] = callbacks
        initial_state = self._build_initial_state(ticket, config)
        # interrupt_before must be an invoke() argument; inside the config dict
        # LangGraph ignores it (that used to cost a second, non-streamed LLM call).
        partial = self.graph.invoke(initial_state, config=config, interrupt_before=["generator"])
        return config, partial

    @staticmethod
    def trace(partial: dict) -> dict:
        """Small, header-safe summary of what the agent decided."""
        sources = []
        for doc in partial.get("documents") or []:
            src = (doc.metadata or {}).get("source")
            if src and src not in sources:
                sources.append(src)
        tool_result = partial.get("tool_result") or {}
        action = partial.get("action", "") or ""
        return {
            "guard": "blocked" if action == "blocked" else "pass",
            "action": action,
            "category": partial.get("category", "") or "",
            "tool": (partial.get("tool_name") or "") if action in ("call_tool", "clarify") else "",
            "tool_ok": "" if not tool_result else str(bool(tool_result.get("success"))).lower(),
            "sources": sources,
        }

    def stream_answer(self, config: dict, partial: dict):
        """Stream the generator's tokens, then save the turn to memory."""
        action = partial.get("action", "")

        if action == "blocked":
            blocked_msg = partial.get("response") or "I'm unable to process that request."
            self.graph.update_state(
                config,
                {"response": blocked_msg, "messages": [AIMessage(content=blocked_msg)]},
                as_node="generator",
            )
            yield blocked_msg
            return

        full_response = ""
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
            full_response += token
            yield token

        # as_node="generator" moves the thread past the interrupt to END
        self.graph.update_state(
            config,
            {"response": full_response, "messages": [AIMessage(content=full_response)]},
            as_node="generator",
        )

    def stream_run(self, ticket: str, thread_id: str = "default", callbacks=None):
        config, partial = self.prepare(ticket, thread_id, callbacks)
        yield from self.stream_answer(config, partial)
