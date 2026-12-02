"""Déjà Fix — Theme 2, "Never Solve It Twice"."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from mekokit import MekoError, App, Ctx, kb, trusted

from .agents import COST, FIX_AUTHORS, FIX_HEADER, KNOW, TICKETS, Agents, intake
from .data import ISSUES, tickets

HERE = Path(__file__).parent
# Answer key: used ONLY to score correctness in metrics. No agent and no reviewer reads it.
CHECK = {"sso_loop": "clock skew", "totp_rejected": "time correction", "webhook_410": "signing secret",
         "sf_sync_409": "last writer wins", "api_429": "bulk", "slack_channel": "/invite", "csv_99": "utf-8",
         "dst_late": "iana", "email_spam": "dkim", "vat_missing": "regenerate", "safari_blank": "first-party",
         "seat_limit": "deactivated"}


class DejaFix(App):
    slug = "dejafix"
    name = "Déjà Fix"
    theme = "Theme 2 · Agentic support"
    tagline = "if one agent fixed it yesterday, every agent knows it today"
    feed_title = "Tickets"
    steps = [
        {"id": "load_docs", "label": "Load product docs", "sub": "knowledge base"},
        {"id": "first_half", "label": "Work tickets 1–20", "sub": "mostly first reports"},
        {"id": "review", "label": "QA agent reviews fixes", "sub": "grounded fixes saved; the rest wait for a human"},
        {"id": "second_half", "label": "Work tickets 21–40", "sub": "mostly repeats, some ES/FR"},
    ]
    metric_columns = ["First-time", "Repeat"]

    def __init__(self, ctx: Ctx, use_memory: bool = True):
        super().__init__(ctx)
        self.use_memory = use_memory
        self.agents = Agents(self.meko, self.llm)
        Path(ctx.s.data_dir).mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(Path(ctx.s.data_dir) / "dejafix.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS results(id TEXT PRIMARY KEY, data TEXT, path TEXT, status TEXT,
                           case_id TEXT, minutes REAL, tokens INTEGER, steps INTEGER, correct INTEGER, created REAL)""")
        try:
            self.db.execute("ALTER TABLE results ADD COLUMN seconds REAL")
        except sqlite3.OperationalError:
            pass
        self.tickets = tickets()
        self.by_id = {t["id"]: t for t in self.tickets}
        self.n = 0

    def meta(self) -> dict:
        return {**super().meta(), "feed_title": self.feed_title}

    # -- actions --------------------------------------------------------------------
    def do_load_docs(self, _: dict) -> dict:
        docs = {p.name: p.read_text() for p in sorted((HERE / "kb").glob("*.md"))}
        self.progress("indexing product docs into the knowledge base")
        return kb.seed(self.meko, KNOW, docs, "dejafix:librarian")

    def do_first_half(self, _: dict) -> None:
        self._work(self.tickets[:20])

    def do_second_half(self, _: dict) -> None:
        self._work(self.tickets[20:])

    def do_review(self, _: dict) -> dict:
        """The QA agent checks each proposed fix against the docs on its own and approves
        the ones it can ground; anything else stays in the human queue (approve/reject in the UI)."""
        out = {"approved_by_qa": 0, "left_for_human": 0}
        for r in self.db.execute("SELECT id FROM results WHERE status='pending'").fetchall():
            t, rec = self.by_id[r["id"]], json.loads(self._row(r["id"])["data"])
            case = self.tracer.case(f"{r['id']}:qa", f"{r['id']} QA review")
            qa = self.agents.qa_review(t, rec["info"], rec["fix"], case)
            case.step("qa", "check fix against docs", {"fix": rec["fix"]}, qa,
                      (f"grounded in '{qa['section']}' ({qa.get('evidence')}): approve" if qa["verdict"] == "approve"
                       else "could not ground this fix in the docs for this ticket: left for a human"),
                      tokens_in=qa["tokens_in"], tokens_out=qa["tokens_out"])
            rec["qa"] = {k: qa.get(k) for k in ("verdict", "section", "grounded", "matches_ticket", "reviewer_said")}
            self.db.execute("UPDATE results SET data=? WHERE id=?", (json.dumps(rec), r["id"]))
            self.db.commit()
            if qa["verdict"] == "approve":
                self.item_action(r["id"], "approve", {"approver": "qa:dejafix_qa"})
                out["approved_by_qa"] += 1
            else:
                out["left_for_human"] += 1
        return out

    def reset(self) -> None:
        self.db.execute("DELETE FROM results")
        self.db.commit()
        self.meko.delete_memories(KNOW, set(FIX_AUTHORS))
        # earlier runs' ticket threads, so "similar past tickets" only counts this run's tickets
        conv = self.meko.read_id()
        res = self.meko.call("conversation_list", conversation_id=conv, agent_id="dejafix:helpdesk",
                             datapack_id=self.meko.dp(TICKETS), limit=200)
        for c in (res.get("conversations", []) if isinstance(res, dict) else res or []):
            try:
                self.meko.call("conversation_delete", conversation_id=c["id"], agent_id="dejafix:helpdesk",
                               datapack_id=self.meko.dp(TICKETS))
            except MekoError:
                pass

    # -- one ticket -------------------------------------------------------------------
    def _work(self, batch: list[dict]) -> None:
        for i, t in enumerate(batch):
            self.progress(f"ticket {t['id']}", i, len(batch))
            if not self._row(t["id"]):
                self.process(t)

    def process(self, t: dict) -> dict:
        ag = self.agents
        case = self.tracer.case(t["id"], f"{t['id']} {t['subject']}")
        mins, toks, model_s = 0.0, 0, 0.0
        t0 = time.perf_counter()
        info = intake(t, self.llm)
        case.step("intake", "read ticket", {"subject": t["subject"], "body": t["body"]}, info,
                  f"codes {info['codes'] or 'none'}; area {info['areas'] or 'unknown'}; language {info['lang']} "
                  f"(detected by {info['lang_detected_by']})" + (f"; English via {info['gloss_via']}" if info["gloss_via"] else ""))
        mins += COST["intake"]

        if self.use_memory:
            t1 = time.perf_counter()
            tri = ag.triage(t, info, case)
            case.step("triage", "search before solving", {"query": tri["query"], "datapacks": [KNOW, TICKETS]},
                      {"fixes": tri["fixes"], "docs": [d["source"] for d in tri["docs"]],
                       "similar_past_tickets": tri["past_tickets"], "token_savings": tri["token_savings"]},
                      (f"best remembered fix fits {tri['fixes'][0]['fit']:.2f} (by {tri['fixes'][0]['by']})"
                       if tri["fixes"] else "no verified fix in collective memory") +
                      f"; {len(tri['docs'])} doc sections; {tri['past_tickets']} similar past tickets",
                      kind="retrieval", ms=(time.perf_counter() - t1) * 1000)
            mins += COST["search"]
        else:
            tri = {"fixes": [], "docs": []}

        best = tri["fixes"][0] if tri["fixes"] and tri["fixes"][0]["fit"] >= 0.6 else None
        resolver = "tier1_a" if self.n % 2 == 0 else "tier1_b"
        self.n += 1
        rec: dict = {"info": info, "resolver": resolver}

        if info["one_off"]:
            path, status, fix = "routed", "done", None
            case.step("triage", "route", info["one_off"], {"queue": info["one_off"]},
                      f"not a product problem: routed to the {info['one_off'].replace('_', ' ')} queue")
            mins += COST["reply"]
        elif best:
            path, status = "reused", "done"
            out = ag.apply_fix(resolver, t, best, case)
            fix = out["fix"]
            toks += out["tokens_in"] + out["tokens_out"]
            model_s += out["seconds"]
            case.step(resolver, "apply verified fix", {"memory_id": best["id"], "learned_by": best["by"]},
                      {"fix": fix, "reply": out["reply"]},
                      f"reused fix {best['id'][:8]} learned by {best['by']} (fit {best['fit']}); no diagnosis needed",
                      tokens_in=out["tokens_in"], tokens_out=out["tokens_out"], model=out["model"])
            mins += COST["apply_known_fix"]
            rec.update(memory_id=best["id"], learned_by=best["by"], reply=out["reply"])
        else:
            d = ag.diagnose(t, info, tri["docs"], case)
            toks += d["tokens_in"] + d["tokens_out"]
            model_s += d["seconds"]
            for k, h in enumerate(d["tested"]):
                case.step("specialist", f"test hypothesis {k + 1}", {"candidate": h["hypothesis"], "source": h["source"]},
                          {"verdict": h["verdict"]}, f"{h['hypothesis']}: {h['verdict']}")
            n_diag = ISSUES.get(t["truth"], {}).get("diag", 2)  # effort model only (secondary metric)
            mins += COST["read_doc"] * min(d["docs_read"], 4) + COST["diagnostic"] * n_diag
            if d["fix"]:
                path, status, fix = "solved_from_docs", "pending", d["fix"]
                case.step("specialist", "propose fix", {"docs_read": d["docs_read"], "source": d["source"]}, {"fix": fix},
                          f"worked it out from {d['source']}; proposed for human approval (not saved yet)",
                          tokens_in=d["tokens_in"], tokens_out=d["tokens_out"])
            else:
                path, status = "human", "done"
                fix = ISSUES[t["truth"]]["fix"]  # the human specialist's answer
                case.step("lead", "human escalation", {"why": "no documented or remembered fix"}, {"fix": fix},
                          "escalated to a human specialist, who solved it", kind="human",
                          tokens_in=d["tokens_in"], tokens_out=d["tokens_out"])
                mins += COST["human_escalation"]
                if self.use_memory:
                    mid = ag.save_fix("lead", t, info, fix, "human:lead", case)
                    case.step("lead", "save human fix", {"datapack": KNOW}, {"memory_id": mid},
                              "human fix flows back into collective memory", kind="memory_write")
                    rec["saved_memory"] = mid
            rec["reply"] = f"We found the cause. {fix}" if fix else ""
            mins += COST["reply"]

        correct = None if t["truth"].startswith("oneoff") else int(bool(fix) and CHECK[t["truth"]] in fix.lower())
        n_steps = case.n
        wall = time.perf_counter() - t0
        # measured: wall clock of the whole pipeline (Meko calls included); with a key the model calls are inside it,
        # without one their latency is estimated from the exact token counts (mekokit.llm.est_seconds)
        secs = round(wall + (0 if self.llm.enabled else model_s), 2)
        rec.update(fix=fix, ms=wall * 1000, model_s=round(model_s, 2), seconds=secs)
        case.step("helpdesk", "close ticket", {"path": path},
                  {"seconds": secs, "effort_minutes": mins, "tokens": toks, "correct": correct},
                  f"{path.replace('_', ' ')} · {secs:.1f} s handle time ({wall:.1f} s measured + "
                  f"{0 if self.llm.enabled else model_s:.1f} s model) · {toks} tokens")
        self._store_ticket_conversation(t, rec.get("reply") or "Routed.")
        self.db.execute("INSERT OR REPLACE INTO results(id, data, path, status, case_id, minutes, tokens, steps, correct,"
                        " created, seconds) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (t["id"], json.dumps(rec, default=str), path, status, case.id, mins, toks, n_steps,
                         correct, time.time(), secs))
        self.db.commit()
        return rec

    def _store_ticket_conversation(self, t: dict, reply: str) -> None:
        def job() -> None:
            conv = self.meko.conversation_create("dejafix:helpdesk", f"{t['id']} {t['subject']}", TICKETS)
            self.meko.retry(lambda: self.meko.add_message(conv, "dejafix:helpdesk", TICKETS,
                                                          f"{t['subject']}\n{t['body']}", reply))
        self.meko.submit(job, f"ticket conv {t['id']}")

    # -- per-ticket actions (human in the loop) ------------------------------------------
    def item_action(self, item_id: str, name: str, payload: dict) -> dict:
        row = self._row(item_id)
        if not row or row["status"] != "pending" or name not in ("approve", "reject"):
            raise KeyError(name)
        t, rec = self.by_id[item_id], json.loads(row["data"])
        case = self.tracer.case(f"{item_id}:review", f"{item_id} fix review")
        if name == "approve":
            # merge into an already-approved fix for the same problem instead of duplicating it
            dup = next((x for x in self.db.execute("SELECT id, data FROM results WHERE status='approved' OR path='human'")
                        if json.loads(x["data"]).get("fix") == rec["fix"] and json.loads(x["data"]).get("saved_memory")), None)
            if dup:
                mid = json.loads(dup["data"])["saved_memory"]
                case.step("reviewer", "approve fix (duplicate)", {"ticket": item_id, "same_as": dup["id"]}, {"memory_id": mid},
                          f"same fix already in memory from {dup['id']}; not saved twice", kind="human")
                rec["saved_memory"] = mid
                self.db.execute("UPDATE results SET status='approved', data=? WHERE id=?", (json.dumps(rec), item_id))
                self.db.commit()
                return {"status": "approved (already in memory)"}
            approver = payload.get("approver", "human:reviewer")
            mid = self.agents.save_fix("specialist", t, rec["info"], rec["fix"], approver, case)
            case.step("reviewer", "approve fix", {"ticket": item_id, "fix": rec["fix"], "approver": approver},
                      {"memory_id": mid}, f"approved by {approver}: saved as a verified fix every agent can reuse",
                      kind="human" if approver.startswith("human") else "decision")
            rec["approved_by"] = approver
            rec["saved_memory"] = mid
        else:
            case.step("reviewer", "reject fix", {"ticket": item_id, "fix": rec["fix"]}, {},
                      "human rejected: not saved to memory", kind="human")
        self.db.execute("UPDATE results SET status=?, data=? WHERE id=?",
                        ("approved" if name == "approve" else "rejected", json.dumps(rec), item_id))
        self.db.commit()
        return {"status": name + "d"}

    # -- read side -----------------------------------------------------------------------
    def _row(self, tid: str):
        return self.db.execute("SELECT * FROM results WHERE id=?", (tid,)).fetchone()

    def metrics(self) -> list[dict]:
        rows = [dict(r) for r in self.db.execute("SELECT * FROM results")]
        groups = {"First-time": [], "Repeat": []}
        for r in rows:
            t = self.by_id[r["id"]]
            if t["truth"].startswith("oneoff"):
                continue
            groups["First-time" if t["occurrence"] == 1 else "Repeat"].append(r)
        avg = lambda g, k: round(sum(x[k] for x in g) / len(g), 1) if g else None  # noqa: E731
        share = lambda g, f: round(sum(1 for x in g if f(x)) / len(g), 2) if g else None  # noqa: E731
        qa_rows = [json.loads(r["data"]) | {"correct": r["correct"]} for r in rows if json.loads(r["data"]).get("qa")]
        qa_ok = sum(1 for r in qa_rows if r["qa"]["verdict"] == "approve")
        qa_bad = sum(1 for r in qa_rows if r["qa"]["verdict"] == "approve" and r["correct"] == 0)
        qa_h = len(qa_rows) - qa_ok
        cross = sum(1 for r in rows if r["path"] == "reused" and
                    json.loads(r["data"]).get("learned_by", "").split(":")[-1] != json.loads(r["data"])["resolver"])
        m = [
            {"label": "Tickets", "values": {k: len(g) for k, g in groups.items()}},
            {"label": "Handle time (s, measured)", "values": {k: avg([x for x in g if x["seconds"] is not None], "seconds") for k, g in groups.items()}, "better": "lower"},
            {"label": "Effort model (agent-min)", "values": {k: avg(g, "minutes") for k, g in groups.items()}, "better": "lower"},
            {"label": "Tokens / ticket", "values": {k: avg(g, "tokens") for k, g in groups.items()}, "better": "lower"},
            {"label": "Steps / ticket", "values": {k: avg(g, "steps") for k, g in groups.items()}, "better": "lower"},
            {"label": "Solved by reuse", "unit": "%", "values": {k: share(g, lambda x: x["path"] == "reused") for k, g in groups.items()}, "better": "higher"},
            {"label": "Correct fix", "unit": "%", "values": {k: share(g, lambda x: x["correct"] == 1) for k, g in groups.items()}, "better": "higher"},
            {"label": "Human escalations", "values": {k: sum(1 for x in g if x["path"] == "human") for k, g in groups.items()}, "better": "lower"},
        ]
        m.append({"note": f"Cross-agent reuse: {cross} tickets solved with a fix another agent learned. "
                          f"Tokens: {'Claude usage' if self.llm.enabled else 'estimated from the exact prompts'}. "
                          "Handle time = measured wall clock (Meko calls included) + model latency "
                          f"{'measured' if self.llm.enabled else 'estimated from the exact token counts'}; "
                          "human escalation time is not included (counted as escalations). "
                          f"QA agent approved {qa_ok} fixes ({qa_bad} later scored wrong); {qa_h} left for a human."})
        return m

    def items(self) -> list[dict]:
        tone = {"reused": "good", "solved_from_docs": "info", "human": "warn", "routed": "neutral"}
        label = {"reused": "reused fix", "solved_from_docs": "from docs", "human": "human", "routed": "routed"}
        out = []
        for r in self.db.execute("SELECT * FROM results ORDER BY id DESC"):
            t = self.by_id[r["id"]]
            badge = "needs human review" if r["status"] == "pending" else label[r["path"]]
            out.append({"id": r["id"], "title": t["subject"], "subtitle": f"{(r['seconds'] or 0):.1f} s · {r['tokens']} tok",
                        "badge": badge, "tone": "warn" if r["status"] == "pending" else tone[r["path"]],
                        "group": r["id"], "tag": t["lang"].upper() if t["lang"] != "en" else
                        ("REPEAT" if t["occurrence"] > 1 else ""), "tag_title": f"occurrence {t['occurrence']}"})
        return out

    def item(self, item_id: str) -> dict:
        r = self._row(item_id)
        if not r:
            return {}
        t, rec = self.by_id[item_id], json.loads(r["data"])
        steps = self.tracer.steps(r["case_id"])
        tri = next((s for s in steps if s["agent"] == "triage" and s["kind"] == "retrieval"), None)
        fixes = (tri["output"].get("fixes") if tri else []) or []
        d = {
            "title": f"{item_id} · {t['subject']}", "subtitle": f"{t['lang']} · occurrence {t['occurrence']} · resolver {rec['resolver']}",
            "badge": r["status"] if r["status"] != "done" else r["path"].replace("_", " "),
            "tone": {"reused": "good", "human": "warn", "solved_from_docs": "info"}.get(r["path"], "neutral"),
            "summary": rec.get("reply") or "",
            "case_id": r["case_id"],
            "sections": [
                {"title": "Ticket", "kind": "text", "data": t["body"]},
                {"title": "Outcome", "kind": "kv", "data": {
                    "path": r["path"], "fix": rec.get("fix") or "—", "fix correct (ground truth)": {1: "yes", 0: "NO", None: "n/a"}[r["correct"]],
                    "handle time (s)": r["seconds"], "effort model (agent-min)": r["minutes"], "tokens": r["tokens"],
                    "steps": r["steps"], "reused memory": rec.get("memory_id", "—"), "learned by": rec.get("learned_by", "—"),
                    "QA review": (f"{rec['qa']['verdict']} · section: {rec['qa']['section'] or 'not found in docs'}"
                                  if rec.get("qa") else "—"), "approved by": rec.get("approved_by", "—")}},
                {"title": "Fixes triage found in collective memory", "kind": "cards",
                 "data": [{"kind": f"fit {f['fit']}", "text": f["text"], "by": f["by"].split(":")[-1], "tone": "good" if f["fit"] >= 0.6 else "neutral"} for f in fixes]
                 or [{"kind": "nothing found", "text": "No verified fix matched; the ticket went to a specialist.", "tone": "neutral"}]},
            ],
            "actions": [{"id": "approve", "label": "Approve fix → memory", "tone": "good"},
                        {"id": "reject", "label": "Reject fix", "tone": "bad"}] if r["status"] == "pending" else [],
        }
        return d

    def replay(self, item_id: str) -> dict:
        r = self._row(item_id)
        if not r:
            return {"error": "unknown ticket"}
        steps = self.tracer.from_meko(r["case_id"])
        tri = next((s for s in steps if s.get("agent") == "dejafix:triage" and s.get("kind") == "retrieval"), None)
        if tri is None:
            return {"error": "no triage step in the Meko trace (routed or memory disabled)"}
        fixes = tri["output"]["fixes"]
        replayed = "reused" if fixes and fixes[0]["fit"] >= 0.6 else "worked fresh"
        original = "reused" if r["path"] == "reused" else "worked fresh"
        return {"source": "meko", "original": original, "replayed": replayed, "reproduced": original == replayed,
                "note": f"re-applied the triage rule (fit ≥ 0.6) to the {len(fixes)} candidate fixes recorded in the trace"}

    def memory_panels(self) -> list[dict]:
        rows = self.meko.memory_get_all(KNOW)
        fixes = [m for m in rows if trusted(m, {"verified_fix"}, FIX_AUTHORS, {"verified_fix": FIX_HEADER})]
        reused: dict[str, int] = {}
        for r in self.db.execute("SELECT data FROM results WHERE path='reused'"):
            mid = json.loads(r["data"]).get("memory_id")
            reused[mid] = reused.get(mid, 0) + 1
        pending = [dict(r) for r in self.db.execute("SELECT * FROM results WHERE status='pending'")]
        docs = self.meko.memory_get_all(KNOW, promoted=True)
        return [
            {"title": "Verified fixes (collective memory)", "datapack": KNOW,
             "cards": [{"kind": f"verified fix · reused {reused.get(m['id'], 0)}×", "text": m["memory"],
                        "by": m["agent_id"].split(":")[-1], "tone": "good",
                        "tags": (m.get("metadata") or {}).get("codes", [])} for m in fixes],
             "empty": "No approved fixes yet."},
            {"title": "Awaiting human approval", "datapack": "not saved yet",
             "cards": [{"kind": "proposed", "text": json.loads(p["data"])["fix"], "by": p["id"], "tone": "warn"} for p in pending],
             "empty": "Nothing pending."},
            {"title": "Product docs (knowledge base)", "datapack": KNOW,
             "cards": [{"kind": kb.source_of(d["memory"]), "text": kb.strip_marker(d["memory"])[:160], "tone": "info"}
                       for d in docs[:6]], "empty": "Load the docs first."},
        ]


def build(settings=None, use_memory: bool = True) -> DejaFix:
    return DejaFix(Ctx.build("dejafix", settings), use_memory)
