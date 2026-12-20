"""Local logic tests with a stubbed GenLayer SDK and fake evidence/LLM.

Run: python3 tests/test_contract.py
"""
import importlib.util
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mock_genlayer

mock_genlayer.install()
gl = mock_genlayer.gl

CONTRACT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "contracts", "deliverable_acceptance_escrow.py",
)
spec = importlib.util.spec_from_file_location("escrow", CONTRACT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

CLIENT = mock_genlayer.Address("0xCLIENT")
BUILDER = mock_genlayer.Address("0xBUILDER")
RUBRIC = [
    "Landing page has a headline naming the product",
    "Page contains a working signup call-to-action",
    "Page shows pricing",
]
EVIDENCE_URL = "https://example.com/deliverable"


def fresh_contract():
    c = mod.DeliverableAcceptanceEscrow()
    c.jobs = mock_genlayer.TreeMap()
    gl.message.sender_address = CLIENT
    job_id = c.create_job(
        BUILDER,
        "Build a landing page for Acme Notes",
        RUBRIC,
        "Public URL of the deployed page",
        mock_genlayer.u64(0),
    )
    return c, job_id


def submit(c, job_id):
    gl.message.sender_address = BUILDER
    c.submit_deliverable(job_id, EVIDENCE_URL, "deployed, see URL")


def llm_returning(passes):
    def handler(prompt):
        assert "RUBRIC CRITERIA" in prompt
        return {"criteria": [{"pass": p, "reason": "seen in evidence"} for p in passes]}
    return handler


def test_all_criteria_pass_accepts():
    c, job_id = fresh_contract()
    mock_genlayer._Web.pages = {EVIDENCE_URL: "Acme Notes headline. Sign up free. Pricing: $9/mo. " * 3}
    gl.nondet.prompt_handler = llm_returning([True, True, True])
    submit(c, job_id)
    verdict = json.loads(c.evaluate(job_id))
    assert verdict["verdict"] == "ACCEPT", verdict
    assert verdict["score"] == 3 and verdict["total"] == 3
    assert c.get_job(job_id)["status"] == "ACCEPTED"
    print("PASS 1: all criteria met -> ACCEPT, status ACCEPTED")


def test_partial_revise_then_resubmit():
    c, job_id = fresh_contract()
    mock_genlayer._Web.pages = {EVIDENCE_URL: "Acme Notes headline. Sign up free. " * 3}
    gl.nondet.prompt_handler = llm_returning([True, True, False])
    submit(c, job_id)
    verdict = json.loads(c.evaluate(job_id))
    assert verdict["verdict"] == "REVISE", verdict
    assert verdict["criteria"][2]["pass"] is False
    assert c.get_job(job_id)["status"] == "REVISE"
    # one revision round: resubmit, now everything passes
    mock_genlayer._Web.pages = {EVIDENCE_URL: "Acme Notes. Sign up. Pricing $9. " * 3}
    gl.nondet.prompt_handler = llm_returning([True, True, True])
    submit(c, job_id)
    verdict = json.loads(c.evaluate(job_id))
    assert verdict["verdict"] == "ACCEPT", verdict
    print("PASS 2: partial -> REVISE with per-criterion results; resubmit -> ACCEPT")


def test_unreachable_evidence_never_accepts():
    c, job_id = fresh_contract()
    mock_genlayer._Web.pages = {EVIDENCE_URL: ConnectionError("dns failed")}
    # LLM must not even be consulted when evidence is unavailable
    gl.nondet.prompt_handler = lambda prompt: (_ for _ in ()).throw(
        AssertionError("LLM called despite unavailable evidence"))
    submit(c, job_id)
    verdict = json.loads(c.evaluate(job_id))
    assert verdict["verdict"] == "REVISE", verdict
    assert all(c_["reason"] == "evidence_unavailable" for c_ in verdict["criteria"])
    assert c.get_job(job_id)["status"] == "REVISE"
    print("PASS 3: unreachable evidence -> REVISE/evidence_unavailable, never ACCEPT")


def test_none_pass_rejects_and_appeal_is_final():
    c, job_id = fresh_contract()
    mock_genlayer._Web.pages = {EVIDENCE_URL: "Totally unrelated page content here. " * 3}
    gl.nondet.prompt_handler = llm_returning([False, False, False])
    submit(c, job_id)
    verdict = json.loads(c.evaluate(job_id))
    assert verdict["verdict"] == "REJECT", verdict
    # builder appeals with extra evidence; appeal verdict is final
    gl.message.sender_address = BUILDER
    mock_genlayer._Web.pages["https://example.com/extra"] = "Acme Notes. Sign up. Pricing. " * 3
    gl.nondet.prompt_handler = llm_returning([True, True, True])
    verdict = json.loads(c.appeal(job_id, "pricing was on a subpage",
                                  "https://example.com/extra"))
    assert verdict["verdict"] == "ACCEPT", verdict
    assert c.get_job(job_id)["status"] == "FINAL"
    try:
        c.appeal(job_id, "again", "")
        raise AssertionError("second appeal should be refused")
    except Exception as e:
        assert "already used" in str(e)
    print("PASS 4: none pass -> REJECT; one builder appeal -> FINAL; second appeal refused")


def test_access_control():
    c, job_id = fresh_contract()
    gl.message.sender_address = CLIENT  # client cannot submit as builder
    try:
        c.submit_deliverable(job_id, EVIDENCE_URL, "")
        raise AssertionError("client submission should be refused")
    except Exception as e:
        assert "only the builder" in str(e)
    print("PASS 5: only the builder can submit a deliverable")


def test_revise_after_deadline_can_be_appealed():
    """Steward scenario: timely first submission, REVISE lands after the
    deadline, resubmission is barred, revision unused. The builder must
    still be able to appeal instead of the job being stuck in REVISE."""
    import time
    c = mod.DeliverableAcceptanceEscrow()
    c.jobs = mock_genlayer.TreeMap()
    gl.message.sender_address = CLIENT
    job_id = c.create_job(
        BUILDER,
        "Build a landing page for Acme Notes",
        RUBRIC,
        "Public URL of the deployed page",
        mock_genlayer.u64(int(time.time()) + 3600),
    )
    mock_genlayer._Web.pages = {EVIDENCE_URL: "Acme Notes headline. Sign up free. " * 3}
    gl.nondet.prompt_handler = llm_returning([True, True, False])
    submit(c, job_id)  # timely: before the deadline
    # evaluation happens after the deadline has passed
    job = c.jobs[job_id]
    job.deadline = mock_genlayer.u64(int(time.time()) - 60)
    c.jobs[job_id] = job
    verdict = json.loads(c.evaluate(job_id))
    assert verdict["verdict"] == "REVISE", verdict
    assert c.get_job(job_id)["revisions_used"] == 0
    # resubmission is barred by the deadline
    gl.message.sender_address = BUILDER
    try:
        c.submit_deliverable(job_id, EVIDENCE_URL, "revised")
        raise AssertionError("resubmission after deadline should be refused")
    except Exception as e:
        assert "deadline" in str(e)
    # but the appeal must go through, and its verdict is final
    mock_genlayer._Web.pages["https://example.com/extra"] = "Pricing was here. " * 3
    gl.nondet.prompt_handler = llm_returning([True, True, True])
    verdict = json.loads(c.appeal(job_id, "pricing section existed at submission",
                                  "https://example.com/extra"))
    assert verdict["verdict"] == "ACCEPT", verdict
    assert c.get_job(job_id)["status"] == "FINAL"
    print("PASS 6: REVISE after deadline, revision unused -> appeal allowed, FINAL")


def test_revise_before_deadline_must_revise_first():
    """Before the deadline with the revision round still available, REVISE
    is not appealable yet: the builder revises first, as before."""
    c, job_id = fresh_contract()  # deadline 0 = no deadline
    mock_genlayer._Web.pages = {EVIDENCE_URL: "Acme Notes headline. Sign up free. " * 3}
    gl.nondet.prompt_handler = llm_returning([True, True, False])
    submit(c, job_id)
    verdict = json.loads(c.evaluate(job_id))
    assert verdict["verdict"] == "REVISE", verdict
    gl.message.sender_address = BUILDER
    try:
        c.appeal(job_id, "skip the revision", "")
        raise AssertionError("appeal before revision should be refused")
    except Exception as e:
        assert "not in an appealable state" in str(e)
    print("PASS 7: REVISE with revision available -> appeal refused, revise first")


if __name__ == "__main__":
    test_all_criteria_pass_accepts()
    test_partial_revise_then_resubmit()
    test_unreachable_evidence_never_accepts()
    test_none_pass_rejects_and_appeal_is_final()
    test_access_control()
    test_revise_after_deadline_can_be_appealed()
    test_revise_before_deadline_must_revise_first()
    print("\nAll 7 local tests passed.")
