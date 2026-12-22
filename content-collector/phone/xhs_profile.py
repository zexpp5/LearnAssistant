"""Public account header reached from a Xiaohongshu work on Android."""
import re
import time

from device import Blocked
from heat import number

ID = re.compile(r"小红书号\s*[:：]\s*([\w.-]+)")
# 「IP属地：浙江」，认证号写作「IP：广东」。
REGION = re.compile(r"(?:^|[\s·|，,])IP\s*(?:属地)?\s*[:：]?\s*([\u4e00-\u9fff]{2,12})(?=$|[\s·|，,])", re.I)
NICK_IDS = {"nickNameTV", "matrixNickNameView", "user_name", "author_name", "nickname", "user_nickname", "creator_name"}


def header(nodes, author, uid=""):
    ids = [(n, ID.search(n.text)) for n in nodes if ID.search(n.text)]
    same = lambda a, b: a.casefold() == b.casefold()
    if not author:
        return {}
    if ids:
        if len({m[1] for _, m in ids}) != 1 or (uid and not same(ids[0][1][1], uid)):
            return {}
        account, author_id = ids[0][0], ids[0][1][1]
    else:
        # Verified accounts show no 小红书号 on the profile; the caller matched it in the people list.
        account = next((n for n in nodes if n.text == author), None) if uid else None
        if not account:
            return {}
        author_id = uid
    # Anchor to this account's header, excluding the works grid, comments and recommendations.
    container = account.parent
    while container:
        content = list(container.descendants())
        stat = next((n for n in content if n.role == "Button" and re.fullmatch(r"[\d,.万亿wW]+\+?粉丝", n.text)), None)
        if stat and any(n.text == author or n.text == "头像,"+author for n in content):
            break
        container = container.parent
    if not container:
        return {}
    profile = {"author_id": author_id, "profile_checked": int(time.time())}
    for field, suffix in (("followers","粉丝"),("following","关注"),("profile_appreciation","获赞与收藏")):
        for n in stat.parent.children:
            value = re.fullmatch(r"([\d,.万亿wW]+)\+?"+suffix, n.text)
            if value and number(value[1]) is not None:
                profile[field] = number(value[1])
                break
    # The bio is the top-level text in the block immediately after the statistics row.
    layout = stat.parent.parent
    if layout:
        after = layout.children[layout.children.index(stat.parent)+1:]
        for block in after:
            bio = next((n.text for n in [block,*block.children] if n.role=="TextView" and n.text
                        and not n.text.startswith(("IP属地","小红书号")) and n.box[2]>=layout.box[2]*.65), "")
            if bio:
                profile["profile_bio"] = bio[:1500]
                break
    for n in content:
        if n.text == profile.get("profile_bio"):
            continue
        region = REGION.search(n.text)
        if region and (n.text.startswith("IP") or n is account):
            profile["ip_region"] = region[1]
            break
    return profile


def from_work(phone, nodes, author):
    # Only the work's author control, never a matching nickname in the comments.
    target = next((n for n in nodes if n.rid in NICK_IDS and n.text == author and (n.rid=="matrixNickNameView" or n.box[1] < phone.size[1]*.24)), None)
    if not target:
        return {}
    phone.tap(target)
    profile = {}
    page = phone.page()
    for _ in range(3):
        profile = header(page,author)
        if profile:
            break
        time.sleep(.25)
        page = phone.page()
    # A tap can be ignored; in that case we're still in the original work.
    if profile or any(ID.search(n.text) for n in page) or not any(n.rid==target.rid and n.text==author for n in page):
        phone.back()
    return profile
