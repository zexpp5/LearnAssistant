"""Public notes and confirmed creator profiles in the iPhone app."""
import re
import time
from work_format import format_labels

from device import Blocked
from history import History, discover
from heat import Finder, most_liked_ios, number
from media import Fans, ios_cover, ios_entries
from ios_device import XHS, bounds, named, visible

FOLDED = re.compile(r"(?:\.{2,}|…+)\s*(?:展开(?:全文)?|更多)?$|(?:展开全文|\s展开)$")
DATE = re.compile(r"(?:(?:20\d{2}-)?\d{1,2}-\d{1,2}|(?:\d+\s*(?:分钟|小时|天)前)|刚刚|今天|昨天|前天)$")


def back(phone, page):
    button = named(page, "返回", "Button")
    if button is None:
        raise Blocked("未识别到返回按钮")
    phone.tap(button)


def search(phone, term):
    for attempt in range(14):
        if attempt==7:
            # A previous search may leave multiple nested result pages in the app stack.
            phone.guard()
            phone.session("/wda/apps/terminate",{"bundleId":XHS})
            phone.session("/wda/apps/activate",{"bundleId":XHS})
            time.sleep(1)
        page = phone.page()
        fields = [e for e in visible(page) if e.tag.endswith(("TextView","TextField","SearchField")) and bounds(e)[1]<140]
        if fields and named(page,"recommend_search_button","Button") is not None:
            if fields[0].get("value")==term and named(page,"全部","Button") is not None:
                return page
            phone.tap(fields[0])
            phone.enter(term, clear=bool(fields[0].get("value")))
            current=phone.page()
            if not any(e.get("value")==term for e in visible(current) if e.tag.endswith(("TextView","TextField","SearchField"))):
                raise Blocked("搜索框中的文字与任务不一致")
            button=named(current,"recommend_search_button","Button")
            if button is None:
                raise Blocked("搜索提交按钮不可用")
            phone.tap(button)
            for _ in range(4):
                current=phone.page()
                if named(current,"全部","Button") is not None:
                    return current
                time.sleep(.4)
            raise Blocked("搜索后未出现结果")
        if named(page,"发现","Button") is not None and named(page,"菜单","Button") is not None and visible(page,"TabBar"):
            buttons=[e for e in visible(page,"Button") if bounds(e)[0]>.84*phone.w
                     and 40<bounds(e)[1]<100 and not e.get("label") and not e.get("name")]
            if len(buttons)==1:
                phone.tap(buttons[0])
                continue
        back(phone,page)
    raise Blocked("未找到小红书搜索页")


def author_rows(page):
    rows={}
    for cell in visible(page,"Cell"):
        labels=[e for e in visible(cell,"StaticText") if e.get("label")]
        ids=[m[1] for e in labels if (m:=re.fullmatch(r"小红书号[：:]\s*([\w.-]+)",e.get("label","")))]
        if len(ids)==1 and labels and labels[0].get("label") not in ("关注","已关注") and not labels[0].get("label","").startswith("小红书号"):
            rows[ids[0]]=(labels[0].get("label"),labels[0])
    return rows


def search_card(cell):
    # In the search grid the author and date share a row with the like button.
    # Answer boxes and account suggestions have a different hierarchy.
    for row in cell.iter("XCUIElementTypeOther"):
        children=list(row)
        author=next((e.get("label") for e in children if e.tag.endswith("StaticText") and e.get("label")),None)
        if not author or not any(e.tag.endswith("Button") for e in children):
            continue
        _,y,_,_=bounds(row)
        titles=[e for e in cell.iter("XCUIElementTypeStaticText") if e.get("label") and bounds(e)[1]<y
                and bounds(e)[2]>bounds(cell)[2]*.65]
        if len(titles)==1 and author not in ("关注","已关注"):
            date=next((e.get("label") for e in children if DATE.fullmatch(e.get("label",""))),"")
            return cell,titles[0].get("label"),author,date
    return None


def cards(page,topic=False):
    rows=[]
    for cell in visible(page,"Cell"):
        match=re.match(r"(笔记|视频)\s*[，,]\s*(.+)[，,]来自(.+?)[，,][^，,]*赞",(cell.get("label") or "")+(cell.get("value") or ""))
        if not match:
            if topic and not cell.get("label") and len(list(cell.iter("XCUIElementTypeCell")))==1:
                tile=search_card(cell)
                if tile:
                    rows.append(tile)
            continue
        texts=[e.get("label","") for e in cell.iter("XCUIElementTypeStaticText") if e.get("label")]
        title=next((t for t in texts if t.startswith(match[2].rstrip("…."))),match[2])
        published=next((t for t in texts if DATE.fullmatch(t)),"")
        rows.append((cell,title,match[3],published))
    return rows


def card_likes(cell):
    match=re.search(r"([\d,.]+[万亿wW]?)\s*赞[，,]?$",((cell.get("label") or "")+(cell.get("value") or "")).strip())
    if match:
        return number(match[1])
    for row in cell.iter("XCUIElementTypeOther"):
        buttons=[e for e in row if e.tag.endswith("Button")]
        if len(buttons)==1:
            value=number(buttons[0].get("label") or "")
            if value is not None:
                return value
    return None


