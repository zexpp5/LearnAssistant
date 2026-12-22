"""Covers cut from the result card, and follower counts read from a profile. Both stay empty when unsure."""
import base64
import io
import re

from heat import number

# Small enough that thirty covers still fit in one upload.
COVER_WIDTH = 300
COVER_BYTES = 20000
FANS = re.compile(r"^(?:([\d.,]+\s*[万亿wW]?)\s*粉丝|粉丝\s*[:：]?\s*([\d.,]+\s*[万亿wW]?))$")
FAN_LABELS = ("粉丝", "粉丝数")


def count(text):
    return number((text or "").replace(" ", ""))


def fans_from(entries):
    """entries: (text, x, y, w, h) on one profile page. The count sits beside or above the word 粉丝."""
    for text, *_ in entries:
        match = FANS.match((text or "").strip())
        if match:
            value = count(match[1] or match[2])
            if value is not None:
                return value
    labels = [e for e in entries if (e[0] or "").strip() in FAN_LABELS]
    if len(labels) != 1:
        return None
    _, lx, ly, lw, lh = labels[0]
    cx, cy = lx + lw / 2, ly + lh / 2
    near = []
    for text, x, y, w, h in entries:
        value = count(text)
        if value is None or (x, y) == (lx, ly):
            continue
        ex, ey = x + w / 2, y + h / 2
        above = abs(ex - cx) < max(lw, w) and 0 < cy - ey < lh * 3
        left = abs(ey - cy) < lh and 0 < cx - ex < lw * 4
        if above or left:
            near.append((abs(ex - cx) + abs(ey - cy), value))
    return min(near)[1] if near else None


def android_entries(nodes):
    return [(n.text, *n.box) for n in nodes if n.text]


def ios_entries(root):
    from ios_device import bounds, visible
    return [(e.get("label") or e.get("value") or "", *bounds(e)) for e in visible(root) if e.get("label") or e.get("value")]


def cut(image, box, text_top=None):
    """The picture part of a card: from its top down to where its text starts."""
    x, y, w, h = box
    bottom = text_top if text_top and y + h * .4 < text_top <= y + h else y + int(h * .75)
    # A cover is about as tall as it is wide; a flat strip is a line of text, not a picture.
    if w < 60 or bottom - y < 60 or bottom - y < w * .5:
        return None
    picture = image.crop((x, y, x + w, bottom)).convert("RGB")
    if picture.width > COVER_WIDTH:
        picture = picture.resize((COVER_WIDTH, round(picture.height * COVER_WIDTH / picture.width)))
    for quality in (60, 45, 30):
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=quality, optimize=True)
        if out.tell() <= COVER_BYTES:
            return base64.b64encode(out.getvalue()).decode()
    return None


def card_picture(card, screen_width):
    """The box of the whole card and where its text starts.
    On Xiaohongshu the card found may be just its title line; the picture is in the card around it,
    the nearest parent one column wide that reaches well above the title. None when there is no such card."""
    x, y, w, h = card.box
    if card.role != "TextView":
        texts = [n.box[1] for n in card.descendants() if n.text and n.box[1] > y + h * .4]
        return card.box, min(texts) if texts else None
    node = card.parent
    while node:
        ax, ay, aw, ah = node.box
        if aw <= screen_width * .6 and ax <= x and ax + aw >= x + w and ay < y - max(h, 60):
            return node.box, y
        node = node.parent
    return None, None


def android_cover(phone, card):
    """Cut before opening the card. Any trouble leaves the work without a cover."""
    try:
        box, text_top = card_picture(card, phone.size[0])
        return cut(phone.d.screenshot(), box, text_top) if box else None
    except Exception:
        return None


def ios_cover(phone, cell):
    try:
        from ios_device import bounds
        x, y, w, h = bounds(cell)
        texts = [bounds(e)[1] for e in cell.iter() if e is not cell and e.tag.endswith("StaticText") and bounds(e)[1] > y + h * .4]
        image = phone.screenshot()
        # Screenshots are in pixels, the page in points.
        scale = image.width / phone.w
        box = tuple(round(v * scale) for v in (x, y, w, h))
        return cut(image, box, round(min(texts) * scale) if texts else None)
    except Exception:
        return None


class Fans:
    """Reads an author's followers from the profile once per job, a few authors at most."""
    VISITS = 15

    def __init__(self):
        self.known = {}
        self.profiles = {}
        self.visits = 0

    def read(self, entries):
        try:
            return fans_from(entries)
        except Exception:
            return None
