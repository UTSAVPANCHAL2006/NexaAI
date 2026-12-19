"""Regex PII masking: runs before any LLM call, log, trace or memory write."""

from app.agents.nodes.guard_node import GuardNode
from app.agents.pii import mask_pii


def test_masks_each_kind_of_pii():
    cases = {
        "my card 4111 1111 1111 1234 is blocked": ("XXXX-XXXX-XXXX-1234", "card"),
        "aadhaar 1234 5678 9012": ("XXXX-XXXX-9012", "aadhaar"),
        "call me on +91 98765 43210": ("XXXXXX3210", "phone"),
        "account number 123456789012345": ("XXXXXX2345", "account_number"),
        "my PAN is ABCDE1234F": ("[PAN]", "pan"),
        "mail rahul.s@gmail.com": ("r***@gmail.com", "email"),
        "my otp is 482913": ("otp [REDACTED]", "otp"),
        "cvv: 123": ("cvv [REDACTED]", "cvv"),
    }
    for text, (expected, kind) in cases.items():
        masked, found = mask_pii(text)
        assert expected in masked, (text, masked)
        assert kind in found, (text, found)


def test_raw_values_never_survive():
    masked, _ = mask_pii("card 4111111111111234 otp 482913 pin 4321 aadhaar 123456789012")
    for raw in ("4111111111111234", "482913", "4321", "123456789012"):
        assert raw not in masked


def test_demo_ids_and_card_endings_are_left_alone():
    for text in ("balance of ACC-1001", "block card ending 4521", "TXN-5001 failed",
                 "status of UTR 123456789012", "CASE-2024-001 status", "reset my pin please"):
        assert mask_pii(text) == (text, [])


def test_guard_masks_before_classifier_and_accepts_bare_card_number():
    out = GuardNode().guard_node({"ticket": "4111 1111 1111 1234"})
    assert out["ticket"] == "XXXX-XXXX-XXXX-1234"
    assert out["pii_masked"] == ["card"]
    assert out.get("action") != "blocked"


def test_graph_entry_masks_before_memory():
    from types import SimpleNamespace
    from app.agents.graph import AgentGraph

    g = AgentGraph.__new__(AgentGraph)
    g.graph = SimpleNamespace(get_state=lambda config: SimpleNamespace(values={}))
    state = g._build_initial_state("my otp is 482913", {"configurable": {"thread_id": "t"}})
    assert "482913" not in state["ticket"]
    assert "482913" not in state["messages"][0].content
    assert state["pii_masked"] == ["otp"]



def test_last4_is_taken_from_a_masked_card_number():
    from tests.test_llm_fallback import classify
    masked, _ = mask_pii("My card 4111 1111 1111 1234 is lost")
    assert classify(masked)["card_last4"] == "1234"


def test_safety_notice_for_otp_and_ids():
    from app.agents.pii import safety_notice

    assert safety_notice([]) == ""
    otp = safety_notice(["otp", "card"])
    assert "never ask for your OTP" in otp and "card number" in otp
    ids = safety_notice(["aadhaar", "pan"])
    assert "Aadhaar number and PAN" in ids and "OTP" not in ids
