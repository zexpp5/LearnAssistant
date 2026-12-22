"""Keep what the screen held when a field could not be read, so the selector can be fixed from the real page."""
import json
import sys
import time
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "data" / "page-dumps"
# A few examples of each kind are enough to see the page's structure.
PER_REASON = 4


def save(reason, nodes, size, **notes):
    """Never the comment section: callers pass only the note's own part of the screen."""
    if "unittest" in sys.modules:
        return
    try:
        FOLDER.mkdir(parents=True, exist_ok=True)
        if len(list(FOLDER.glob(reason + "-*.json"))) >= PER_REASON:
            return
        rows = [[n.role, n.rid, n.text[:120], list(n.box)] for n in nodes if n.text or n.rid]
        (FOLDER / f"{reason}-{int(time.time() * 1000)}.json").write_text(
            json.dumps(dict(reason=reason, size=list(size), **notes, nodes=rows), ensure_ascii=False, indent=1), encoding="utf8")
    except Exception:
        pass