def count(page, label):
    el=named(page,label,"Button")
    text=(el.get("value") or "").strip().replace(",","") if el is not None else ""
    m=re.fullmatch(r"(\d+(?:\.\d+)?)(万|亿|[wW])?",text)
    return round(float(m[1]) * ({"万":10000,"亿":100000000,"w":10000,"W":10000}.get(m[2],1))) if m else None


def note(phone,title,author,date,uid):
    page=phone.page()
    if not any(e.get("label")==author and bounds(e)[1]<phone.h*.19 for e in visible(page)):
        raise Blocked("详情页作者与选中的笔记不匹配")
    metrics={k:count(page,label) for k,label in (("likes","点赞"),("saves","收藏"),("comments","评论"))}
    for attempt in range(4):
        el=named(page,"笔记正文")
        body=(el.get("value") or "").strip() if el is not None else ""
        if body:
            # XCTest XML snapshots can stop at 512 characters with no ellipsis.
            full=phone.full_value("笔记正文").strip()
            if not full.startswith(body):
                raise Blocked("读取正文时笔记内容发生了变化")
            body=full
        if body and not FOLDED.search(body):
            lines=body.splitlines()
            first=lines[0].strip()
            if first and (first==title or title.startswith(first+" ")):
                title=first
                body="\n".join(lines[1:]).strip()
            if body and len(body)<10000:
                return dict(platform="xhs",title=title,author=author,author_id=uid,body=body,
                            body_complete=True,published=date,captured=int(time.time()),url="",**metrics,**format_labels(e.get("label","") or "" for e in visible(page))),page
        exp=named(page,"展开全文") if el is not None else None
        if exp is not None:
            phone.tap(exp)
        elif attempt<3:
            phone.scroll()
        page=phone.page()
    return None,page


def collect_ios(phone,job,items):
    if job["platform"]=="douyin":
        from ios_douyin import collect_douyin
        return collect_douyin(phone,job,items)
    if job["platform"]=="kuaishou":
        from ios_kuaishou import collect_kuaishou
        return collect_kuaishou(phone,job,items)
    if job["platform"]!="xhs":
        raise Blocked("该节点未启用此平台")
    phone.activate(XHS)
    key=job["author_id"]
    page=search(phone,key or job["query"])
    if job["kind"]=="author":
        tab=named(page,"用户","Button")
        if tab is None:
            raise Blocked("搜索结果缺少用户标签")
        phone.tap(tab)
        if job.get("company") and not key:
            matches=discover(lambda:{uid:v[0] for uid,v in author_rows(phone.page()).items()},phone.scroll,job["company"])
            return {"status":"select_author","candidates":matches} if matches else {"status":"done","detail":"没有找到匹配的账号"}
        people=author_rows(phone.page())
        if not people:
            raise Blocked("没有可核实账号 ID 的用户结果")
        if not key:
            return {"status":"select_author","candidates":[{"author_id":k,"author":v[0]} for k,v in list(people.items())[:30]]}
        if key not in people:
            raise Blocked("搜索结果未找到指定账号 ID")
        author,target=people[key]
        phone.tap(target)
        page=phone.page()
        if not any(re.fullmatch(r"小红书号[：:]\s*"+re.escape(key),e.get("label","")) for e in visible(page)):
            raise Blocked("进入主页后账号 ID 校验失败")
        author_fans=Fans().read(ios_entries(page))
    else:
        author=None
        author_fans=None
    finder=Finder(job)
    if finder.arrange:
        page,finder.sorted=most_liked_ios(phone,"xhs",page,lambda r:bool(cards(r,topic=True)),lambda:search(phone,job["query"]),finder)
    history=History(job)
    visited=set()
    stagnant=0
    skipped=0
    opened=0
    while len(items)<job["limit_n"] and stagnant<4 and opened<finder.budget(job["limit_n"]*3+8) and not finder.finished() and not history.exhausted():
        candidates=cards(page,topic=author is None)
        chosen=next((row for row in candidates if (row[1],row[2]) not in visited
                     and (not author or row[2]==author)
                     and 40<bounds(row[0])[1]+min(bounds(row[0])[3]//2,70)<phone.h*.88),None)
        if chosen is None:
            stagnant+=1
            phone.scroll()
        else:
            cell,title,writer,published=chosen
            visited.add((title,writer))
            stagnant=0
            if history.card(title,published,"" if author else writer):
                continue
            if not finder.worth_opening(card_likes(cell),published):
                continue
            opened+=1
            cover=ios_cover(phone,cell)
            x,y,w,h=bounds(cell)
            phone.gesture(x+w//2,y+min(h//2,70))
            item,detail=note(phone,title,writer,published,key)
            if item is None:
                skipped+=1
            elif not history.work(item["title"],item["body"],item["published"]) and finder.keep(item):
                if cover:
                    item["cover"]=cover
                item["fans"]=author_fans
                items.append(item)
            back(phone,detail)
        page=phone.page()
    if finder.on and (items or finder.scanned):
        return finder.result(items,history.skipped)
    if history.skipped and (items or not skipped):
        return history.result(items)
    if not items:
        raise Blocked("当前结果中没有能核实全文的笔记")
    return {"status":"done","detail":f"已读取 {len(items)} 篇完整文案，另有 {skipped} 篇未取得全文"}
