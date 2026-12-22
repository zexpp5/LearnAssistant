"""Collect public works and verified creator profiles in the iPhone Kuaishou app."""
import json
import re
import time
import urllib.error

from device import Blocked
from history import History, discover
from heat import Finder, most_liked_ios
from media import Fans, ios_entries
from ios_device import KUAISHOU, bounds, named, visible

FOLD = re.compile(r"(?:[…\.]{2,}|…)(?:\s*展开(?:全文)?)?$|\s*展开(?:全文)?$")
DATE = re.compile(
    r"^(?:(?:20\d\d[-./年])?\d{1,2}[-./月]\d{1,2}日?(?:\s+\d{1,2}:\d{2})?|"
    r"\d+\s*(?:分钟|小时|天)前|刚刚|今天|昨天|前天)"
)
EMPTY = {"暂无搜索结果", "没有找到相关结果", "暂时没有找到相关内容", "暂无相关用户", "未找到相关结果"}
FOLLOW_LABELS = {"关注", "已关注", "互相关注", "回关"}


def compact_ws(text):
    return re.sub(r"\s+", "", text or "")


def metric(value):
    if not value:
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([万亿wW]?)", value.strip().replace(",", ""))
    if not match:
        return None
    return round(float(match[1]) * {"": 1, "万": 10000, "亿": 100000000, "w": 10000, "W": 10000}[match[2]])


def verified_body(preview, full):
    full = (full or "").strip()
    if full.endswith("收起"):
        full = full[:-2].rstrip()
    prefix = FOLD.sub("", (preview or "").strip()).rstrip()
    if not prefix or not full or len(full) >= 10000 or FOLD.search(full):
        return None
    if not compact_ws(full).startswith(compact_ws(prefix)):
        return None
    return full


def parse_date(text):
    cleaned = (text or "").strip().split(" · ")[0].strip()
    match = DATE.match(cleaned)
    return match[0] if match else ""


def dismiss_system_alert(phone):
    try:
        buttons = phone.session("/wda/alert/buttons")
    except (OSError, urllib.error.URLError, KeyError):
        return False
    for label in ("不允许粘贴", "不允许"):
        if buttons and label in buttons:
            phone.session("/alert/dismiss", {"name": label})
            time.sleep(0.5)
            return True
    return False


