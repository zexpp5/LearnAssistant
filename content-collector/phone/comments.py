"""Read the top comments under a Xiaohongshu note: only the words and their like counts, never who wrote them."""
import re

# A first try: enough to see what readers ask, without making each note slow. Tune after real runs.
COMMENT_LIMIT = 20
SCROLLS = 6
HEADER = re.compile(r"^共\s*[\d,.]+[万wW]?\s*条评论$")
# The line under a comment: when, optionally where, optionally the reply button.
META = re.compile(r"^(?:20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}|昨天(?:\s*\d{1,2}:\d{2})?|前天|今天(?:\s*\d{1,2}:\d{2})?|刚刚|\d+\s*(?:分钟|小时|天)前)"
                  r"(?:\s*[一-龥]{2,8})?(?:\s*回复)?$")
# Some versions put the date at the end of the comment itself.
TAIL = re.compile(r"\s+(?:20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}|昨天|前天|\d+\s*(?:分钟|小时|天)前)(?:\s*[一-龥]{2,8})?(?:\s*回复)?$")
END = ("到底了", "没有更多评论", "暂无评论", "还没有评论", "这是一片荒地")
NOT_COMMENT = {"作者", "置顶评论", "回复", "赞", "说点什么...", "说点什么…", "说点什么", "展开", "收起"}
LIKES = re.compile(r"^(?:赞|[\d,.]+[万wW]?)$")
# The note's own date line sits between the text and the comments: "11-30广东", "编辑于 3天前 上海", "昨天 15:00重庆".
NOTE_DATE = re.compile(r"^(?:发布于|编辑于)?\s*((?:20\d{2}-)?\d{1,2}-\d{1,2}|今天|昨天|前天|刚刚|\d+\s*(?:天|小时|分钟)前)"
                       r"\s*(\d{1,2}:\d{2})?\s*([一-龥]{2,8})?"
                       # The author's own disclaimer can follow on the same line.
                       r"(?:\s+.{0,40}声明)?$")


# On Android the date and IP region can occupy one accessibility label without a space.
# Only accept this compact form in the note footer, aligned with the "不喜欢" button.
FOOTER_DATE = re.compile(r"^(?:发布于|编辑于)?\s*((?:(?:20\d{2}-)?\d{1,2}-\d{1,2}|今天|昨天|前天|刚刚|\d+\s*(?:天|小时|分钟)前)"
                         r"(?:\s+\d{1,2}:\d{2})?)\s*([一-龥]{2,8})?(?:\s+(?:已声明原创|[^\n]*信息来自作者自主声明))?$")


def footer_nodes(nodes):
    button = next((n for n in nodes if n.text == "不喜欢"), None)
    if not button:
        return []
    mid = button.center[1]
    return [n for n in nodes if n is not button and n.box[0] < button.box[0]
            and n.box[1] <= mid < n.box[1] + n.box[3] and n.text]


def note_date(nodes, skip=(), *, footer_only=False):
    """When the open note was published, as printed under its text. Comment dates below the header are not it."""
    header = next((n for n in nodes if HEADER.match(n.text)), None)
    for n in footer_nodes(nodes):
        if re.search("直播|预约|开播",n.text) or n.text in skip or (header and n.box[1] >= header.box[1]):
            continue
        match = FOOTER_DATE.fullmatch(n.text)
        if match and "回复" not in n.text:
            return " ".join(part for part in match.groups() if part)
    if footer_only:
        return ""
    for n in nodes:
        if re.search("回复|直播|预约|开播",n.text):
            continue
        match = NOTE_DATE.match(n.text)
        if match and n.text not in skip and (not header or n.box[1] < header.box[1]):
            # Spaced apart, whatever the app printed: the date readers downstream expect "11-30 广东".
            return " ".join(part for part in match.groups() if part)
    return ""


def count(text):
    if text == "赞":
        return 0
    value = text.replace(",", "")
    factor = 10000 if value[-1] in "万wW" else 1
    try:
        return round(float(value.rstrip("万wW")) * factor)
    except ValueError:
        return None


