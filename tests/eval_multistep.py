"""How many multi-step requests the agent finishes completely.

    python -m tests.eval_multistep          # rules only, no API keys
    python -m tests.eval_multistep --llm    # the real classifier and planner models
"""
import json
import logging
import sys
from pathlib import Path

from app.agents.graph import AgentGraph
from app.agents.nodes import planner_node
from app.agents.tools.account_tool import AccountTool
from app.agents.tools.card_tool import CardTool
from app.agents.tools.kyc_tool import KycTool
from app.agents.tools.ticket_tool import TicketTool
from app.agents.tools.transaction_tool import TransactionTool
from app.agents.tools.user_tool import UserTool

CASES = json.loads((Path(__file__).parent / "eval_multistep.json").read_text())


class BrokenLLM:
    """Every call fails, so classifier and planner use their rule paths."""

    def with_structured_output(self, *args, **kwargs):
        raise RuntimeError("no LLM in this run")


def run(llm=None, max_steps: int = planner_node.MAX_STEPS):
    """Returns [(case, tools that ran, passed)]."""
    before, planner_node.MAX_STEPS = planner_node.MAX_STEPS, max_steps
    try:
        tools = [AccountTool(), CardTool(), TransactionTool(), KycTool(), TicketTool(), UserTool()]
        graph = AgentGraph(None, None, llm or BrokenLLM(), None, *tools)
        rows = []
        for i, case in enumerate(CASES):
            _, state = graph.prepare(case["ask"], thread_id=f"eval-{max_steps}-{i}")
            ran = [s["tool"] for s in state.get("steps") or [] if s["ok"]]
            passed = set(ran) == set(case["tools"]) and case.get("has", "") in json.dumps(state["tool_result"], default=str)
            rows.append((case, ran, passed))
        return rows
    finally:
        planner_node.MAX_STEPS = before


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    llm = None
    if "--llm" in sys.argv:
        from app.api import fast_llm as llm
    rows = run(llm)
    print(f"{sum(p for *_, p in rows)}/{len(rows)} requests fully done")
    for case, ran, passed in rows:
        print(f"  {'ok  ' if passed else 'MISS'} {case['ask'][:62]:62} {' > '.join(ran)}")
