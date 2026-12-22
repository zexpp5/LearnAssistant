"""Collect published captions in the iPhone Douyin app."""
import re
import time

from device import Blocked
from history import History, discover
from heat import Finder, most_liked_ios
from media import Fans, ios_entries
from ios_device import DOUYIN, bounds, named, visible

SEARCH = "aweme.search.search_bar.input"
VIDEO = "aweme.search.result.card.video"
FOLD = re.compile(r"(?:[…\.]{2,}|…)(?:\s*展开(?:全文)?)?$|\s*展开(?:全文)?$")
DATE = re.compile(r"(?:20\d\d年)?\d{1,2}月\d{1,2}日|(?:20\d\d-)?\d{1,2}-\d{1,2}|\d+(?:分钟|小时|天)前|刚刚|昨天|前天|今天")


def verified_body(preview, full):
    full = full.strip()
    prefix = FOLD.sub("", preview.strip()).rstrip()
    if not prefix or not full or len(full) > 10000 or FOLD.search(full):
        return None
    if not full.startswith(prefix):
        return None
    return full


def video_cards(page):
    rows = []
    for card in visible(page):
        if card.get("name") != VIDEO:
            continue
        buttons = [b for b in visible(card, "Button") if b.get("label")]
        if len(buttons) < 2:
            continue
        cover = buttons[0]
        author = next((b.get("label") for b in buttons[1:]
                       if not re.search(r"点赞[,，]|未点赞|已点赞", b.get("label", ""))
                       and bounds(b)[1] >= bounds(cover)[1]+bounds(cover)[3]), None)
        if author:
            rows.append((cover, cover.get("label"), author))
    return rows


def wait_page(phone, predicate, error):
    for _ in range(7):
        page = phone.page()
        if predicate(page):
            return page
        time.sleep(.45)
    raise Blocked(error)


def open_search(phone, term, tab):
    phone.activate(DOUYIN)
    page = phone.page()
    home = "aweme.feed.top_bar.search_entry"
    if named(page, home) is None and named(page, SEARCH) is None:
        phone.session("/wda/apps/terminate", {"bundleId": DOUYIN})
        phone.session("/wda/apps/activate", {"bundleId": DOUYIN})
        page = wait_page(phone, lambda r: named(r, home) is not None, "未找到抖音首页搜索入口")
    entry = named(page, home)
    if entry is not None:
        phone.tap(entry)
    else:
        phone.tap(named(page, SEARCH))
    page = wait_page(phone, lambda r: named(r, SEARCH) is not None, "抖音搜索框未出现")
    phone.enter(term, clear=named(page, "清除文本") is not None)
    page = wait_page(phone, lambda r: any(f.get("value") == term for f in visible(r, "SearchField")),
                     "抖音搜索框文字与任务不符")
    submit = named(page, "搜索", "Button")
    if submit is None:
        raise Blocked("缺少抖音搜索提交按钮")
    phone.tap(submit)
    selector = "aweme.search.result.tab." + tab
    page = wait_page(phone, lambda r: named(r, selector) is not None, "抖音搜索结果未加载")
    phone.tap(named(page, selector))
    return wait_page(phone, lambda r: any(e.get("name")==selector and e.get("label","").startswith("已选中")
                                         for e in visible(r)), "抖音未切换至目标结果页")

PROFILE_CARD = re.compile(r"^(?:置顶[,，]\s*)?(?:视频|图文)[,，]\s*(.+?)\s+([\d,.]+[万亿wW]?)\s*人点赞\s*[,，]?\s*$", re.S)
PROFILE_PREFIX = re.compile(r"^(?:置顶[,，]\s*)?(?:视频|图文)[,，]")


def profile_identity(page):
    buttons = visible(page, "Button")
    ids = {m[1] for b in buttons if (m := re.fullmatch(r"抖音号[：:]\s*([\w.-]+)", b.get("label", "")))}
    names = {m[1] for b in buttons if (m := re.fullmatch(r"(.+)[,，]头像", b.get("label", "")))}
    if len(ids) == len(names) == 1:
        name = next(iter(names))
        if any(b.get("label") == name for b in buttons):
            return next(iter(ids)), name
    return None


def back(phone, page):
    for name in ("返回", "返回。按钮"):
        button = named(page, name, "Button")
        if button is not None:
            phone.tap(button)
            return
    raise Blocked("抖音返回按钮不可用")