def rows(nodes, size, skip=()):
    """Top-level comments visible on one screen, in screen order: [{text, likes}]."""
    w, h = size
    header = next((n for n in nodes if HEADER.match(n.text)), None)
    top = header.box[1] + header.box[3] if header else 0
    texts = [n for n in nodes if n.role == "TextView" and n.text and n.box[1] >= top and n.box[0] < w * .6]
    found = []
    for meta in texts:
        if not META.match(meta.text) and not TAIL.search(meta.text):
            continue
        if META.match(meta.text):
            # The comment is the nearest line above the date, starting at the same place.
            # A picture in the comment sits between the two, so the words can be further up;
            # then the line must have the commenter's name right above it, or it is the name itself.
            above = [n for n in texts if n is not meta and abs(n.box[0] - meta.box[0]) <= 12
                     and 0 <= meta.box[1] - (n.box[1] + n.box[3]) < h * .35 and not META.match(n.text)]
            if not above:
                continue
            line = max(above, key=lambda n: n.box[1])
            if meta.box[1] - (line.box[1] + line.box[3]) >= h * .05 and not any(
                    n is not line and abs(n.box[0] - line.box[0]) <= 12
                    and 0 <= line.box[1] - (n.box[1] + n.box[3]) < h * .02 for n in texts):
                continue
            text, low, high = line.text, line.box[1], meta.box[1] + meta.box[3]
        else:
            line = meta
            text, low, high = TAIL.sub("", meta.text).strip(), meta.box[1], meta.box[1] + meta.box[3]
        if not text or text in NOT_COMMENT or text in skip or META.match(text) or HEADER.match(text):
            continue
        likes = next((count(n.text) for n in nodes if LIKES.match(n.text) and n.box[0] > w * .75
                      and low - h * .04 <= n.box[1] + n.box[3] // 2 <= high + h * .01), None)
        # The note's author can comment too, often a pinned advert: keep it, but say whose it is.
        own = any(n.text == "作者" and n.box[0] > line.box[0] and line.box[1] - h * .04 <= n.box[1] + n.box[3] // 2 <= line.box[1]
                  for n in nodes)
        found.append((line.box[0], line.box[1], text, likes, own))
    if not found:
        return []
    # Replies sit further right than the comments they answer.
    left = min(one[0] for one in found)
    return [dict(text=text[:500], likes=likes, **({"author": True} if own else {}))
            for x, _, text, likes, own in sorted(found, key=lambda one: one[1]) if x - left <= 12]


def read(phone, skip=(), limit=COMMENT_LIMIT, note=None):
    """Scroll down the open note and gather its top comments. Leaves the phone on the same note.
    note, when given, receives the note's publication date seen on the way down."""
    taken, seen, quiet, started = [], set(), 0, False
    for _ in range(SCROLLS + 1):
        nodes = phone.page()
        if note is not None and not started and not note.get("published"):
            note["published"] = note_date(nodes, skip)
            header = next((n for n in nodes if HEADER.match(n.text)), None)
            if header and not note["published"]:
                # What stood above the comments, to see why no date was recognised.
                note["above"] = [n for n in nodes if n.box[1] < header.box[1]]
        # Above the comment header, a date line belongs to the note itself.
        started = started or any(HEADER.match(n.text) for n in nodes)
        if not started:
            if any(any(word in n.text for word in END) and len(n.text) <= 20 for n in nodes):
                break
            phone.scroll()
            continue
        fresh = [one for one in rows(nodes, phone.size, skip) if one["text"] not in seen]
        for one in fresh:
            seen.add(one["text"])
            taken.append(one)
        if len(taken) >= limit or any(any(word in n.text for word in END) and len(n.text) <= 20 for n in nodes):
            break
        quiet = 0 if fresh else quiet + 1
        if quiet >= 2:
            break
        phone.scroll()
    return taken[:limit]
