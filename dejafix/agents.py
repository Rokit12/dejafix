"""Déjà Fix agents.

intake      reads the ticket, pulls out error codes and the product area (EN/ES/FR)
triage      searches collective memory + docs + past tickets BEFORE anyone works the ticket
tier1_a/b   two front-line resolvers; apply a verified fix when triage finds one
specialist  works new problems from the product docs, proposes a fix for human approval
lead        human escalation for problems the docs don't cover; their fix flows into memory
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from mekokit import Case, Scope, kb, trusted
from mekokit.llm import LLM

KNOW = "dejafix-knowledge"   # product docs (KB) + verified fixes (memory)
TICKETS = "dejafix-tickets"  # ticket conversations, searchable

AREA_WORDS = {
    "sign-in": ["sso", "okta", "saml", "login", "log in", "sign in", "inicio de sesión", "2fa", "two-factor", "authenticator",
                "deux facteurs", "authentification"],
    "integrations": ["webhook", "salesforce", "slack", "sync", "synchronisation", "channel"],
    "api": ["api", "429", "rate limit", "too many requests"],
    "data": ["csv", "import", "importación", "excel"],
    "scheduling": ["schedule", "scheduled", "daylight", "clocks changed", "programado", "programación", "hora tarde", "cambio de horario"],
    "email": ["email", "spam", "correos", "dkim"],
    "billing": ["invoice", "vat", "facture", "tva", "seat", "seats", "subscription", "usuarios"],
    "dashboards": ["dashboard", "safari", "widget", "tableaux"],
}
ONE_OFF = {"feature_request": ["feature request", "any plans", "dark"], "privacy_request": ["gdpr", "personal data"],
           "account_admin": ["rebranded", "company name", "workspace name"], "billing_admin": ["cancel"]}
# Intake glosses key ES/FR support terms into English (an LLM would translate;
# this keeps the no-key mode honest and deterministic).
GLOSS = {"inicio de sesión": "login sign in", "bucle": "loop", "deux facteurs": "two-factor", "codes": "codes",
         "refusés": "rejected invalid", "deshabilitado": "disabled", "entregas": "deliveries", "synchronisation": "sync",
         "échoue": "fails", "comptes": "accounts", "registros": "records", "canal privé": "private channel",
         "importación": "import", "atascada": "stuck", "archivo": "file", "programación": "schedule scheduled",
         "programado": "scheduled", "hora tarde": "hour late", "cambio de horario": "daylight saving clocks changed",
         "correos": "emails", "llegan a spam": "spam", "dominio": "domain", "facture": "invoice", "tva": "vat",
         "tableaux de bord": "dashboards", "vides": "blank empty", "usuarios": "users", "desactivamos": "deactivated",
         "añadir": "add", "deshabilitó": "disabled"}
CODE_RE = re.compile(r"\b(ERR_[A-Z0-9_]+|HTTP \d{3}|channel_not_found)\b")
FIX_HEADER = "VERIFIED FIX"
FIX_AUTHORS = {"dejafix:specialist", "dejafix:lead"}

# Secondary metric only: a fixed per-action effort model (minutes) for what the
# same work would cost a human agent. The primary handle time is measured.
COST = {"intake": 1, "search": 0.5, "apply_known_fix": 4, "read_doc": 6, "diagnostic": 12, "human_escalation": 45,
        "reply": 2}


_DETECTOR = None


def detect_language(text: str) -> str | None:
    """ISO 639-1 code of the ticket's language with lingua (None if lingua isn't installed)."""
    global _DETECTOR
    try:
        from lingua import Language, LanguageDetectorBuilder
    except ImportError:
        return None
    if _DETECTOR is None:
        _DETECTOR = LanguageDetectorBuilder.from_languages(
            Language.ENGLISH, Language.SPANISH, Language.FRENCH, Language.GERMAN, Language.PORTUGUESE, Language.ITALIAN).build()
    lang = _DETECTOR.detect_language_of(text)
    return lang.iso_code_639_1.name.lower() if lang else None


def intake(t: dict, llm=None) -> dict:
    """Read a ticket: error codes, product area, one-off issues, and its language. Non-English tickets get an English
    rendering for retrieval: a model translation when a model is available, otherwise a small glossary."""
    raw = f"{t['subject']} {t['body']}"
    text = raw.lower()
    detected = detect_language(raw)
    lang = detected or t.get("lang", "en")  # the data's label is only a fallback when lingua isn't installed
    codes = sorted(set(CODE_RE.findall(raw)))
    oneoff = next((c for c, ws in ONE_OFF.items() if any(w in text for w in ws)), None)
    gloss, via = "", None
    if lang != "en":
        gloss = " ".join(v for k, v in GLOSS.items() if k in text)
        via = "glossary"
        if llm is not None and llm.enabled:
            c = llm.complete("Translate this customer-support ticket into plain English. Keep error codes, product names and "
                             "numbers exactly. Reply with the translation only.", raw, lambda: gloss, max_tokens=300)
            if not c.estimated:
                gloss, via = c.text.strip(), "model translation"
    areas = [a for a, ws in AREA_WORDS.items() if any(w in f"{text} {gloss.lower()}" for w in ws)]
    return {"codes": codes, "areas": areas, "one_off": oneoff if not codes else None, "lang": lang,
            "lang_detected_by": "lingua" if detected else "data label", "gloss": gloss, "gloss_via": via}


def words(s: str) -> set[str]:
    stop = {"with", "from", "that", "this", "have", "just", "even", "every", "since", "after", "still", "page", "error",
            "the", "and", "our", "for", "not", "but", "you", "are", "las", "los", "del", "con", "une", "est", "les",
            "des", "por", "que", "can", "all", "now", "got", "day", "two", "has", "was"}
    return {w for w in re.findall(r"[a-zà-ÿ0-9]{3,}", s.lower())} - stop


def fix_signature(text: str) -> dict:
    codes = set(CODE_RE.findall(text))
    m = re.search(r"\[(.*?)\]", text)
    return {"codes": codes, "area": m.group(1) if m else ""}


def score_fix(mem: dict, info: dict, ticket: dict) -> float:
    """How well a remembered fix fits this ticket. A shared error code is
    decisive; otherwise the product area must match, and symptom-word overlap
    plus Meko's own hybrid relevance score decide."""
    sig = fix_signature(mem["memory"])
    if sig["codes"] & set(info["codes"]):
        return 1.0
    if sig["codes"] and info["codes"]:
        return 0.0  # both name an error code and they differ: different problem
    if sig["area"] not in info["areas"]:
        return 0.0
    sym = mem["memory"].split("Fix:")[0]
    overlap = len(words(sym) & words(f"{ticket['subject']} {ticket['body']} {info.get('gloss', '')}"))
    rel = float(mem.get("score") or 0)
    return round(min(0.95, 0.3 + 0.1 * overlap + 0.4 * rel), 2)


