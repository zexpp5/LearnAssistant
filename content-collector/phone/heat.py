"""Keep only works that are popular enough. Used by every app on Android and iPhone."""
import re

TAG = re.compile(r"#([^\s#\[\]@，,。！!？?、]{1,40})")
NUMBER = re.compile(r"(\d[\d,]*(?:\.\d+)?)([万亿wW]?)")
SORT = ("最多点赞", "点赞最多")
OPEN_SORT = {"xhs": ("筛选", "全部"), "douyin": ("筛选",), "kuaishou": ("筛选",)}
CLOSE_SORT = ("收起", "完成", "确定")
# Any of these means the sort panel still covers the results.
PANEL = ("最新发布", "综合排序", "最多评论", "最多收藏", "排序依据", "发布时间")
# The publish-time choices of the same panel, by days.
TIME = {1: ("一天内", "1天内", "24小时内"), 7: ("一周内", "7天内", "近一周"), 180: ("半年内", "近半年", "6个月内")}


def number(text):
    match = NUMBER.fullmatch((text or "").strip())
    if not match:
        return None
    return round(float(match[1].replace(",", "")) * {"": 1, "万": 10**4, "w": 10**4, "W": 10**4, "亿": 10**8}[match[2]])


def heat(item):
    """Likes plus saves, None when neither could be read."""
    read = [item[k] for k in ("likes", "saves") if item.get(k) is not None]
    return sum(read) if read else None


class Finder:
    """Decides which works of a search are worth opening and keeping."""
    SAMPLES = 5
    COLD = 12

    def __init__(self, job):
        self.least = job.get("min_heat") or 0
        self.on = self.least > 0 and job["kind"] == "topic"
        self.limit = job["limit_n"]
        self.sample = self.SAMPLES if job.get("expand") else 0
        self.sorted = False
        self.scanned = 0
        self.best = 0
        self.cold = 0
        self.sampled = 0
        self.tags = []
        # Only works published on or after this day, when the job asks for recent ones.
        self.within = job.get("within") or 0
        self.since = job.get("since") or ""
        self.dated = False
        self.old = 0

    @property
    def arrange(self):
        """Whether the result page should be switched to most liked or to a publish time."""
        return self.on or bool(self.since)

    def too_old(self, published):
        from history import day_of
        day = day_of(published) if self.since else ""
        return bool(day) and day < self.since

    def budget(self, usual):
        # Opening a work takes seconds, so the search stays bounded.
        return max(usual, 50) if self.on else usual

    def worth_opening(self, likes, published=""):
        """likes as printed on the result card, None when the card shows none."""
        if self.too_old(published):
            self.old += 1
            return False
        if not self.on:
            return True
        if likes is None or likes * 2 >= self.least:
            return True
        # Saves are only shown inside, so half the bar in likes is still opened.
        if self.sampled < self.sample:
            return True
        self.miss(likes)
        return False

    def miss(self, value):
        self.scanned += 1
        self.cold += 1
        self.best = max(self.best, value or 0)

    def keep(self, item):
        if self.too_old(item.get("published")):
            self.old += 1
            return False
        if not self.on:
            return True
        value = heat(item)
        if value is not None and value >= self.least:
            self.scanned += 1
            self.cold = 0
            self.best = max(self.best, value)
            return True
        self.miss(value)
        if self.sample:
            self.sampled += 1
            self.learn(item.get("title", "") + " " + item.get("body", ""))
        return False

    def learn(self, text):
        # Hashtags of ordinary works still name similar keywords.
        for tag in set(TAG.findall(text)):
            if len(self.tags) < 200:
                self.tags.append(tag)

    def finished(self):
        """Sorted by likes, the rest can only be colder. Otherwise stop after a long cold stretch."""
        if not self.on:
            return False
        return self.sorted and self.cold >= self.COLD or self.cold >= max(40, self.limit * 2)

    def result(self, items, known=0):
        order = "" if self.sorted else "（没能切到“最多点赞”，按默认顺序翻）"
        if items:
            detail = f"翻了 {self.scanned} 篇，留下 {len(items)} 篇够热的{order}"
        else:
            detail = f"翻了 {self.scanned} 篇，最高 {self.best}，没有达到 {self.least}（点赞+收藏）的{order}"
        if self.within and not self.dated:
            detail += "（没能切到发布时间，按日期筛）"
        if self.old:
            detail += f"，{self.old} 篇发布太早没留"
        if known:
            detail += f"，跳过以前采过的 {known} 篇"
        return {"status": "done", "detail": detail, "tags": self.tags}


def pick_time_android(phone, finder):
    if finder is None or not finder.within:
        return
    option = next((n for n in phone.page() if n.text in TIME.get(finder.within, ())), None)
    if option is not None:
        phone.tap(option)
        finder.dated = True


def most_liked_android(phone, platform, ready, reopen, finder=None):
    """Switch the result page to most liked, and to the publish time the job asks for. Puts the page back when the control is not there."""
    height = phone.size[1]
    for name in OPEN_SORT[platform]:
        opener = next((n for n in phone.page() if n.text == name and n.box[1] < height * .25), None)
        if opener is None:
            continue
        phone.tap(opener)
        option = next((n for n in phone.page() if n.text in SORT), None)
        if option is None:
            continue
        phone.tap(option)
        pick_time_android(phone, finder)
        covered = lambda: any(n.text in PANEL for n in phone.page())
        close = next((n for n in phone.page() if n.text in CLOSE_SORT), None)
        if covered():
            phone.tap(close) if close is not None else phone.back()
        if not covered() and ready():
            return True
        reopen()
        return False
    if not ready() or any(n.text in PANEL for n in phone.page()):
        phone.back()
        if not ready():
            reopen()
    return False


def most_liked_ios(phone, platform, page, ready, reopen, finder=None):
    """Returns the page to go on with and whether it is sorted by likes."""
    from ios_device import bounds, named, visible

    def option_of(root):
        return next((e for e in visible(root) if e.get("label") in SORT), None)

    for name in OPEN_SORT[platform]:
        opener = named(page, name, "Button")
        if opener is None or bounds(opener)[1] > phone.h * .25:
            continue
        phone.tap(opener)
        page = phone.page()
        option = option_of(page)
        if option is None:
            continue
        phone.tap(option)
        page = phone.page()
        if finder is not None and finder.within:
            when = next((e for e in visible(page) if e.get("label") in TIME.get(finder.within, ())), None)
            if when is not None:
                phone.tap(when)
                finder.dated = True
                page = phone.page()
        covered = lambda root: any(e.get("label") in PANEL for e in visible(root))
        if covered(page):
            close = next((e for e in visible(page, "Button") if e.get("label") in CLOSE_SORT), None)
            phone.tap(close if close is not None else opener)
            page = phone.page()
        if not covered(page) and ready(page):
            return page, True
        return reopen(), False
    if ready(page) and not any(e.get("label") in PANEL for e in visible(page)):
        return page, False
    return reopen(), False
