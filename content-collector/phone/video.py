"""Selectors for the public work views in the supported Android app versions."""
import re
import time
from decimal import Decimal


def identifier(nodes, *ids):
    return next((n for n in nodes if n.rid in ids and n.text), None)


def row_value(target, ids, anchors):
    """Stop as soon as an ancestor includes another result."""
    parent = target.parent
    while parent is not None:
        descendants = list(parent.descendants())
        if sum(n.rid in anchors for n in descendants) > 1:
            break
        field = identifier(descendants, *ids)
        if field:
            return field.text
        parent = parent.parent
    return ""


def count_label(nodes, names):
    number = r"(\d[\d,]*(?:\.\d+)?)([万亿wW]?)"
    pattern = re.compile(r"(?:^|[，,])(?:" + names + r")\s*[:：]?\s*" + number + r"(?:$|[，,])")
    for node in nodes:
        match = pattern.search(node.text)
        if match:
            scale = {"万": 10000, "w": 10000, "W": 10000, "亿": 100000000}
            return int(Decimal(match[1].replace(",", "")) * scale.get(match[2], 1))
    return None


def douyin_cards(nodes, size):
    profile_list = next((n for n in nodes if n.rid == "i7m" and n.role == "RecyclerView"), None)
    if profile_list:
        result=[]
        for card in profile_list.children:
            if card.rid!="container" or not 0<card.center[1]<size[1]:
                continue
            parts=list(card.descendants())
            has_count=any(c.text.startswith("点赞数") for c in parts)
            if has_count or (any(c.rid=="cover" for c in parts) and any(
                    c.rid=="3dn" and re.fullmatch(r"[\d,.]+[万亿wW]?",c.text) for c in parts)):
                result.append((card,""))
        return result
    if not any(n.rid == "et_search_kw" and n.role == "EditText" for n in nodes):
        return []
    return [(n, row_value(n, {"--"}, {"desc"})) for n in nodes
            if n.rid == "desc" and n.text and 0 < n.center[1] < size[1]]


def douyin_detail(nodes):
    caption = identifier(nodes, "desc")
    author = identifier(nodes, "user_avatar") or next(
        (n for n in nodes if n.rid == "title" and n.text.startswith("@")), None)
    if not author or not caption or not any("，按钮" in n.text and "评论" in n.text for n in nodes):
        return None
    published = identifier(nodes, "4kx")
    return dict(title=caption.text[:100], body=caption.text[:10000], author=author.text.lstrip("@"),
                published=published.text.lstrip("· ") if published else "",
                likes=count_label(nodes,"喜欢|点赞"), comments=count_label(nodes,"评论"), saves=count_label(nodes,"收藏"),
                shares=count_label(nodes,"分享"))


def swipe_left(phone, row, reverse=False):
    phone.guard()
    w, _ = phone.size
    y = row.center[1]
    start,end=(.22,.88) if reverse else (.88,.22)
    phone.check_lease()
    phone.d.swipe(int(start*w), y, int(end*w), y, duration=.5)
    time.sleep(.6)


def find_horizontal(phone, targets, anchors, reverse=False):
    """Reveal a control only on a recognized horizontal tab or action row."""
    for attempt in range(4):
        nodes = phone.page()
        target = next((n for n in nodes if n.text in targets and n.box[2] >= 30), None)
        if target:
            return target
        row = next((n for n in nodes if n.text in anchors), None)
        if not row or attempt == 3:
            return None
        swipe_left(phone,row,reverse)
    return None


def open_douyin_topic_results(phone):
    for target in ("综合","视频"):
        nodes=phone.page()
        if douyin_cards(nodes,phone.size):
            return
        tabs={"综合","视频","商品","直播","用户","图文","店铺","经验","音乐","地点"}
        # Other searches can leave the horizontal strip at the Users end.
        tab=find_horizontal(phone,{target},tabs,reverse=(target=="综合"))
        if not tab:
            continue
        phone.tap(tab)
        for _ in range(3):
            if douyin_cards(phone.page(),phone.size):
                return
            time.sleep(.5)


def douyin_users(nodes):
    listing = next((n for n in nodes if n.rid == "cd" and n.role == "RecyclerView"), None)
    if not listing:
        return []
    return [n for n in listing.children if n.role == "FrameLayout" and n.box[3] > 60
            and any("关注" in desc.text for desc in n.descendants())]


def open_video_author(phone, wanted, platform, whole_page=False, keep=None, checked=None):
    """keep skips rows whose visible name cannot match. checked remembers rows opened on earlier pages."""
    from device import Blocked
    from collect import account_id
    douyin = platform == "douyin"
    def accounts():
        nodes = phone.page()
        return douyin_users(nodes) if douyin else [n for n in nodes if n.rid == "name" and n.text]
    users = {}
    rows = accounts()
    for _ in range(4):
        if rows:
            break
        time.sleep(.6)
        rows=accounts()
    for index in range(len(rows) if whole_page else min(len(rows), 5)):
        visible = accounts()
        if index >= len(visible):
            break
        row = visible[index]
        shown = " ".join(n.text for n in (row.descendants() if douyin else [row]) if n.text)
        if keep and shown and not keep(shown):
            continue
        if checked is not None and shown in checked:
            if checked[shown]:
                uid, nick = checked[shown]
                users[uid] = nick
            continue
        x,y,w,h = row.box
        if douyin:
            # The nickname sits between the live avatar at left and Follow at right.
            phone.touch(x + 2*w//5, y + h//3)
        else:
            phone.tap(row)
        profile = phone.page()
        name = identifier(profile,"tc4" if douyin else "user_name_tv")
        more = next((n for n in profile if n.text == "更多"),None) if douyin else identifier(profile,"more_btn")
        if not name or not more:
            if douyin and any(n.text=="关闭 按钮" for n in profile):
                phone.back()
                continue
            raise Blocked("未能核对搜索结果对应的用户主页")
        phone.tap(more)
        menu = phone.page()
        found = next((key for n in menu if (key := account_id(n.text,platform))), "")
        phone.back()
        if found and wanted == found:
            return name.text, users
        if found:
            users[found] = name.text
        if checked is not None and shown:
            checked[shown] = (found, name.text) if found else None
        phone.back()
    if wanted or (not users and not whole_page):
        raise Blocked("可见的用户结果里未核对到目标账号")
    return "", users


def kuaishou_cards(nodes, size):
    if any(n.rid=="tab_text" and n.text.startswith("作品") for n in nodes):
        return [(n,"") for n in nodes if n.rid=="player_cover" and n.text=="作品"
                and n.parent and n.parent.rid=="player_cover_container" and 0<n.center[1]<size[1]]
    result = []
    for row in nodes:
        if row.rid != "container" or not row.text.endswith("的作品"):
            continue
        children = list(row.descendants())
        cover = next((n for n in children if n.rid == "cover_container"), None)
        if not cover or not 0 < cover.center[1] < size[1]:
            continue
        nick = identifier(children,"nick_name")
        result.append((cover, nick.text if nick else row.text.removesuffix("的作品")))
    return result


def kuaishou_detail(nodes):
    author = identifier(nodes, "user_name_text_view")
    caption = identifier(nodes, "element_caption_label")
    if not author or not caption:
        return None
    counts = [n for n in nodes if n.rid in {"like_button","comment_button","collect_button"}]
    published=identifier(nodes,"create_date_tv")
    return dict(title=caption.text[:100], body=caption.text[:10000], author=author.text.lstrip("@"),
                published=published.text.split(" · ")[0] if published else "",
                likes=count_label(counts,"点赞"), comments=count_label(counts,"评论"),
                saves=count_label(counts,"收藏"))
