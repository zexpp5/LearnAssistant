"""Identify already saved works within one verified platform account."""
import hashlib
import re
from datetime import date, datetime, timedelta, timezone
import unicodedata


def day_of(label):
    label = (label or "").strip().removeprefix("发布于").removeprefix("编辑于").strip()
    if re.search("直播|预约|开播",label):
        return ""
    now = datetime.now(timezone(timedelta(hours=8)))
    for days, word in enumerate(("今天", "昨天", "前天")):
        if label.startswith(word):
            return (now - timedelta(days=days)).date().isoformat()
    if label == "刚刚":
        return now.date().isoformat()
    ago = re.match(r"^(\d+)\s*(天|小时|分钟)前", label)
    if ago:
        unit = {"天": "days", "小时": "hours", "分钟": "minutes"}[ago[2]]
        return (now - timedelta(**{unit: int(ago[1])})).date().isoformat()
    match = re.match(r"^(?:(20\d\d)[./年-])?(\d\d?)[./月-](\d\d?)日?(?:\s|$)", label)
    if match:
        try:
            date = now.date().replace(year=int(match[1] or now.year), month=int(match[2]), day=int(match[3]))
            if not match[1] and date > now.date():
                date = date.replace(year=date.year - 1)
            return date.isoformat()
        except ValueError:
            pass
    return ""


class History:
    def __init__(self, job):
        known = job.get("known_works", [])
        self.cards = {(w["title"], w["day"]) for w in known if w["title"] and w["day"]}
        # Keyword results show no date on most cards, but they do show the author.
        self.authored = {(w["title"], w["author"]) for w in known if w["title"] and w.get("author")}
        self.bodies = {(w["title"], w["body_hash"], w["day"]) for w in known}
        self.skipped = 0

    def card(self, title, published, author=""):
        if (title, day_of(published)) in self.cards or (author and (title, author) in self.authored):
            self.skipped += 1
            return True
        return False

    def work(self, title, body, published=""):
        checksum = hashlib.sha256(body.strip().encode()).hexdigest()
        day = day_of(published)
        if (title, checksum, day) in self.bodies or (title, checksum, "") in self.bodies or (
                not day and any(t == title and h == checksum for t, h, _ in self.bodies)):
            self.skipped += 1
            return True
        return False

    def exhausted(self):
        """Many known works in a row: the rest of the list is old news as well."""
        return self.skipped >= 150

    def result(self, items):
        return {"status": "done", "detail": f"本次新增 {len(items)} 篇，跳过已采作品 {self.skipped} 次"}


def related(name, query):
    normalize = lambda value: " ".join(unicodedata.normalize("NFKC", value).lower().split())
    return normalize(query) in normalize(name)


QUIET_PAGES = 3
# A new work is still gathering reactions. It is read again on later visits until then.
WATCH_DAYS = 7
WATCH_FLOOR = 50


def discover(read_page, scroll, company):
    """Read successive user-result pages, keeping verified IDs and a bounded scan."""
    found, seen = {}, set()
    unchanged = quiet = 0
    for _ in range(100):
        current = read_page()
        fresh = set(current) - seen
        seen.update(current)
        before = len(found)
        found.update({uid: name for uid, name in current.items() if related(name, company) or uid == company})
        unchanged = 0 if fresh else unchanged + 1
        # Search ranks matching names first. Pages of other users mean the matches have run out.
        quiet = 0 if len(found) > before else quiet + 1
        if unchanged >= 2 or quiet >= QUIET_PAGES or len(found) >= 300:
            break
        scroll()
    return [{"author_id": uid, "author": name} for uid, name in list(found.items())[:300]]


class Screening:
    def __init__(self, job):
        self.cutoff = job["cutoff"]
        self.today = job["today"]
        self.platform = job["platform"]
        self.limit = job["limit_n"]
        self.cards = {}
        self.outside = 0

    def recent(self, day):
        return self.cutoff <= day <= self.today

    def observe(self, title, day, likes):
        if self.recent(day) and likes is not None:
            self.cards[(title, day)] = likes

    def finish(self, items, result):
        from statistics import median
        from heat import heat
        reviewed = []
        eligible = []
        undated = 0
        for item in items:
            day = day_of(item.get("published"))
            if not day:
                undated += 1
                continue
            if not self.recent(day):
                self.outside += 1
                continue
            self.observe(item["title"], day, item.get("likes"))
            checksum = hashlib.sha256(item["body"].strip().encode()).hexdigest()
            reviewed.append(dict(title=item["title"], day=day, body_hash=checksum, likes=item.get("likes")))
            eligible.append((item,checksum))
        sample = list(self.cards.values())[:200]
        relative = max(100, 3 * median(sample)) if len(sample) >= 5 else float("inf")
        absolute = 1000 if self.platform == "xhs" else 10000
        hot = [(item,checksum) for item,checksum in eligible if (heat(item) or 0) >= absolute or (item.get("likes") or 0) >= relative]
        hot.sort(key=lambda pair: heat(pair[0]) or 0, reverse=True)
        overflow = {checksum for _,checksum in hot[self.limit:]}
        # A new work that already does as well as usual is kept, so later visits can see it climb.
        young = (date.fromisoformat(self.today) - timedelta(days=WATCH_DAYS - 1)).isoformat()
        usual = median(sample) if len(sample) >= 5 else None
        watch = [(item,checksum) for item,checksum in eligible if (item,checksum) not in hot and usual is not None and
                 day_of(item.get("published")) >= young and (item.get("likes") or 0) >= max(WATCH_FLOOR, usual)]
        watch.sort(key=lambda pair: pair[0].get("likes") or 0, reverse=True)
        kept = hot[:self.limit]
        watch = watch[:self.limit - len(kept)]
        items[:] = [item for item,_ in kept + watch]
        result["reviewed"] = [w for w in reviewed if w["body_hash"] not in overflow]
        result["likes_sample"] = sample
        counts = f"近90天核对 {len(eligible)} 篇详情，达标 {len(hot)} 篇，保留 {len(kept)} 篇"
        if watch:
            counts += f"，另留 {len(watch)} 篇新作观察涨势"
        if undated:
            counts += f"，另有 {undated} 篇日期不明"
        if self.outside:
            counts += f"，跳过范围外作品 {self.outside} 次"
        result["detail"] = (result.get("detail","") + "。" + counts).strip("。")
