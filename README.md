# Déjà Fix: never solve it twice

**Theme 2 · Agentic support.** 40 tickets for a SaaS product (12 recurring issues × 3, in English, Spanish and French, plus 4 one-offs). Triage searches collective memory, the docs and past tickets **before** anyone works a ticket. Two tier-1 agents reuse verified fixes; a specialist works new problems from the docs; a human lead solves what the docs don't cover. Only reviewed fixes become memory: a QA agent approves the fixes it can ground in the docs by itself, and anything it can't goes to a human queue.

**Key tools:** **lingua** (detects each ticket's language; Claude translates).

**Live demo:** [rokit12.github.io/dejafix/](https://rokit12.github.io/dejafix/). It's a recorded run on hosted Meko with Claude: click the numbered steps to replay what the agents did, and open any item to see its Meko decision trace. To run it live, follow [Setup](#setup).

## Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Results](#results-offline-local-meko-stand-in-no-model-key)
4. [Retrieval quality and Meko self-learning](#retrieval-quality-and-meko-self-learning)
5. [Live with Claude on hosted Meko](#live-with-claude-on-hosted-meko)
6. [Demo video](#demo-video)
7. [Run](#run)
8. [Setup](#setup)
9. [Language detection and translation](#language-detection-and-translation)
10. [How it's built](#how-its-built)
11. [Models](#models)
12. [What running on hosted Meko taught us](#what-running-on-hosted-meko-taught-us)
13. [Meko plan limits](#meko-plan-limits)
14. [Notes](#notes)

## Overview

![Déjà Fix](docs/screenshots/dejafix.png)

| Brief | Implementation |
|---|---|
| Search before solving | `context_search` on `dejafix-knowledge` (verified fixes + docs) and on `dejafix-tickets` (past ticket conversations) |
| Learn from every fix | approved fixes → `memory_add` (`VERIFIED FIX [area] … Fix: …`), merged instead of duplicated |
| Learn from people | problems the docs don't cover escalate to a human; the human's fix flows into memory |
| Prove it | first-time vs repeat: measured handle time, tokens, steps, correctness, escalations; same tickets with memory disabled |
| Encouraged: human-in-the-loop | specialist proposals wait for review. The QA agent (`dejafix:qa`, read-only) re-retrieves the docs itself and approves a fix only if it appears in a doc section that describes this ticket (shared error code or 2+ symptom words). Otherwise the ticket shows "needs human review" with approve/reject buttons. The answer key is used only to score the results |

## Architecture

```mermaid
flowchart LR
  T[Ticket, any language] --> IN[Intake<br/>lingua + Claude translation]
  IN --> TRI[Triage]
  TRI -->|context_search| K[(dejafix-knowledge<br/>docs KB + verified fixes)]
  TRI -->|recall past threads| TK[(dejafix-tickets<br/>conversations)]
  TRI -->|known fix| T1[Tier-1 agents]
  TRI -->|new problem| SP[Specialist<br/>tests causes from docs]
  TRI -->|not in docs| HL[Human lead]
  T1 & SP & HL --> QA[QA agent<br/>read-only, docs-grounded]
  QA -->|approved| K
  QA -->|unsupported| HQ[Human queue]
  T1 & SP & HL --> R[Reply in customer's language]
  SL[Meko self-learning] -.->|weak searches → context notes| K
```

Solid arrows are what agents read and write in Meko; dotted ones are traces and the self-learning loop.

## Results (offline, local Meko stand-in, no model key)

| Repeat tickets | No shared memory | With Meko |
|---|---:|---:|
| Handle time, measured (s) | 1.8 | 1.6 |
| Effort model (agent-min) | 70.6 | 24.8 |
| Tokens / ticket | 433 | 275 |
| Solved by reuse | 0% | 67% |
| Correct fix | 96% | 100% |
| Human escalations | 3 | 0 |

QA review: 16 fixes approved by the QA agent, 0 of them wrong by the answer key, 0 left for a human. A fix the docs don't support ("clear the browser cache" for a webhook 410) goes to the human queue (tested).

**How time is measured.** Handle time is the wall clock of the whole ticket pipeline, Meko calls included. With `ANTHROPIC_API_KEY` the model calls are inside that clock. Without a key, each model call's latency is estimated from its exact token counts (0.6 s first token + input at 5,000 tok/s + output at 60 tok/s, `mekokit.llm.est_seconds`) and added. The specialist's diagnosis is real work: one model call per candidate cause tested, then one to write the fix.

**What the numbers say.** Machine time per repeat ticket falls only about 10% (1.8 s → 1.6 s), because answering from memory and answering from the docs each take about one model call. Most of the saving is human work and tokens: three repeat escalations to a human specialist drop to zero, and tokens fall 37%. Human time isn't in the measured figure; it shows up as escalations. The fixed effort model (intake 1, search 0.5, apply known fix 4, read doc 6, diagnostic 12, human escalation 45, reply 2 minutes) is kept as a secondary estimate of the human-equivalent effort.

**Live on hosted Meko, current version** (Standard tier, Nov 28, 2026, [log](docs/live/dejafix-live-2026-11-28.log)), repeat tickets:

| | No shared memory | With Meko |
|---|---:|---:|
| Tokens / ticket | 433 | **209** (−52%) |
| Solved by reuse | 0% | **75%** |
| Correct fix | 96% | **100%** |
| Human escalations | 3 | **0** |
| Handle time, measured (s) | 1.8 | 3.6 (first-time with Meko: 9.4) |
| Effort model (agent-min) | 70.6 | 15.8 |

Past ticket threads are stored as Meko conversations and searched on every new ticket: 32 of 40 tickets found similar past threads live. This needed a fix, because hosted `context_search` only searches the current conversation; the triage agent now lists and reads the datapack's earlier ticket threads. That run also counted threads left by earlier runs, which reset now deletes. The QA agent approved 16 fixes; none were wrong and none needed a human. 18 tickets were solved with a fix another agent had learned. **Measured time, stated plainly:** with Meko, a repeat ticket takes 3.6 s against 9.4 s first-time. But the no-memory baseline makes no Meko calls, so it takes 1.8 s; on raw machine time, Meko's network round-trips cost more than they save at this scale. The gains are tokens, correctness and human escalations, and the escalations are where the real time goes (a human specialist's diagnosis, not counted in measured seconds).

## Retrieval quality and Meko self-learning

Every repo ships `mekokit/learning.py`, which uses Meko's self-learning tools on the hosted service. It runs in five steps:

1. `selflearning_query_log` lists the agents' searches that Meko rated low or mid.
2. For each one, Claude checks whether any stored memory or knowledge document answers it.
3. If one does, the loop adds a `CONTEXT NOTE` memory that pairs the question with that answer word for word.
4. `selflearning_verify` asks Meko to replay the original search and say whether its score went up.
5. Eight held-out probes (`dejafix/probes.py`) score retrieval before and after, with hit@1, hit@3 and MRR. If those probes get worse, the loop deletes its own notes.

Run on hosted Meko, 2026-12-04 ([json](docs/live/selflearning-cloud-2026-12-04.json)):

| Probes (held out) | hit@1 | hit@3 | MRR |
|---|---:|---:|---:|
| Before · as agents ask today | 62% | 100% | 0.81 |
| Before · as a plain question | 100% | 100% | 1.00 |
| After loop · as agents ask today | 62% | 100% | 0.81 |
| After loop · as a plain question | 100% | 100% | 1.00 |

| Datapack (Meko's replay of real agent searches) | Weak searches | Note added | Score up | Mean score gain | Band up | Reached high |
|---|---:|---:|---:|---:|---:|---:|
| dejafix-knowledge | 8 | 7 | 5 | +0.04 | 3 | 3 |
| dejafix-tickets | 8 | 3 | 3 | +0.19 | 3 | 3 |

Retrieval was already strong, and the held-out probes did not change. In Meko's own replay, 6 of 16 weak searches moved up a band and reached high.

Run it yourself: `MEKO_MODE=cloud python -m mekokit.learning dejafix`. Use `--seed` for the local stand-in.

## Live with Claude on hosted Meko

Nov 29, 2026: hosted Meko (Standard tier) plus `claude-sonnet-5-5`, every model call real (0 fallbacks), [log](docs/live/dejafix-live-claude-2026-11-29.log).

Repeat tickets:

| | No shared memory | With Meko |
|---|---:|---:|
| Tokens / ticket (real usage) | 1,298 | **629** (−52%) |
| Solved by reuse | 0% | **75%** |
| Correct fix | 96% | **100%** |
| Human escalations | 3 | **0** |
| Handle time, measured (s) | 5.8 | 7.6 (first-time with Meko: 14.1) |

The model wrote every reply and tested each candidate cause, and the QA agent (also the model) approved all 16 proposed fixes. In raw seconds Meko is still slower on hosted Meko: its network round trips cost more than the model calls that reuse saves. With the local stand-in, where Meko calls are near-instant, the same run is faster with memory (3.4 s vs 6.1 s per repeat ticket).

**Dec 1 rerun with lingua and parallel lookups** ([log](docs/live/dejafix-live-claude-2026-12-01.log)): repeat tickets now take **5.8 s with Meko against 6.5 s without**, so Meko is faster in real seconds on hosted Meko (it was slower before the two independent lookups ran in parallel). Tokens −54% (626 vs 1,358), 75% reuse, 100% correct, escalations 3 → 0. lingua identified the language of all 40 tickets, and the model translated the 12 Spanish and French ones for retrieval.

## Demo video
[docs/demo/dejafix.mp4](docs/demo/dejafix.mp4): 2:58, narrated and captioned. Regenerate it with:
```bash
python scripts/demo_video.py          # add --live to record against hosted Meko and the model
```
Needs ffmpeg, playwright's Chromium, and Piper (`pip install piper-tts`, set `PIPER_VOICE` to an .onnx voice) or espeak-ng.

## Run
```bash
uvicorn dejafix.server:app --port 8002     # or: python -m dejafix.headless --baseline
```

To record a run as a static demo page (this is how the live demo was made):

```bash
MEKO_MODE=cloud python -m mekokit.snapshot dejafix load_docs first_half review second_half --sleep-before second_half --out demo-site
```

## Setup

```bash
pip install -r requirements.txt
python -m pytest -q                              # no keys needed
uvicorn dejafix.server:app --port 8002         # dashboard at http://localhost:8002
python -m dejafix.headless                        # or headless, printing the metrics
```

Open the dashboard, press the numbered steps left to right, then click any item. The timeline shows every agent step (retrievals, memory writes, access denials, tool calls) with timing and tokens. **Replay from Meko trace** re-runs the decision from the trace stored in Meko, and **Raw Meko trace** shows `conversation_get`.

**Connect real Meko.** `cp .env.example .env` and set `MEKO_API_KEY` (from your Meko account → API keys). The app then uses hosted Meko and creates its datapacks on first use. `ANTHROPIC_API_KEY` is optional: with it, agents that write text use Claude and real token usage is recorded. `DATABASE_URL` (YugabyteDB/Postgres, see `docker-compose.yml`) is optional for the app's own tables; SQLite otherwise. On a Free-tier account that can't create more datapacks, map them onto an existing one: `MEKO_DATAPACK_MAP="*=meko_default_datapack"`.

## Language detection and translation

Tickets don't arrive labelled with their language, so intake detects it from the text with [lingua](https://github.com/pemistahl/lingua-py) (restricted to English, Spanish, French, German, Portuguese and Italian): **40/40 tickets correct**. The synthetic data's language label is now only a fallback when lingua isn't installed, and a test gives intake a deliberately wrong label to prove it isn't used. For a non-English ticket, intake builds an English version for retrieval against the English docs. With a model key that's a model translation ("Error 429 in the API: Our script receives HTTP 429 Too Many Requests when loading records"); without one, a small Spanish/French glossary (which gave just "records" for that ticket). Replies still go out in the customer's language.

## How it's built

```
dejafix/        the agents, data, app, dashboard server, headless runner, tests
mekokit/       the Meko layer: MCP client, typed Meko client, local stand-in with Meko's tool surface (tests and keyless
               runs), per-agent datapack scopes and roles, decision traces (one Meko conversation per decision),
               knowledge seeding, plain-English explanations, Postgres in the datapack (AMP), token accounting, dashboard
tests/         tests for mekokit
scripts/       screenshots.py: runs the dashboard and captures docs/screenshots/dejafix.png
```

Offline runs use `mekokit`'s local stand-in, which implements Meko's tool names and the response shapes verified on hosted Meko. Live runs use the same code against `https://mcp.mekodata.ai/mcp` (logs in [docs/live](docs/live)).

## Models

With `ANTHROPIC_API_KEY` set, agents call Claude (`claude-sonnet-5-5` by default; set `LLM_MODEL` to change it). Here the model writes customer replies (in the customer's language), tests candidate causes from the docs one by one (yes/no), and reviews each proposed fix as the QA agent. What stays deterministic, so results are auditable and replayable: which fixes are retrieved and scored, routing, and the fail-safe that a fix is only saved if it is grounded in the docs *and* the reviewer approves.

Without a key, each model call is replaced by deterministic text built from the same retrieved context, and tokens are estimated from the exact prompt. Every run with a key ends with a line like `llm: claude-sonnet-5-5 · 96 model calls · 0 fallbacks`. Any call that failed is counted as a fallback and its error is shown, never hidden. Extended thinking is off for these short, structured turns (`LLM_THINKING=1` turns it on).

## What running on hosted Meko taught us

All of these are handled in `mekokit` and pinned by tests against the local stand-in:

1. **Stored turns become memories.** Meko auto-extracts memories from conversation turns, and memory search spans every agent in a datapack. Traces therefore live in a separate `dejafix-traces` datapack, and evidence only counts if it carries our metadata `kind`, or comes from one of our agents and *starts with* our header (extracted text can quote headers).
2. **`context_search`'s knowledge bucket came back empty for promoted knowledge**, while `knowledgebase_search` found it; the client falls back automatically and labels it. Hosted KB search also trims results relative to the best match, so agents query per concern.
3. **Document upload never indexed** (S3 upload accepted, document stayed `awaiting_upload`), while `memory_promote` makes content searchable immediately, so knowledge is seeded via promote.
4. **Response shapes differ by tool**: `memory_add` takes metadata as a JSON string; `memory_get_all` returns `memories` / `promoted_memories` with `data` and no metadata; tool results can be JSON text inside `structuredContent`; `conversation_get` returns JSON already parsed.
5. **Eventual consistency**: new conversations can 404 for seconds; new memories take seconds to become searchable. Writes retry with backoff; agents keep a write-through view of their own recent writes.
6. **`memory_delete_all` removes ~1 row per call**, so reset deletes by id in parallel.
7. **`conversation_add_message` is accepted asynchronously**: a trace read right after writing can miss the last messages (an audit read 7 s after billing found 0 of 5 denials; re-read later, 5 of 5). `from_meko` now waits until Meko holds every step that was written.
8. **Each API key is rate-limited.** Eight apps running at once got `PAT_RATE_LIMITED` ("retry after 60s"). The client now waits the time Meko asks for and retries.
9. **`context_search` only searches the current conversation.** Its conversation bucket came back empty for earlier sessions that were stored in the same datapack. Recalling past conversations now lists the datapack's conversations and reads them (`recall_conversations`). Meko does extract memories from those turns automatically, and memory search finds them.
10. **Long write runs meet gateway errors.** Writing about 3,600 customer-memory updates hit a `502 Bad Gateway` once and a dropped connection once. The client now retries those for calls that are safe to repeat (searches, reads, updates), but not for adds, where a retry could create a duplicate.

## Meko plan limits

The live runs of Nov 28, 2026 used the **Standard** tier (50 datapacks, 10,000 conversations, 30,000 memory adds; mekodata.ai/pricing). The notes below are from the Free tier, where development started.


Free accounts can create 10 datapacks **over the account's lifetime** (deleting datapacks does not free slots: measured) and get 1,000 lifetime calls each for `conversation_add_message`, `context_search`, `memory_search` and `knowledgebase_search` (Meko docs). Traces are therefore written as **one Meko message per decision** containing every step (set `MEKO_TRACE_MODE=step` for one message per step). One full live pass of all eight apps needs about 18 datapacks and ~460 trace messages, ~345 `context_search`, ~250 `memory_search` calls. Before recording all eight live, upgrade to Standard or ask Yugabyte (Discord) for hackathon credits; or use `MEKO_DATAPACK_MAP="*=<existing datapack>"` to run apps inside one existing datapack (at the cost of server-side separation and some retrieval quality).

## Notes

- All data is synthetic. Any ground-truth labels are used only for scoring; agents never see them.
- Without an LLM key, agents are deterministic: they build the real prompts, retrieve from Meko and follow its context, but generation is rule- or template-based, and tokens are estimated from the exact prompts. The effect of shared context is measured the same way with or without a model.
