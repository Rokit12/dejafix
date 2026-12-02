import pytest

from mekokit import Settings

from .app import build
from .data import tickets


def local(tmp, **kw) -> Settings:
    s = Settings()
    s.meko_mode, s.meko_api_key, s.anthropic_api_key, s.data_dir = "local", "", "", str(tmp)
    return s


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    def go(mem: bool):
        a = build(local(tmp_path_factory.mktemp("m" if mem else "b")), use_memory=mem)
        for step in ("load_docs", "first_half", "review", "second_half"):
            a.run(step)
        return a
    return go(True), go(False)


def vals(app, label):
    return next(m["values"] for m in app.metrics() if m.get("label") == label)


def test_ticket_set_matches_brief():
    ts = tickets()
    assert len(ts) >= 30 and sum(t["occurrence"] > 1 for t in ts) >= 20
    firsts = {}
    for t in ts:  # a repeat never arrives before its first report
        firsts.setdefault(t["truth"], t["occurrence"])
        assert firsts[t["truth"]] == 1


def test_repeats_cheaper_than_first_time_and_than_baseline(runs):
    mem, base = runs
    h = "Handle time (s, measured)"
    assert vals(mem, h)["Repeat"] < vals(base, h)["Repeat"]
    assert vals(mem, "Effort model (agent-min)")["Repeat"] < vals(mem, "Effort model (agent-min)")["First-time"] / 2
    assert vals(mem, "Tokens / ticket")["Repeat"] < vals(base, "Tokens / ticket")["Repeat"]
    assert vals(mem, "Solved by reuse")["Repeat"] >= 0.6
    assert vals(mem, "Correct fix")["Repeat"] == 1.0
    assert vals(mem, "Human escalations")["Repeat"] < vals(base, "Human escalations")["Repeat"]


def test_cross_agent_reuse_and_trace(runs):
    mem, _ = runs
    reused = [i for i in mem.items() if i["badge"] == "reused fix"]
    d = mem.item(reused[-1]["id"])
    learned_by = d["sections"][1]["data"]["learned by"]
    assert learned_by in ("dejafix:specialist", "dejafix:lead")
    r = mem.replay(reused[-1]["id"])
    assert r["source"] == "meko" and r["reproduced"]


def test_only_approved_fixes_are_saved(runs):
    mem, _ = runs
    panels = mem.memory_panels()
    assert panels[0]["cards"] and all(("approved by human" in c["text"] or "approved by qa:" in c["text"])
                                      for c in panels[0]["cards"])


def test_qa_reviewer_never_uses_answer_key(runs):
    import inspect
    from . import agents, app
    assert "CHECK" not in inspect.getsource(agents.Agents.qa_review)
    assert "CHECK" not in inspect.getsource(app.DejaFix.do_review)
    mem, _ = runs
    note = next(m["note"] for m in mem.metrics() if "note" in m)
    assert "QA agent approved" in note and "(0 later scored wrong)" in note


def test_qa_sends_ungrounded_fix_to_human(runs):
    mem, _ = runs
    t = next(x for x in tickets() if x["truth"] == "webhook_410")
    from .agents import intake
    case = mem.tracer.case("qa-unit", "qa unit")
    bad = mem.agents.qa_review(t, intake(t), "Clear the browser cache and log in again.", case)
    assert bad["verdict"] == "human" and not bad["grounded"]


def test_language_detected_from_text_not_label():
    from .agents import detect_language, intake
    if detect_language("hello") is None:
        pytest.skip("lingua not installed")
    ts = tickets()
    assert all(detect_language(f"{t['subject']} {t['body']}") == t["lang"] for t in ts)
    t = dict(next(x for x in ts if x["lang"] == "es"), lang="en")  # a wrong label doesn't fool intake
    assert intake(t)["lang"] == "es" and intake(t)["lang_detected_by"] == "lingua"
