"""One visitor's write actions must not change another visitor's demo data."""

from app.agents.tools.card_tool import CardTool
from app.agents.tools.persist import demo_session
from app.agents.tools.ticket_tool import TicketTool


def _some_active_card(tool):
    for cid, card in tool.cards.items():
        if card.get("status") != "blocked":
            return cid
    raise AssertionError("no active card in mock data")


def test_blocking_a_card_only_affects_that_conversation():
    tool = CardTool()
    cid = _some_active_card(tool)

    with demo_session("visitor-a"):
        assert tool.block_card(card_id=cid)["success"]
        assert tool.cards[cid]["status"] == "blocked"

    with demo_session("visitor-b"):
        assert tool.cards[cid]["status"] != "blocked"

    with demo_session("visitor-a"):
        assert tool.cards[cid]["status"] == "blocked"  # remembered for A

    assert tool.cards[cid]["status"] != "blocked"  # shared base untouched


def test_new_cases_stay_in_their_conversation():
    tool = TicketTool()
    before = len(tool.tickets)
    with demo_session("visitor-a"):
        tool.tickets["CASE-TEST-1"] = {"status": "open"}
        assert "CASE-TEST-1" in tool.tickets
    with demo_session("visitor-b"):
        assert "CASE-TEST-1" not in tool.tickets
    assert len(tool.tickets) == before
