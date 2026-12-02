# Déjà Fix · ContextCon submission

**Theme:** Theme 2 · Agentic support
**One line:** If one support agent fixed it yesterday, every agent knows it today, in any language.
**Repository:** https://github.com/<your-account>/dejafix
**Demo video:** [docs/demo/dejafix.mp4](docs/demo/dejafix.mp4)

## Problem
Support agents re-diagnose the same issue every time it comes in, and fixes found in one language never help tickets in another.

## Solution
Agents detect the ticket's language, retrieve docs and verified fixes from Meko, test hypotheses, and propose a fix. A QA agent approves only fixes grounded in the docs and the customer's symptoms; those become shared memories. Repeat tickets reuse them across languages.

## How it uses Meko
knowledge base for product docs, shared memory of verified fixes, `context_search`, conversations per ticket, recall of earlier ticket conversations.

## Third-party tools
lingua (language detection), Claude for translation and QA; Anthropic Claude (`claude-sonnet-5-5`), FastAPI dashboard, Playwright, Piper TTS + ffmpeg (demo video).

## Results
- Live with Claude: repeat tickets 5.8 s with Meko vs 6.5 s without; tokens −54%
- 75% solved by reuse, 100% correct, escalations 3 → 0
- Language detected correctly on 40/40 tickets

Logs for every live run are in `docs/live/`. The dashboard and tests also run fully offline on a local Meko stand-in.

## Run it
```bash
pip install -r requirements.txt && cp .env.example .env   # add MEKO_API_KEY, ANTHROPIC_API_KEY
uvicorn dejafix.server:app --port 8000                      # or: python -m dejafix.headless
```

## Known limits
Synthetic ticket set (40 tickets, 6 languages).