def verdict(text: str, yes: tuple[str, ...]) -> str:
    """First word(s) of a model's one-line verdict, tolerant of quotes, markdown and capitals."""
    t = re.sub(r"^[\s*_`'\"#>-]+", "", (text or "").strip().lower())
    for y in yes:
        if t.startswith(y):
            return y
    return "no"


class Agents:
    def __init__(self, meko, llm: LLM):
        self.meko, self.llm = meko, llm
        self.scopes = {
            "triage": Scope(meko, "dejafix:triage", read={KNOW, TICKETS}),
            "tier1_a": Scope(meko, "dejafix:tier1_a", read={KNOW}),
            "tier1_b": Scope(meko, "dejafix:tier1_b", read={KNOW}),
            "specialist": Scope(meko, "dejafix:specialist", read={KNOW}, write={KNOW}),
            "lead": Scope(meko, "dejafix:lead", read={KNOW}, write={KNOW}),
            "qa": Scope(meko, "dejafix:qa", read={KNOW}),
        }

    # -- triage: search before solving ------------------------------------------
    def triage(self, t: dict, info: dict, case: Case) -> dict:
        q = " ".join([t["subject"], t["body"][:200], info.get("gloss", ""), *info["codes"], *info["areas"]])
        sc = self.scopes["triage"]
        recall = lambda: sc.recall_conversations(q, TICKETS, case, owner="dejafix:helpdesk", max_conversations=4, top=5)  # noqa: E731
        if self.meko.mode == "cloud":  # the two lookups are independent: run them together
            with ThreadPoolExecutor(2) as ex:
                fut = ex.submit(recall)
                res = sc.context_search(q, KNOW, case, limit=10)
                past = fut.result()
        else:
            res = sc.context_search(q, KNOW, case, limit=10)
            past = recall()
        fixes = []
        for m in res["memory"]:
            if trusted(m, {"verified_fix"}, FIX_AUTHORS, {"verified_fix": FIX_HEADER}):
                fixes.append({"id": m["id"], "text": m["memory"], "by": m["agent_id"],
                              "fit": round(score_fix(m, info, t), 2), "score": m.get("score")})
        fixes.sort(key=lambda f: -f["fit"])
        docs = [{"source": kb.source_of(k.get("chunk_text", "")), "text": kb.strip_marker(k.get("chunk_text", ""))}
                for k in res["knowledge"][:4]]
        return {"query": q, "fixes": fixes[:5], "docs": docs, "past_tickets": len(past),
                "token_savings": res["token_savings"]}

    # -- resolver applies a known fix ----------------------------------------------
    def apply_fix(self, who: str, t: dict, fix: dict, case: Case) -> dict:
        fix_text = fix["text"].split("Fix:", 1)[-1].split(" Source:")[0].strip()
        prompt = f"Ticket: {t['subject']}\n{t['body']}\n\nVerified fix from team memory:\n{fix_text}\n\nWrite the reply."
        c = self.llm.complete("You are a tier-1 support agent. Reply in the customer's language. Be brief.", prompt,
                              lambda: f"Thanks for reaching out. This is a known issue with a verified fix: {fix_text}")
        return {"fix": fix_text, "reply": c.text, "tokens_in": c.tokens_in, "tokens_out": c.tokens_out, "model": c.model,
                "seconds": c.seconds}

    # -- specialist works it out from the docs -------------------------------------
    def diagnose(self, t: dict, info: dict, docs: list[dict], case: Case) -> dict:
        sc = self.scopes["specialist"]
        q = f"{t['subject']} {info.get('gloss', '')} {' '.join(info['codes'])} troubleshooting fix"
        more = sc.knowledge_search(q, KNOW, case, limit=4)
        seen, pool = set(), []
        for d in docs + [{"source": kb.source_of(k.get("chunk_text", "")), "text": kb.strip_marker(k.get("chunk_text", ""))}
                         for k in more]:
            if d["source"] not in seen:
                seen.add(d["source"])
                pool.append(d)
        text = f"{t['subject']} {t['body']} {info.get('gloss', '')}".lower()
        # a doc section is a candidate per "## " heading, scored on code + symptom words
        sections = []
        for d in pool:
            for sec in re.split(r"\n(?=## )", d["text"]):
                if "Fix:" not in sec:
                    continue
                head = sec.split("Cause:")[0]
                s = (3 if any(c.lower() in sec.lower() for c in info["codes"]) else 0) + len(words(head) & words(text))
                sections.append((s, d["source"], sec))
        sections.sort(key=lambda x: -x[0])
        read = pool[:4]
        prompt = "Ticket:\n" + t["subject"] + "\n" + t["body"] + "\n\nDocs read:\n" + "\n---\n".join(d["text"] for d in read)
        code_in_docs = any(c.lower() in d["text"].lower() for c in info["codes"] for d in pool)
        best = sections[0] if sections else None
        # an error code that no doc mentions means the docs don't cover it: don't guess
        if best is None or best[0] < 1 or (info["codes"] and not code_in_docs):
            c = self.llm.complete("You are a support specialist.", prompt, lambda: "NO DOCUMENTED FIX FOUND")
            return {"fix": None, "docs_read": len(read), "tested": [], "tokens_in": c.tokens_in,
                    "tokens_out": c.tokens_out, "seconds": c.seconds}
        # test the top candidate causes one by one (each a model call) until one explains the ticket
        tin = tout = 0
        secs = 0.0
        tested, chosen = [], None
        for cand in sections[:3]:
            score, src, sec = cand
            head = sec.split("\n")[0].lstrip("# ")
            h = self.llm.complete("You are a support specialist testing hypotheses. Decide whether this documented cause "
                                  "explains the customer's ticket. The ticket may be in any language. Reply on one line: "
                                  "'yes: <reason>' or 'no: <reason>'.",
                                  f"Ticket:\n{t['subject']}\n{t['body']}\n\nCandidate cause from the docs:\n{sec}",
                                  lambda: "yes" if cand == best else "no: symptoms differ", max_tokens=120)
            tin, tout, secs = tin + h.tokens_in, tout + h.tokens_out, secs + h.seconds
            ok = verdict(h.text, ("yes",)) == "yes"
            tested.append({"hypothesis": head, "source": src, "verdict": "yes" if ok else "no", "reason": h.text[:200]})
            if ok:
                chosen = cand
                break
        # the model's accepted cause wins; if it rejected all three, keep the best-scoring one (flagged as unconfirmed)
        best = chosen or best
        fix = best[2].split("Fix:", 1)[1].strip().split("\n")[0]
        c = self.llm.complete("You are a support specialist. Propose the fix.", prompt, lambda: f"Proposed fix: {fix}")
        return {"fix": fix, "source": best[1], "section": best[2].split("\n")[0].lstrip("# "), "docs_read": len(read),
                "tested": tested, "confirmed": chosen is not None, "tokens_in": c.tokens_in + tin, "tokens_out": c.tokens_out + tout,
                "seconds": c.seconds + secs}

    # -- QA reviewer: checks a proposed fix against the docs, independently ------------
    def qa_review(self, t: dict, info: dict, fix: str, case: Case) -> dict:
        """Approves only fixes it can ground in the knowledge base on its own: the fix
        must appear in a doc section the QA agent retrieves itself, and that section
        must describe this ticket (shared error code, or 2+ symptom words). It never
        sees the answer key; anything it cannot ground goes to the human queue."""
        sc = self.scopes["qa"]
        hits = sc.knowledge_search(f"{fix} {' '.join(info['codes'])}", KNOW, case, limit=5)
        text = f"{t['subject']} {t['body']} {info.get('gloss', '')}"
        checks = {"grounded": False, "matches_ticket": False, "section": None}
        for k in hits:
            for sec in re.split(r"\n(?=## )", kb.strip_marker(k.get("chunk_text", ""))):
                if "Fix:" not in sec or fix[:60].lower() not in sec.lower():
                    continue
                checks["grounded"], checks["section"] = True, sec.split("\n")[0].lstrip("# ")
                checks["section_text"] = sec[:1200]
                head = sec.split("Fix:")[0]
                code = any(c.lower() in head.lower() for c in info["codes"])
                checks["matches_ticket"] = code or len(words(head) & words(text)) >= 2
                checks["evidence"] = "shared error code" if code else f"{len(words(head) & words(text))} symptom words"
                break
            if checks["grounded"]:
                break
        c = self.llm.complete("You are a support QA reviewer deciding whether a proposed fix can be saved as a verified fix. "
                              "Approve when the ticket shows the symptom the documentation describes and the fix is the "
                              "documented one. Customers rarely know the underlying cause, so don't require them to confirm it. "
                              "Send it to a human if the symptom differs, the ticket shows something the documentation rules "
                              "out, or the fix isn't what the documentation says. Reply on one line: 'approve: <reason>' or "
                              "'needs human: <reason>'.",
                              f"Ticket:\n{text}\n\nProposed fix:\n{fix}\n\nDocumentation section it came from "
                              f"({checks['section'] or 'not found in the docs'}):\n{checks.get('section_text', '')}",
                              lambda: "approve" if checks["grounded"] and checks["matches_ticket"] else "needs human",
                              max_tokens=120)
        # fail safe: the fix must be grounded in the docs AND the reviewer must approve it
        model_ok = verdict(c.text, ("approve",)) == "approve"
        checks["verdict"] = "approve" if model_ok and checks["grounded"] and checks["matches_ticket"] else "human"
        checks["reviewer_said"] = c.text[:200]
        checks.update(tokens_in=c.tokens_in, tokens_out=c.tokens_out)
        return checks

    # -- learning ---------------------------------------------------------------------
    @staticmethod
    def fix_text(t: dict, info: dict, fix: str, solved_by: str, approved_by: str) -> str:
        area = (info["areas"] or ["general"])[0]
        codes = ", ".join(info["codes"]) or "none"
        sym = f"{t['subject']}. {t['body'][:160]} {info.get('gloss', '')}".strip()
        return (f"{FIX_HEADER} [{area}] — Symptoms: {sym}. Error codes: {codes}. Fix: {fix} "
                f"Source: {t['id']} solved by {solved_by}, approved by {approved_by}.")

    def save_fix(self, who: str, t: dict, info: dict, fix: str, approved_by: str, case: Case) -> str:
        area = (info["areas"] or ["general"])[0]
        return self.scopes[who].remember(
            self.fix_text(t, info, fix, f"dejafix:{who}", approved_by), KNOW, case,
            {"kind": "verified_fix", "area": area, "codes": info["codes"], "ticket": t["id"]})
