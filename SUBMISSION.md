# Déjà Fix · ContextCon submission

**Theme:** Theme 2 · Agentic support
**One line:** If one support agent fixed it yesterday, every agent knows it today, in any language.
**Repository:** https://github.com/Rokit12/dejafix
**Live demo:** https://rokit12.github.io/dejafix/ (recorded run on hosted Meko with Claude; click the steps to replay it)
**Demo video:** [docs/demo/dejafix.mp4](docs/demo/dejafix.mp4) (2:58)
**Pitch deck:** 12 slides (PDF uploaded with the submission)

## Problem
Support agents re-diagnose the same issue every time it comes in, and fixes found in one language never help tickets in another.

## Solution
Agents detect the ticket's language, retrieve docs and verified fixes from Meko, test hypotheses, and propose a fix. A QA agent approves only fixes grounded in the docs and the customer's symptoms; those become shared memories. Repeat tickets reuse them across languages.

## How it uses Meko
knowledge base for product docs, shared memory of verified fixes, `context_search`, conversations per ticket, recall of earlier ticket conversations.

## Third-party tools
lingua (language detection), Claude for translation and QA; Anthropic Claude (`claude-sonnet-5-5`), FastAPI dashboard, Playwright, Piper TTS + ffmpeg (demo video).

## Results
- Live with Claude (Dec 1, 2026), 24 repeat tickets: tokens per ticket 1,358 → 626 (−54%); solved by reuse 0% → 75%; correct fix 96% → 100%; human escalations 3 → 0; handle time 6.5 s → 5.8 s
- 18 tickets solved with a fix another agent learned (for example, the human lead's English fix reused for a Spanish ticket)
- QA agent approved 16 fixes; an unsupported fix goes to the human queue instead of memory (tested)
- Language detected correctly on 40/40 tickets (28 English, 7 Spanish, 5 French); Claude translated the 12 non-English ones for search

Logs for every live run are in `docs/live/`. The dashboard and tests also run fully offline on a local Meko stand-in.

## Run it
```bash
pip install -r requirements.txt && cp .env.example .env   # add MEKO_API_KEY, ANTHROPIC_API_KEY
uvicorn dejafix.server:app --port 8002                      # or: python -m dejafix.headless
```

## Known limits
- Synthetic tickets: 40 for one SaaS product, in English, Spanish and French.
- Time saved per ticket is small (6.5 s → 5.8 s); most of the gain is tokens and human escalations, and human time isn't in the measured figure.
- The QA reviewer is also a model (it approved all 16 fixes live); a code check that the fix is grounded in the docs is the backstop.
- Language detection covers six languages: English, Spanish, French, German, Portuguese and Italian.
