"""Keep what the phone showed when a task stopped, so a failure can be read afterwards.

Saved only on this computer, under .local/evidence (ignored by git, never uploaded).
    python3 phone/evidence.py        show the last 3 failures and pack them into one zip
    python3 phone/evidence.py 5      the last 5
"""
import json
import re
import sys
import time
import zipfile
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / ".local" / "evidence"
KEEP = 30
ID = re.compile(r"小红书号\s*[:：]\s*([\w.-]+)")


def save(phone, job, detail, folder=None):
    """Page nodes, a screenshot and the task. Any failure here is ignored: evidence must never break collection."""
    if folder is None and "unittest" in sys.modules:
        return None
    root = Path(folder or FOLDER)
    try:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = root / (stamp + "-" + re.sub(r"[^\w-]", "", str(job.get("id", "")))[:12])
        target.mkdir(parents=True, exist_ok=True)
        info = {"time": stamp, "detail": detail,
                "job": {k: job.get(k) for k in ("id", "kind", "platform", "query", "author_id", "limit_n")}}
        (target / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf8")
        try:
            xml = phone.raw_page()
            (target / "page.xml").write_text(xml, encoding="utf8")
        except Exception as exc:
            (target / "page-error.txt").write_text(type(exc).__name__ + ": " + str(exc)[:300], encoding="utf8")
        try:
            phone.screenshot_to(target / "screen.png")
        except Exception as exc:
            (target / "screen-error.txt").write_text(type(exc).__name__ + ": " + str(exc)[:300], encoding="utf8")
        for old in sorted(p for p in root.iterdir() if p.is_dir())[:-KEEP]:
            for f in old.iterdir():
                f.unlink()
            old.rmdir()
        return target
    except Exception:
        return None


def texts(xml):
    """Visible texts in screen order, top to bottom."""
    import xml.etree.ElementTree as ET
    rows = []
    for raw in ET.fromstring(xml).iter():
        text = (raw.get("text") or raw.get("content-desc") or "").strip()
        bounds = re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", raw.get("bounds", ""))
        if text and bounds:
            x, y = int(bounds[1]), int(bounds[2])
            rows.append((y, x, text.replace("\n", " ")[:80]))
    return [text for _, _, text in sorted(rows)]


def summary(folder):
    info = json.loads((folder / "info.json").read_text(encoding="utf8"))
    job = info["job"]
    lines = [f"== {info['time']}  {job.get('kind')} {job.get('platform')}  昵称「{job.get('query')}」  名单里的号 {job.get('author_id') or '（无）'}",
             "失败原因：" + str(info.get("detail"))]
    page = folder / "page.xml"
    if page.exists():
        shown = texts(page.read_text(encoding="utf8"))
        ids = sorted({m[1] for t in shown for m in ID.finditer(t)})
        lines.append("页面上的小红书号：" + ("、".join(ids) if ids else "（没有）"))
        lines.append("页面文字（前 40 条）：" + " | ".join(shown[:40]))
    else:
        lines.append("没有存到页面内容")
    lines.append("截图：" + ("有" if (folder / "screen.png").exists() else "没有"))
    return "\n".join(lines)


def main(argv):
    count = int(argv[1]) if len(argv) > 1 else 3
    folders = sorted(p for p in FOLDER.iterdir() if p.is_dir())[-count:] if FOLDER.exists() else []
    if not folders:
        print("还没有失败证据（" + str(FOLDER) + " 是空的）。新代码跑过、再出现失败后才会有。")
        return 0
    for folder in folders:
        print(summary(folder))
        print()
    pack = FOLDER / ("最近" + str(len(folders)) + "次失败证据-" + time.strftime("%Y%m%d-%H%M%S") + ".zip")
    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
        for folder in folders:
            for f in folder.iterdir():
                z.write(f, folder.name + "/" + f.name)
    print("已打包：" + str(pack))
    print("上面的文字可以直接贴给开发；截图在压缩包里，含其他用户的公开昵称，只发给开发，不要外传。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