def find_author(phone, page, key, whole_page=False, checked=None):
    # checked remembers cells already opened on earlier pages of a long user list.
    rows = lambda r: [e for e in visible(r) if e.get("name") == "so-design-user-cell"]
    page = wait_page(phone, rows, "抖音没有可核实的用户结果")
    candidates = {}
    for index in range(len(rows(page)) if whole_page else min(5, len(rows(page)))):
        current = rows(page)
        if index >= len(current):
            break
        shown = current[index].get("label") or ""
        if checked is not None and shown and shown in checked:
            if checked[shown]:
                candidates.update([checked[shown]])
            continue
        x,y,w,h = bounds(current[index])
        phone.gesture(x+min(h//2,w//4), y+h//2)
        profile = phone.page()
        identity = profile_identity(profile)
        if checked is not None and shown:
            checked[shown] = identity
        if identity:
            uid, author = identity
            candidates[uid] = author
            if key and uid == key:
                return profile, author, []
        back(phone, profile)
        page = wait_page(phone, rows, "未能返回抖音用户列表")
    if key or (not candidates and not whole_page):
        raise Blocked("没有找到能核实抖音号的目标主页")
    return page, None, [dict(author_id=k, author=v) for k,v in candidates.items()]


def metric(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([万亿wW]?)", value.replace(",", ""))
    if match:
        return round(float(match[1]) * {"":1,"万":10000,"亿":100000000,"w":10000,"W":10000}[match[2]])
    return None


def full_label(phone, element):
    # XCTest clips XML attributes at 512 characters. Read longer labels directly
    # and accept duplicates only when they resolve to the same full string.
    label = element.get("label", "")
    if len(label.encode("utf-16-le")) // 2 < 500:
        return label
    import json
    phone.guard()
    predicate = "type == %s AND label BEGINSWITH %s" % (json.dumps(element.tag), json.dumps(label[:120], ensure_ascii=False))
    refs = phone.session("/elements", {"using":"predicate string","value":predicate})
    if not refs or len(refs) > 6:
        return ""
    labels = set()
    for ref in refs:
        eid = ref.get("ELEMENT") or ref["element-6066-11e4-a52e-4f735466cecf"]
        value = phone.session("/element/"+eid+"/attribute/label")
        if value and value.startswith(label):
            labels.add(value)
    return labels.pop() if len(labels) == 1 else ""


def profile_cards(phone, page, author):
    results = []
    for card in visible(page, "Other"):
        if not PROFILE_PREFIX.match(card.get("label", "")):
            continue
        parsed = PROFILE_CARD.fullmatch(full_label(phone, card))
        if parsed:
            body = verified_body(parsed[1], parsed[1])
            if body:
                results.append((card, body, author, metric(parsed[2])))
    return results


def topic_cards(phone, page):
    results = []
    for card in visible(page):
        if card.get("name") != VIDEO:
            continue
        rows = video_cards(card)
        if not rows:
            continue
        cover, preview, author = rows[0]
        texts = [e for e in visible(card,"Other") if e.get("label") == preview]
        if not texts:
            continue
        body = verified_body(full_label(phone, cover), full_label(phone, texts[0]))
        if body:
            likes = next((m[1] for e in visible(card,"Button") if
                          (m := re.match(r"^([\d.,]+[万亿wW]?)点赞[,，]", e.get("label","")))), "")
            results.append((cover, body, author, metric(likes)))
    return results


def collect_douyin(phone, job, items):
    key = job["author_id"]
    author_task = job["kind"] == "author"
    page = open_search(phone, key or job["query"], "user" if author_task else "video")
    author = None
    if job.get("company") and not key:
        checked={}
        def read_users():
            found=find_author(phone,phone.page(),"",whole_page=True,checked=checked)[2]
            return {c["author_id"]:c["author"] for c in found}
        matches=discover(read_users,phone.scroll,job["company"])
        return {"status":"select_author","candidates":matches} if matches else {"status":"done","detail":"没有找到匹配的账号"}
    author_fans = None
    if author_task:
        page, author, candidates = find_author(phone, page, key)
        if candidates:
            return {"status":"select_author", "candidates":candidates}
        author_fans = Fans().read(ios_entries(page))
    finder = Finder(job)
    on_videos = lambda r: any(e.get("name") == "aweme.search.result.tab.video" and
                              e.get("label","").startswith("已选中") for e in visible(r))
    if finder.arrange:
        page, finder.sorted = most_liked_ios(phone, "douyin", page, lambda r: on_videos(r) and bool(video_cards(r)),
                                             lambda: open_search(phone, job["query"], "video"), finder)
    history=History(job)
    seen = set()
    stale = 0
    for _ in range(finder.budget(job["limit_n"]*2+5)*(2 if finder.on else 1)):
        if finder.finished() or history.exhausted():
            break
        if author:
            rows = profile_cards(phone, page, author)
        else:
            rows = topic_cards(phone, page)
        chosen = next(((card,body,writer,likes) for card,body,writer,likes in rows
                       if (body,writer) not in seen and
                       90 < bounds(card)[1]+bounds(card)[3]//2 < phone.h*.94), None)
        if chosen is not None:
            from ios_overlay import enrich
            card, body, writer, likes = chosen
            seen.add((body,writer))
            if history.work(body.splitlines()[0][:100],body):
                continue
            # The card already shows the full text and the likes, so cold ones are never opened.
            if finder.on and likes is not None and likes * 2 < finder.least:
                finder.miss(likes)
                if finder.sample:
                    finder.learn(body)
                stale = 0
                continue
            item = dict(platform="douyin", title=body.splitlines()[0][:100], body=body,
                        body_complete=True, author=writer, author_id=key, likes=likes,
                        saves=None, comments=None, shares=None, url="", published="", captured=int(time.time()), fans=author_fans)
            # Keep a certain one before the toolbar is read, so a failure there does not lose it.
            # With a publish time asked for, the date comes from the toolbar, so nothing is certain before it.
            certain = not finder.since and (not finder.on or likes is not None and likes >= finder.least)
            if certain:
                items.append(item)
            item["comments"], item["saves"], item["shares"], item["published"] = enrich(phone, card, writer, body, likes)
            if finder.keep(item) and not certain:
                items.append(item)
            if len(items) >= job["limit_n"]:
                break
            stale = 0
        else:
            stale += 1
            if stale >= 5:
                break
            if stale == 1:
                time.sleep(.5)
            else:
                phone.scroll()
        page = phone.page()
        if author:
            # The profile header scrolls away, but its selected Works tab remains.
            if not any("已选中, 作品," in e.get("label","") for e in visible(page, "Button")):
                raise Blocked("抖音已离开已核实的账号作品页")
        elif not on_videos(page):
            raise Blocked("抖音已离开视频搜索结果")
    if finder.on and (items or finder.scanned):
        return finder.result(items,history.skipped)
    if history.skipped:
        return history.result(items)
    if not items:
        raise Blocked("未读到可核实全文的抖音作品")
    return {"status":"done","detail":f"已读取 {len(items)} 条完整作品文案"}