def dismiss_popups(phone, page):
    if named(page, "开启快手时默认静音") is not None:
        cancel = named(page, "取消", "Button")
        if cancel is not None:
            phone.tap(cancel)
            return True
    if named(page, "跳过", "Button") is not None and named(page, "搜索", "Button") is None:
        phone.tap(named(page, "跳过", "Button"))
        time.sleep(0.6)
        return True
    if named(page, "扫一扫") is not None and named(page, "搜索", "Button") is None:
        phone.gesture(int(phone.w * 0.92), phone.h // 2)
        return True
    return False


def wait_page(phone, predicate, error, retries=8):
    for attempt in range(retries):
        page = phone.page()
        if dismiss_popups(phone, page):
            continue
        if predicate(page):
            return page
        if attempt in (1, 4):
            dismiss_system_alert(phone)
        time.sleep(0.45)
    raise Blocked(error)


def full_label(phone, element):
    label = element.get("label") or element.get("name") or ""
    if len(label.encode("utf-16-le")) // 2 < 500:
        return label
    phone.guard()
    predicate = "type == %s AND label BEGINSWITH %s" % (
        json.dumps(element.tag),
        json.dumps(label[:120], ensure_ascii=False),
    )
    refs = phone.session("/elements", {"using": "predicate string", "value": predicate})
    if not refs or len(refs) > 6:
        return ""
    labels = set()
    for ref in refs:
        eid = ref.get("ELEMENT") or ref["element-6066-11e4-a52e-4f735466cecf"]
        value = phone.session("/element/" + eid + "/attribute/label")
        if value and value.startswith(label):
            labels.add(value)
    return labels.pop() if len(labels) == 1 else ""


def search_input_value(page):
    for e in page.iter():
        if e.tag.endswith(("TextField", "SearchField")) and bounds(e)[1] < 140:
            val = (e.get("value") or "").strip()
            if val:
                return val
    return ""


def top_search_button(page):
    return next(
        (
            e
            for e in visible(page, "Button")
            if e.get("name") == "搜索" and bounds(e)[1] < 140 and bounds(e)[0] > 250
        ),
        None,
    )


def find_tab(page, name):
    return next(
        (
            e
            for e in visible(page, "Button")
            if name in (e.get("name"), e.get("label")) and 90 <= bounds(e)[1] <= 170
        ),
        None,
    )


def select_tab(phone, page, name):
    for attempt in range(5):
        tab = find_tab(page, name)
        if tab is not None:
            if tab.get("value") == "1":
                return page
            phone.tap(tab)
            return wait_page(
                phone,
                lambda r: (t := find_tab(r, name)) is not None and t.get("value") == "1",
                f"快手未切换至“{name}”标签",
            )
        # Scroll horizontal tab bar if target tab is off-screen.
        strip = [e for e in visible(page, "Button") if 90 <= bounds(e)[1] <= 170 and e.get("name") in ("综合", "商品", "直播", "视频", "智能", "图片", "用户", "话题")]
        if not strip or attempt == 4:
            break
        y = bounds(strip[0])[1] + bounds(strip[0])[3] // 2
        if attempt < 2:
            phone.gesture(int(phone.w * 0.85), y, (int(phone.w * 0.2), y))
        else:
            phone.gesture(int(phone.w * 0.2), y, (int(phone.w * 0.85), y))
        page = phone.page()
    raise Blocked(f"未在快手搜索结果中找到“{name}”标签")


def open_search(phone, term, tab):
    phone.activate(KUAISHOU)
    time.sleep(0.5)
    dismiss_system_alert(phone)
    page = phone.page()
    for _ in range(3):
        if dismiss_popups(phone, page):
            page = phone.page()
            continue
        break
    # Reuse search result bar if already on search results, else go from home search button.
    on_results = named(page, "search_result_input") is not None
    on_input = named(page, "search_home_input") is not None
    on_home = top_search_button(page) is not None and named(page, "侧边栏", "Button") is not None
    if not (on_results or on_input or on_home):
        phone.session("/wda/apps/terminate", {"bundleId": KUAISHOU})
        phone.session("/wda/apps/activate", {"bundleId": KUAISHOU})
        time.sleep(1.0)
        dismiss_system_alert(phone)
        page = wait_page(
            phone,
            lambda r: top_search_button(r) is not None and named(r, "侧边栏", "Button") is not None,
            "未找到快手首页搜索入口",
            retries=12,
        )
        on_home = True

    if on_results and search_input_value(page) == term and (find_tab(page, tab) is not None or find_tab(page, "综合") is not None):
        return select_tab(phone, page, tab)

    if on_results:
        clear_btn = named(page, "search universal skqingchu", "Button")
        if clear_btn is not None:
            phone.tap(clear_btn)
        else:
            phone.tap(named(page, "search_result_input"))
        page = wait_page(
            phone,
            lambda r: any(e.tag.endswith(("TextField", "SearchField")) and bounds(e)[1] < 140 for e in visible(r)),
            "快手搜索输入框未出现",
        )
    elif on_home:
        phone.tap(top_search_button(page))
        page = wait_page(
            phone,
            lambda r: any(e.tag.endswith(("TextField", "SearchField")) and bounds(e)[1] < 140 for e in visible(r)),
            "快手搜索输入框未出现",
        )

    for attempt in range(2):
        field = next(
            (e for e in visible(page) if e.tag.endswith(("TextField", "SearchField")) and bounds(e)[1] < 140),
            None,
        )
        if field is None:
            raise Blocked("快手搜索输入框不可用")
        x, y, w, h = bounds(field)
        phone.gesture(x + min(w // 3, 80), y + h // 2)
        clear_btn = named(page, "search universal skqingchu", "Button")
        if clear_btn is not None:
            phone.tap(clear_btn)
            time.sleep(0.3)
        phone.enter(term, clear=False)
        for _ in range(4):
            page = phone.page()
            if search_input_value(page) == term:
                break
            time.sleep(0.35)
        if search_input_value(page) == term:
            break
        dismiss_system_alert(phone)
        page = phone.page()
    if search_input_value(page) != term:
        raise Blocked("快手搜索框文字与任务不符")
    submit = top_search_button(page)
    if submit is None:
        raise Blocked("缺少快手搜索提交按钮")
    phone.tap(submit)
    page = wait_page(
        phone,
        lambda r: any(e.get("label") in EMPTY for e in visible(r))
        or find_tab(r, tab) is not None
        or find_tab(r, "综合") is not None,
        "快手搜索结果未加载",
        retries=10,
    )
    if any(e.get("label") in EMPTY for e in visible(page)):
        return page
    return select_tab(phone, page, tab)


def user_cells(page):
    rows = []
    for cell in visible(page, "Cell"):
        _, y, _, h = bounds(cell)
        if y < 170 or h < 60:
            continue
        if any(b.get("label") in FOLLOW_LABELS or b.get("name") in FOLLOW_LABELS for b in visible(cell, "Button")):
            rows.append(cell)
    return rows


def profile_nickname(page):
    for btn in visible(page, "Button"):
        for attr in (btn.get("name") or "", btn.get("label") or ""):
            if attr.startswith("昵称") and len(attr) > 2:
                return attr[2:].strip()
    return ""


def more_identity(page):
    ids = set()
    for e in visible(page):
        text = e.get("label") or e.get("name") or ""
        match = re.fullmatch(r"快手号[：:]\s*([\w.-]+)", text)
        if match:
            ids.add(match[1])
    if len(ids) != 1:
        return None
    uid = next(iter(ids))
    # The creator's nickname sits just above the Kuaishou ID button in the more sheet.
    names = [
        (bounds(e)[1], e.get("label", "").strip())
        for e in visible(page, "StaticText")
        if e.get("label") and bounds(e)[1] > 400 and e.get("label") not in ("分享主页", "发私信", "举报", "拉黑")
    ]
    names.sort()
    return uid, (names[0][1] if names else "")


def back_from_profile(phone, page):
    btn = named(page, "user_profile_go_back_button", "Button") or next(
        (e for e in visible(page, "Button") if e.get("label") == "返回" and bounds(e)[0] < 70 and bounds(e)[1] < 120),
        None,
    )
    if btn is None:
        raise Blocked("快手主页返回按钮不可用")
    phone.tap(btn)


def back_from_player(phone, page):
    for name in ("search universal fanhuiyy", "返回"):
        btn = next(
            (
                e
                for e in visible(page, "Button")
                if name in (e.get("name"), e.get("label")) and bounds(e)[0] < 70 and bounds(e)[1] < 120
            ),
            None,
        )
        if btn is not None:
            phone.tap(btn)
            return
    raise Blocked("快手作品返回按钮不可用")


def find_author(phone, page, key, whole_page=False, checked=None):
    # checked remembers cells already opened on earlier pages of a long user list.
    if any(e.get("label") in EMPTY for e in visible(page)):
        raise Blocked("快手没有找到匹配用户")
    page = wait_page(phone, user_cells, "快手没有可核实的用户结果")
    candidates = {}
    for index in range(len(user_cells(page)) if whole_page else min(5, len(user_cells(page)))):
        rows = user_cells(page)
        if index >= len(rows):
            break
        shown = rows[index].get("label") or ""
        if checked is not None and shown and shown in checked:
            if checked[shown]:
                candidates.update([checked[shown]])
            continue
        if checked is not None and shown:
            checked[shown] = None
        x, y, w, h = bounds(rows[index])
        # Tap nickname area to avoid opening a live stream on the avatar or tapping Follow on the right.
        phone.gesture(x + int(w * 0.45), y + h // 2)
        profile = wait_page(
            phone,
            lambda r: named(r, "更多入口", "Button") is not None or named(r, "user_profile_go_back_button", "Button") is not None,
            "未能打开快手用户主页",
            retries=8,
        )
        more = named(profile, "更多入口", "Button")
        nick = profile_nickname(profile)
        if more is None:
            back_from_profile(phone, profile)
            page = wait_page(phone, user_cells, "未能返回快手用户列表")
            continue
        phone.tap(more)
        sheet = wait_page(
            phone,
            lambda r: more_identity(r) is not None or named(r, "举报") is not None,
            "快手主页更多菜单未加载",
            retries=6,
        )
        ident = more_identity(sheet)
        # Dismiss the bottom sheet by tapping the dimmed top area.
        phone.gesture(phone.w // 2, int(phone.h * 0.22))
        profile = wait_page(phone, lambda r: named(r, "更多入口", "Button") is not None, "未能关闭快手更多菜单")
        if ident:
            uid, sheet_name = ident
            author = nick or sheet_name
            if author and (not nick or not sheet_name or nick == sheet_name):
                candidates[uid] = author
                if checked is not None and shown:
                    checked[shown] = (uid, author)
                if key and uid == key:
                    return profile, author, []
        back_from_profile(phone, profile)
        page = wait_page(phone, user_cells, "未能返回快手用户列表")
    if key or (not candidates and not whole_page):
        raise Blocked("没有找到能核实快手号的目标主页")
    return page, None, [dict(author_id=k, author=v) for k, v in candidates.items()]


def toolbar_count(page, name, prefix):
    el = next((e for e in visible(page, "Other") if e.get("name") == name), None)
    if el is None:
        return None
    label = el.get("label") or ""
    match = re.search(prefix + r"\s*([\d,.]+[万亿wW]?)", label)
    return metric(match[1]) if match else None


def play_meta(phone, page):
    user_box = next((e for e in visible(page, "Other") if e.get("name") == "USER_NAME"), None)
    if user_box is None:
        return None
    author = next(
        (
            (b.get("label") or b.get("name") or "").strip()
            for b in visible(user_box, "Button")
            if (b.get("label") or b.get("name") or "").strip() not in ("", "@")
        ),
        "",
    )
    if not author:
        return None
    published = ""
    ctime = next((e for e in visible(page, "Other") if e.get("name") == "CREATE_TIME"), None)
    if ctime is not None:
        for st in visible(ctime, "StaticText"):
            published = parse_date(st.get("label") or st.get("value") or "")
            if published:
                break
    if not published:
        for st in visible(user_box, "StaticText"):
            published = parse_date(st.get("label") or st.get("value") or "")
            if published:
                break
    cap_box = next((e for e in visible(page, "Other") if e.get("name") == "CAPTION"), None)
    caption = ""
    if cap_box is not None:
        children = [c for c in visible(cap_box) if c is not cap_box and (c.get("label") or c.get("name"))]
        target = children[0] if children else cap_box
        caption = full_label(phone, target).strip()
    return dict(
        author=author,
        caption=caption,
        cap_box=cap_box,
        published=published,
        likes=toolbar_count(page, "LIKE", "点赞"),
        comments=toolbar_count(page, "COMMENT", "评论"),
        saves=toolbar_count(page, "COLLECT", "收藏"),
        shares=toolbar_count(page, "SHARE", "分享"),
    )


def drawer_author_caption(phone, page, author):
    for cell in visible(page, "Cell"):
        has_author = any(
            (b.get("label") or b.get("name")) == author for b in visible(cell, "Button")
        )
        has_badge = any(
            (s.get("label") or s.get("value")) == "作者" for s in visible(cell, "StaticText")
        )
        if not (has_author and has_badge):
            continue
        texts = [
            e
            for e in visible(cell, "Other")
            if e.get("name") != "头像" and (e.get("label") or e.get("name"))
        ]
        if not texts:
            continue
        body = full_label(phone, texts[0]).strip()
        date = ""
        for st in visible(cell, "StaticText"):
            val = (st.get("label") or st.get("value") or "").strip()
            if val != "作者":
                date = parse_date(val)
                if date:
                    break
        return body, date
    return "", ""


def read_full_caption(phone, page, meta):
    preview = meta["caption"]
    if not preview:
        return None, ""
    if not FOLD.search(preview):
        body = verified_body(preview, preview)
        return body, ""
    cap_box = meta["cap_box"]
    if cap_box is None:
        return None, ""
    x, y, w, h = bounds(cap_box)
    # Tap the bottom-right "展开" trigger inside the folded caption box.
    phone.gesture(x + w - min(22, max(8, w // 10)), y + h - min(10, max(5, h // 4)))
    time.sleep(0.5)
    expanded = phone.page()
    close_btn = named(expanded, "关闭评论区", "Button")
    if close_btn is not None:
        raw, drawer_date = drawer_author_caption(phone, expanded, meta["author"])
        body = verified_body(preview, raw)
        phone.tap(close_btn)
        wait_page(phone, lambda r: named(r, "关闭评论区", "Button") is None, "未能关闭快手评论展开面板", retries=6)
        return body, drawer_date
    # Fallback: in-place caption expansion without opening the comment drawer.
    meta2 = play_meta(phone, expanded)
    if meta2 and meta2["author"] == meta["author"] and meta2["caption"] != preview:
        return verified_body(preview, meta2["caption"]), ""
    return None, ""


def topic_cards(page):
    rows = []
    for cell in visible(page, "Cell"):
        if not any(img.get("name") == "common_base_like_24" for img in cell.iter("XCUIElementTypeImage")):
            continue
        if any((st.get("label") or st.get("value")) == "广告" for st in cell.iter("XCUIElementTypeStaticText")):
            continue
        head = next((img for img in cell.iter("XCUIElementTypeImage") if img.get("name") == "search_result_singleuser_headimg"), None)
        like_icon = next((img for img in cell.iter("XCUIElementTypeImage") if img.get("name") == "common_base_like_24"), None)
        if head is None or like_icon is None:
            continue
        hx, hy, hw, hh = bounds(head)
        lx, _, _, _ = bounds(like_icon)
        texts = [st for st in cell.iter("XCUIElementTypeStaticText") if st.get("label") or st.get("value")]
        author_candidates = sorted(
            (st for st in texts if bounds(st)[0] >= hx + hw and bounds(st)[0] < lx and hy - 6 <= bounds(st)[1] <= hy + hh),
            key=lambda e: bounds(e)[1],
        )
        if not author_candidates:
            continue
        author = (author_candidates[0].get("label") or author_candidates[0].get("value") or "").strip()
        if not author:
            continue
        date = next((d for st in author_candidates[1:] if (d := parse_date(st.get("label") or st.get("value") or ""))), "")
        likes_text = next(
            ((st.get("label") or st.get("value") or "").strip() for st in texts if bounds(st)[0] >= lx and bounds(st)[1] >= hy - 6),
            "",
        )
        rows.append((cell, author, date, metric(likes_text)))
    rows.sort(key=lambda r: (bounds(r[0])[1], bounds(r[0])[0]))
    return rows


def profile_works(page):
    works = [
        e
        for e in visible(page, "Other")
        if "点赞数" in (e.get("name") or "") and bounds(e)[2] > 60 and bounds(e)[3] > 80
    ]
    works.sort(key=lambda e: (bounds(e)[1], bounds(e)[0]))
    return works


def make_item(author, author_id, body, published, likes, comments, saves, shares=None):
    return dict(
        platform="kuaishou",
        title=body.splitlines()[0][:100],
        body=body,
        body_complete=True,
        author=author,
        author_id=author_id,
        likes=likes,
        comments=comments,
        saves=saves,
        shares=shares,
        url="",
        published=published,
        captured=int(time.time()),
    )


def collect_author(phone, profile_page, author, key, limit_n, items, history=None):
    history = history or History({})
    if not any((b.get("name") or "").startswith("作品") and b.get("value") == "1" for b in visible(profile_page, "Button")):
        works_tab = next((b for b in visible(profile_page, "Button") if (b.get("name") or "").startswith("作品")), None)
        if works_tab is None:
            raise Blocked("快手主页缺少作品列表标签")
        phone.tap(works_tab)
        profile_page = phone.page()

    works = [w for w in profile_works(profile_page) if 120 < bounds(w)[1] + bounds(w)[3] // 2 < phone.h * 0.90]
    if not works:
        phone.scroll()
        profile_page = phone.page()
        works = [w for w in profile_works(profile_page) if 120 < bounds(w)[1] + bounds(w)[3] // 2 < phone.h * 0.90]
    if not works:
        raise Blocked("快手主页未识别到可打开的作品")

    phone.tap(works[0])
    page = wait_page(phone, lambda r: play_meta(phone, r) is not None, "未能进入快手博主作品播放页")

    seen = set()
    skipped = 0
    same_frame = 0
    prev_sig = None

    for _ in range(limit_n * 3 + 8):
        meta = play_meta(phone, page)
        if meta is None:
            skipped += 1
        else:
            if meta["author"] != author:
                raise Blocked("快手作品作者与已核实的主页昵称不符")
            sig = (meta["author"], meta["caption"], meta["likes"], meta["comments"], meta["published"])
            if sig == prev_sig:
                same_frame += 1
                if same_frame >= 3:
                    break
            else:
                prev_sig = sig
                same_frame = 0
                body, drawer_date = read_full_caption(phone, page, meta)
                if body:
                    dedup = (meta["author"], body)
                    if dedup not in seen and not history.work(body.splitlines()[0][:100],body,meta["published"] or drawer_date):
                        seen.add(dedup)
                        items.append(
                            make_item(
                                meta["author"],
                                key,
                                body,
                                meta["published"] or drawer_date,
                                meta["likes"],
                                meta["comments"],
                                meta["saves"],
                                meta["shares"],
                            )
                        )
                        if len(items) >= limit_n:
                            break
                else:
                    skipped += 1

        # Swipe up to the next published work in this creator's feed.
        phone.gesture(phone.w // 2, int(phone.h * 0.76), (phone.w // 2, int(phone.h * 0.22)))
        time.sleep(0.5)
        page = phone.page()

    if history.skipped and (items or not skipped):
        return history.result(items)
    if not items:
        raise Blocked("未读到可核实全文的快手博主作品")
    detail = f"已读取 {len(items)} 条完整作品文案"
    if skipped:
        detail += f"，另有 {skipped} 条未取得全文"
    return {"status": "done", "detail": detail}


def collect_topic(phone, page, limit_n, items, finder, history=None):
    history = history or History({})
    visited_cards = set()
    seen_items = set()
    stagnant = 0
    skipped = 0
    opened = 0

    while len(items) < limit_n and stagnant < 4 and opened < finder.budget(limit_n * 3 + 8) and not finder.finished() and not history.exhausted():
        rows = topic_cards(page)
        chosen = next(
            (
                row
                for row in rows
                if (row[1], row[2], row[3]) not in visited_cards
                and 150 < bounds(row[0])[1] + min(bounds(row[0])[3] // 2, 120) < phone.h * 0.88
            ),
            None,
        )
        if chosen is None:
            stagnant += 1
            phone.scroll()
            page = phone.page()
            continue

        cell, card_author, card_date, card_likes = chosen
        visited_cards.add((card_author, card_date, card_likes))
        if not finder.worth_opening(card_likes, card_date):
            stagnant = 0
            continue
        opened += 1
        x, y, w, h = bounds(cell)
        phone.gesture(x + w // 2, y + min(h // 2, 120))
        time.sleep(0.5)
        detail_page = phone.page()
        meta = play_meta(phone, detail_page)
        if meta is None or meta["author"] != card_author:
            skipped += 1
        else:
            body, drawer_date = read_full_caption(phone, detail_page, meta)
            if body:
                dedup = (meta["author"], body)
                if dedup not in seen_items and not history.work(body.splitlines()[0][:100], body, meta["published"] or card_date or drawer_date):
                    seen_items.add(dedup)
                    item = make_item(
                        meta["author"],
                        "",
                        body,
                        meta["published"] or card_date or drawer_date,
                        meta["likes"] if meta["likes"] is not None else card_likes,
                        meta["comments"],
                        meta["saves"],
                        meta["shares"],
                    )
                    if finder.keep(item):
                        items.append(item)
                    stagnant = 0
            else:
                skipped += 1

        if len(items) >= limit_n:
            break
        back_from_player(phone, phone.page())
        page = wait_page(
            phone,
            lambda r: (t := find_tab(r, "视频")) is not None and t.get("value") == "1",
            "返回后未识别到快手视频搜索结果",
        )

    if finder.on and (items or finder.scanned):
        return finder.result(items, history.skipped)
    if history.skipped and (items or not skipped):
        return history.result(items)
    if not items:
        raise Blocked("未读到可核实全文的快手作品")
    detail = f"已读取 {len(items)} 条完整作品文案"
    if skipped:
        detail += f"，另有 {skipped} 条未取得全文"
    return {"status": "done", "detail": detail}


def collect_kuaishou(phone, job, items):
    key = job["author_id"]
    author_task = job["kind"] == "author"
    page = open_search(phone, key or job["query"], "用户" if author_task else "视频")
    if any(e.get("label") in EMPTY for e in visible(page)):
        return {"status": "done", "detail": "App 显示没有匹配结果"}
    if job.get("company") and not key:
        checked={}
        def read_users():
            found=find_author(phone,phone.page(),"",whole_page=True,checked=checked)[2]
            return {c["author_id"]:c["author"] for c in found}
        matches=discover(read_users,phone.scroll,job["company"])
        return {"status":"select_author","candidates":matches} if matches else {"status":"done","detail":"没有找到匹配的账号"}
    if author_task:
        profile, author, candidates = find_author(phone, page, key)
        if candidates:
            return {"status": "select_author", "candidates": candidates}
        author_fans = Fans().read(ios_entries(profile))
        result = collect_author(phone, profile, author, key, job["limit_n"], items, History(job))
        for item in items:
            item["fans"] = author_fans
        return result
    finder = Finder(job)
    if finder.arrange:
        page, finder.sorted = most_liked_ios(phone, "kuaishou", page, lambda r: bool(topic_cards(r)),
                                             lambda: open_search(phone, job["query"], "视频"), finder)
    return collect_topic(phone, page, job["limit_n"], items, finder, History(job))
