"""Run the full Déjà Fix demo without the UI.

  python -m dejafix.headless            # with Meko (local stand-in or cloud)
  python -m dejafix.headless --baseline # also run the same tickets with memory disabled
"""
import json
import sys
import tempfile

from mekokit import Settings

import time as _time

from .app import build


def run(app):
    app.reset(); app.tracer.reset()
    for step in ("load_docs", "first_half", "review", "second_half"):
        if step == "second_half" and app.meko.mode == "cloud":
            _time.sleep(15)  # hosted Meko's search index lag: let the last learnings become searchable
        out = app.run(step)
        print(f"{step}: {out if out else 'ok'}", flush=True)
    return {m["label"]: m["values"] for m in app.metrics() if "label" in m}


if __name__ == "__main__":
    app = build()
    print("meko:", app.meko.mode, "| llm:", app.llm.label)
    res = run(app)
    print(json.dumps(res, indent=1))
    print([m["note"] for m in app.metrics() if "note" in m][0])
    if "--baseline" in sys.argv:
        s = Settings(); s.data_dir = tempfile.mkdtemp(); s.meko_mode = "local"
        base = build(s, use_memory=False)
        print("\nBASELINE (no shared memory):")
        print(json.dumps(run(base), indent=1))
