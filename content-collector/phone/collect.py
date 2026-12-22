"""Read only search results, account profiles and public works exposed in Android UI."""
import re
import time
from urllib.parse import urlsplit

from device import Blocked
import comments
import dumps
import video
import work_format
import xhs_profile
import tabs
from history import History, discover, related, day_of
from heat import Finder, most_liked_android, number
from media import Fans, android_cover, android_entries

ACCOUNT = {"xhs":"小红书号", "douyin":"抖音号", "kuaishou":"快手号"}
HOSTS = {"xhs":("xiaohongshu.com","xhslink.com","xhslink.cn"),"douyin":("douyin.com","iesdouyin.com"),"kuaishou":("kuaishou.com","gifshow.com","chenzhongtech.com")}
TITLE_IDS = {"note_title","video_title","caption","work_title","photo_caption","feed_title","title_view","note_content_title"}
BODY_IDS = {"note_content","note_desc","video_desc","caption_text","photo_detail_caption","desc_text","noteContentText"}
AUTHOR_IDS = {"user_name","nickname","nick_name","author_name","user_nickname","creator_name","nickNameTV","matrixNickNameView"}
EMPTY = {"暂无搜索结果","没有找到相关结果","暂时没有找到相关内容","暂无相关用户","未找到相关结果"}


def label(nodes,*texts):
    return next((n for n in nodes if n.text in texts),None)


def account_id(text,platform):
    pattern=re.escape(ACCOUNT[platform])+r"\s*[:：]\s*([a-zA-Z0-9_.-]+)"
    match=re.search(pattern,text)
    return match.group(1) if match else ""


# Pages load after a tap; read again for up to about 3.5 seconds before deciding.
WAIT_TRIES = 6
WAIT_STEP = .6
USER_TABS = ("用户","找人","用户搜索")
PROFILE_TAB = re.compile(r"(作品|笔记|已选定笔记|他的作品|她的作品|动态)(\s*[·・]?\s*\d+)?")


def same_id(shown,key):
    """小红书号 compared without case or spaces: the list may hold IDs typed differently from the app."""
    clean=lambda text:re.sub(r"\s+","",text or "").casefold()
    return bool(clean(shown)) and clean(shown)==clean(key)


def wait_page(phone,ready,tries=WAIT_TRIES):
    page=phone.page()
    for _ in range(tries-1):
        if ready(page):
            break
        time.sleep(WAIT_STEP)
        page=phone.page()
    return page


def name_nodes(nodes,term,height):
    want=re.sub(r"\s+","",term or "").casefold()
    return [n for n in nodes if want and n.box[1]>height*.15 and re.sub(r"\s+","",n.text).casefold()==want]


def user_list(phone,nodes,term):
    """Open the people tab of a search and wait until it shows people. None when the app found nothing."""
    if label(nodes,*EMPTY):
        return None
    if not label(nodes,*USER_TABS):
        nodes=wait_page(phone,lambda page:label(page,*USER_TABS) or label(page,*EMPTY))
        if label(nodes,*EMPTY):
            return None
        if not label(nodes,*USER_TABS):
            raise Blocked("未识别到用户搜索标签")
    phone.tap(label(nodes,*USER_TABS))
    page=wait_page(phone,lambda page:label(page,*EMPTY) or candidates(page,"xhs") or name_nodes(page,term,phone.size[1]))
    return None if label(page,*EMPTY) else page


# Rows are checked on the first screen and at most this many screens further down.
USER_SCROLLS = 3


def clean_name(text):
    return re.sub(r"\s+","",text or "").casefold()


def scan_users(phone,page,key):
    """The row that shows the listed 小红书号, scrolling a few screens. Also every 小红书号 seen, with its nickname."""
    seen={}
    for turn in range(USER_SCROLLS+1):
        accounts=candidates(page,"xhs")
        for shown,(name,node) in accounts.items():
            if same_id(shown,key):
                return {"node":node,"name":name,"id":shown},seen
        before=len(seen)
        for shown,(name,_) in accounts.items():
            seen.setdefault(shown,name)
        if turn==USER_SCROLLS or any("无更多" in n.text or "没有更多" in n.text for n in page) or (turn and len(seen)==before):
            break
        phone.scroll()
        page=wait_page(phone,lambda page:candidates(page,"xhs") or label(page,*EMPTY),tries=3)
    return None,seen


def verify_profile(phone,target,names):
    """Tap a person and wait for the profile: a works tab, and the 小红书号 or the nickname in the header.
    Verified accounts (blue V) show no 小红书号 on the profile, only the verification type and IP."""
    phone.tap(target)
    height=phone.size[1]
    wanted={re.sub(r"\s+","",name or "").casefold() for name in names}-{""}
    def state(page):
        ids={account_id(n.text,"xhs") for n in page}-{""}
        tab=any(PROFILE_TAB.fullmatch(n.text) for n in page)
        named=any(n.box[1]<height*.4 and re.sub(r"\s+","",n.text).casefold() in wanted for n in page)
        return ids,tab,named
    page=wait_page(phone,lambda page:(lambda ids,tab,named:tab and (ids or named))(*state(page)))
    return (page,*state(page))


def has_nickname(term,key):
    return bool((term or "").strip()) and not same_id(term,key)


def find_xhs_author(phone,key,term,nodes):
    """First by nickname; when no row there shows the listed 小红书号 (many similar names, renamed, no nickname),
    once more by the 小红书号. Only a row showing the same 小红书号 is opened (LIY-941). At most these two searches.
    nodes is the page of the first search. Returns (nickname, profile page, 小红书号, "name" or "id")."""
    rounds=([("name",term)] if has_nickname(term,key) else [])+[("id",key)]
    notes=[] if rounds[0][0]=="name" else ["名单里没有昵称，直接按小红书号搜"]
    for index,(by,word) in enumerate(rounds):
        start="按昵称「"+term+"」搜" if by=="name" else "按小红书号 "+key+" 搜"
        if index:
            search(phone,word,"xhs")
            nodes=phone.page()
        listed=user_list(phone,nodes,term if by=="name" else "")
        if listed is None:
            notes.append(start+"，App 显示没有用户")
            continue
        found,seen=scan_users(phone,listed,key)
        if not found:
            same=[uid for uid,name in seen.items() if by=="name" and clean_name(name)==clean_name(term)]
            notes.append(start+"到 "+str(len(seen))+" 个用户，没有小红书号为 "+key+" 的"+("（同名的号："+"、".join(same[:5])+"）" if same else ""))
            continue
        # The row showed this 小红书号; searching again would only find it again, so a profile problem ends here.
        page,ids,tab,named=verify_profile(phone,found["node"],(found["name"],term))
        shown=next((one for one in sorted(ids) if same_id(one,key)),None)
        if ids and not shown:
            notes.append(start+"：列表里小红书号对上了，但主页上显示的是 "+"、".join(sorted(ids))+"，名单里是 "+key+"，没采")
        elif not tab:
            notes.append(start+"：列表里小红书号对上了，但主页没认出「笔记」标签（可能没进主页或没加载完）")
        elif shown or named:
            # Verified accounts (blue V) show no 小红书号 on the profile; the list row did, and the profile carries its nickname.
            return found["name"],page,shown or found["id"],by
        else:
            notes.append(start+"：列表里小红书号对上了，但点进去的主页昵称不是「"+found["name"]+"」，没采")
        break
    raise Blocked("；".join(notes))


def candidates(nodes,platform):
    result={}
    for n in nodes:
        key=account_id(n.text,platform)
        if not key or key in result:
            continue
        parent=n.parent
        name=""
        for _ in range(3):
            if parent is None:
                break
            children=list(parent.descendants())
            if any(account_id(el.text,platform) not in ("",key) for el in children):
                break
            name=next((el.text for el in children if el.rid in AUTHOR_IDS and el.text),"")
            if not name:
                name=next((el.text for el in children if el.role=="TextView" and el.text and len(el.text)<40 and
                           el.text not in ("关注","已关注","回关","互相关注","用户","粉丝","直播","作者","官方") and not account_id(el.text,platform)
                           and "粉丝" not in el.text and el is not n),"")
            if name:
                break
            parent=parent.parent
        result[key]=(name or key,n)
    return result


def xhs_company_users(phone, company, checked):
    nodes=phone.page()
    result={uid: row[0] for uid,row in candidates(nodes,"xhs").items()}
    for row in nodes:
        if row.role!="ViewGroup" or ", 粉丝 " not in row.text:
            continue
        name=row.text.split(", 粉丝 ",1)[0]
        if not related(name,company) or account_id(row.text,"xhs"):
            continue
        if row.text in checked:
            result[checked[row.text]]=name
            continue
        nick=next((n for n in row.descendants() if n.role=="TextView" and n.text==name and
                   phone.size[1]*.15<n.center[1]<phone.size[1]*.98),None)
        if not nick:
            continue
        phone.tap(nick)
        profile=phone.page()
        ids={uid for n in profile if (uid:=account_id(n.text,"xhs"))}
        if len(ids)==1 and label(profile,name) and label(profile,"笔记","已选定笔记"):
            uid=ids.pop()
            checked[row.text]=uid
            result[uid]=name
        phone.back()
        if not any(n.role=="ViewGroup" and ", 粉丝 " in n.text for n in phone.page()):
            raise Blocked("核对账号后未回到小红书用户列表")
    return result


def detail_shown(page):
    return label(page,"分享至","让大家听到你的声音","笔记正文") or any(n.rid in BODY_IDS for n in page)


def visit_author(phone,page,author,fans):
    """From a Xiaohongshu note, open its author to read the followers, then come back.
    Returns the count and where the phone ended up: detail, list or lost."""
    if not author or author in fans.known or fans.visits>=fans.VISITS:
        return fans.known.get(author),"detail"
    # The topmost match is the note's own author bar, not a reply further down.
    node=min((n for n in page if n.text==author and (n.rid in AUTHOR_IDS)),key=lambda n:n.box[1],default=None)
    if node is None:
        return None,"detail"
    fans.visits+=1
    phone.tap(node)
    profile=phone.page()
    if detail_shown(profile) and not any("粉丝" in n.text for n in profile):
        return None,"detail"
    fields=xhs_profile.header(profile,author)
    if fields:
        fans.profiles[author]=fields
    value=fields.get("followers") if fields else fans.read(android_entries(profile))
    fans.known[author]=value
    for _ in range(2):
        phone.back()
        now=phone.page()
        if detail_shown(now):
            return value,"detail"
        if cards(now,phone.size,"xhs"):
            return value,"list"
    return value,"lost"


def search(phone,term,platform):
    phone.activate(platform)
    w,h=phone.size
    for attempt in range(8):
        nodes=phone.page()
        if platform=="xhs" and label(nodes,"让大家听到你的声音") and any("条评论" in n.text for n in nodes):
            phone.back()
            continue
        if platform=="xhs" and label(nodes,"分享至") and label(nodes,"关闭"):
            phone.back()
            continue
        if platform=="douyin" and any(n.text.startswith("链接已复制成功") for n in nodes):
            phone.back()
            continue
        if platform=="douyin" and label(nodes,"关闭 按钮") and video.identifier(nodes,"vtp"):
            phone.back()
            continue
        if platform in ("kuaishou","douyin") and (video.kuaishou_detail(nodes) or video.douyin_detail(nodes)
                or video.identifier(nodes,"user_name_tv","tc4","operation_user_nickname")
                or any(n.rid=="i7m" and n.role=="RecyclerView" for n in nodes)):
            phone.back()
            continue
        if platform=="xhs" and (label(nodes,"已选定笔记","头图or头视频区容器") or
                any(n.rid in ("moreOperateIV","nickNameTV","matrixNickNameView") for n in nodes)):
            phone.back()
            continue
        field=next((n for n in nodes if n.role=="EditText" and n.box[1]<h*.25),None)
        if field:
            phone.tap(field)
            phone.enter(term)
            for _ in range(3):
                current=phone.page()
                if platform=="kuaishou" and any(n.rid=="search_result_text" and n.text==term for n in current):
                    return
                if label(current,*EMPTY) or label(current,"综合","用户","视频","笔记","全部") and not label(current,"搜索历史","搜索发现","猜你想搜"):
                    return
                submit=next((n for n in current if n.text=="搜索" and n.box[0]>w*.7 and n.box[1]<h*.22),None)
                if submit:
                    phone.tap(submit)
                time.sleep(.7)
            raise Blocked("关键词已输入，未确认搜索结果页")
        if platform=="xhs" and label(nodes,"全部删除") and label(nodes,"搜索"):
            query_field=next((n for n in nodes if n.role=="TextView" and n.text and
                              n.box[1]<h*.14 and .1*w<n.box[0]<.35*w and n.box[2]>.35*w),None)
            if query_field:
                if query_field.text==term and label(nodes,"用户"):
                    return
                phone.tap(query_field)
                continue
        button=next((n for n in nodes if (n.text in ("搜索","搜索按钮","点击搜索") or n.rid in ("search_btn","search_icon","search_entry")) and n.box[1]<h*.25),None)
        if platform=="kuaishou":
            button=next((n for n in nodes if n.rid in ("nasa_featured_default_search_view","search_result_text")
                         and n.box[1]<h*.25),None) or button
        if button:
            phone.tap(button)
            continue
        home=label(nodes,"发现")
        if platform=="xhs" and home and home.box[1]<h*.16:
            phone.touch(round(w*.93),home.center[1])
            continue
        if label(nodes,"返回","返回上一页","笔记正文") or any(n.rid in ("moreOperateIV","nickNameTV") or account_id(n.text,platform) for n in nodes):
            phone.back()
            continue
        if attempt < 7:
            time.sleep(.7)
            continue
        raise Blocked("未识别到搜索入口，请将 App 切到首页后重试")
    raise Blocked("未能进入搜索输入框")


def cards(nodes,size,platform):
    if platform=="douyin":
        return video.douyin_cards(nodes,size)
    if platform=="kuaishou":
        return video.kuaishou_cards(nodes,size)
    w,h=size
    result=[]
    for n in nodes:
        x,y,width,height=n.box
        if not h*.16<y<h*.92 or not n.text or len(n.text)>500:
            continue
        if platform=="xhs" and n.role=="FrameLayout" and n.text.startswith(("笔记,","视频,")) and ",来自" in n.text:
            author=n.text.rsplit(",来自",1)[1].split(",",1)[0]
            result.append((n,author))
        elif n.rid in TITLE_IDS:
            row=n.parent
            author=next((c.text for c in row.descendants() if c.rid in AUTHOR_IDS),"") if row else ""
            result.append((n,author))
        elif platform=="xhs" and n.role=="TextView" and .4<width/w<.49 and height>=h*.023 and n.text not in ("搜索","综合","最新") and not n.text.startswith("图片"):
            below=sorted((p for p in nodes if p.text and p.role=="TextView" and y+height<=p.box[1]<y+height+h*.065 and x+w*.04<p.box[0]<x+w*.14),key=lambda p:p.box[1])
            if below and not any(p.text=="广告" and abs(p.box[0]-x)<w*.48 and abs(p.box[1]-y)<h*.06 for p in nodes):
                result.append((n,below[0].text))
    return result


def metric(nodes,name):
    pattern=re.compile(r"^(?:"+name+r"\s*[:：]?\s*([\d,.]+[万亿wW]?)|([\d,.]+[万亿wW]?)\s*"+name+r")$")
    for n in nodes:
        match=pattern.fullmatch(n.text)
        if match:
            value=(match[1] or match[2]).replace(",","")
            if re.fullmatch(r"\d+(?:\.\d+)?[万亿wW]?",value):
                factor=100000000 if value.endswith("亿") else 10000 if value[-1] in "万wW" else 1
                return round(float(value.rstrip("万亿wW"))*factor)
    return None


def bar_likes(nodes,size):
    """A Xiaohongshu video prints its likes as a bare number in the bottom bar, just left of the save button."""
    w,h=size
    save=next((n for n in nodes if n.role=="Button" and re.fullmatch(r"收藏[\d,.]*[万亿wW]?",n.text) and n.box[1]>h*.8),None)
    if not save:
        return None
    for n in nodes:
        x,y,width,height=n.box
        if (n.role=="TextView" and re.fullmatch(r"[\d,.]+[万亿wW]?",n.text) and w*.35<x and x+width<=save.box[0]
                and save.box[1]<=y+height//2<=save.box[1]+save.box[3]):
            return number(n.text)
    return None


def detail(nodes,size,platform):
    if platform=="douyin":
        return video.douyin_detail(nodes)
    if platform=="kuaishou":
        return video.kuaishou_detail(nodes)
    w,h=size
    title=next((n.text for n in nodes if n.rid in TITLE_IDS and n.text),"")
    body=next((n.text for n in nodes if n.rid in BODY_IDS and n.text),"")
    if platform=="xhs" and not body:
        possible=[n for n in nodes if n.role=="TextView" and n.box[2]>.8*w and n.box[1]>.1*h and len(n.text)>50 and not n.text.startswith("图片")]
        for n in sorted(possible,key=lambda el:len(el.text),reverse=True):
            before=[t for t in nodes if t.role=="TextView" and t.box[2]>w*.8 and
                    0<n.box[1]-(t.box[1]+t.box[3])<h*.06 and 2<len(t.text)<150]
            if before:
                title,body=max(before,key=lambda el:el.box[1]).text,n.text
                break
    if not (title or body):
        return None
    author=next((n.text for n in nodes if n.rid in AUTHOR_IDS and n.text),"")
    published=next((n.text for n in nodes if n.rid in ("publish_time","create_time","note_date","photo_time")),"")
    return dict(title=title[:500],body=body[:10000],author=author,published=published[:100],likes=metric(nodes,"点赞") if platform!="xhs" or metric(nodes,"点赞") is not None else bar_likes(nodes,size),
                comments=metric(nodes,"评论"),saves=metric(nodes,"收藏"))


FOLDED=re.compile(r"(?:\.{2,}|…+)\s*(?:展开(?:全文)?|更多)?$|(?:展开全文|\s展开)$")
DATE_TEXT=re.compile(r"^(?:发布于\s*)?(?:(?:20\d{2}[年./-])?\d{1,2}[月./-]\d{1,2}日?|今天|昨天|前天|刚刚|\d+\s*(?:天|小时|分钟)前)(?:\s|$)")


def published_label(nodes):
    for n in nodes:
        if (DATE_TEXT.match(n.text) and len(n.text)<=40 and not re.search("编辑|直播|预约|开播",n.text)
                and not re.fullmatch(r"\d{1,2}/\d{1,2}",n.text)):
            return n.text
    return ""


class IncompleteCopy(Blocked):
    """The detail could not supply a complete caption for this work."""


def read_work(phone,nodes,platform):
    parsed=detail(nodes,phone.size,platform)
    if platform=="xhs" and (not parsed or not parsed["body"]):
        phone.scroll()
        nodes=phone.page()
        parsed=detail(nodes,phone.size,platform)
    if not parsed or not parsed["body"]:
        raise IncompleteCopy("作品详情未读到正文")
    body=parsed["body"].strip()
    fold=FOLDED.search(body)
    controls={"展开","展开全文","更多正文"}
    caption=next((n for n in nodes if n.text==body and n.rid in BODY_IDS),None) or next((n for n in nodes if n.text==body),None)
    # Use a standalone expander only in the same caption block, never a comment.
    expand=None
    if caption and caption.parent:
        expand=next((n for n in caption.parent.descendants() if n.text in controls),None)
    if fold or expand:
        target=expand or caption
        if target is None:
            raise IncompleteCopy("正文已折叠，未找到展开控件")
        prefix=body[:fold.start()].rstrip() if fold else body
        xhs_video=platform=="xhs" and caption and caption.rid=="noteContentText"
        if xhs_video:
            x,y,w,h=caption.box
            phone.touch(x+w-min(48,w//8),y+h//2)
        else:
            phone.tap(target)
        nodes=phone.page()
        if platform=="douyin" and caption and not expand and video.douyin_detail(nodes) and any(n.text==body for n in nodes):
            x,y,w,h=caption.box
            phone.touch(x+w-min(w//8,48),y+h-min(h//4,32))
            nodes=phone.page()
        drawer=video.identifier(nodes,"g47") if platform=="douyin" else None
        if xhs_video:
            author=next((n for n in nodes if n.text==parsed["author"]),None)
            if not author or not any(n.text=="作者" and abs(n.center[1]-author.center[1])<45 for n in nodes):
                raise IncompleteCopy("展开的视频文案未标明原作者")
            # A video prints its date in this panel under the caption, which is the first entry; comments follow.
            below=sorted((n for n in nodes if author.box[1]<n.box[1]<author.box[1]+phone.size[1]*.3),key=lambda n:n.box[1])
            parsed["published"]=parsed["published"] or comments.note_date(below, footer_only=True)
            if not parsed["published"]:
                dumps.save("video-no-date",comments.footer_nodes(below)[:6],phone.size,author_box=list(author.box),on_screen=len(nodes))
            block=sorted((n for n in nodes if n.role=="TextView" and n.box[0]==author.box[0]
                          and 0<=n.box[1]-(author.box[1]+author.box[3])<100 and n.text),key=lambda n:n.box[1])
            text=block[0].text if block else ""
            compact=lambda v:re.sub(r"\s+","",v)
            matches=[text] if compact(text).startswith(compact(prefix)) and not FOLDED.search(text) else []
            phone.back()
            nodes=phone.page()
        elif drawer:
            owner=video.identifier(nodes,"g54")
            authored_prefix=re.sub(r"^第\s*\d+\s*集\s*[|｜]\s*","",prefix)
            if not owner or owner.text!=parsed["author"] or not drawer.text.startswith(authored_prefix):
                raise IncompleteCopy("展开面板的作者或文案与原帖不符")
            expanded=re.sub(r"\s{2,}(?:20\d{2}年)?\d{1,2}月\d{1,2}日$","",drawer.text).strip()
            matches=[expanded] if len(expanded)>len(authored_prefix) and not FOLDED.search(expanded) else []
            phone.back()
            nodes=phone.page()
        else:
            matches=[n.text for n in nodes if prefix and n.text.startswith(prefix)
                     and len(n.text)>len(prefix) and not FOLDED.search(n.text)]
        if not matches:
            raise IncompleteCopy("展开后仍未取得完整文案")
        body=max(matches,key=len).removesuffix("收起").rstrip()
        if platform!="xhs":
            parsed["title"]=body[:100]
    if not body or len(body)>=10000:
        raise IncompleteCopy("未能确认正文末尾")
    if platform=="xhs" and not parsed["title"]:
        parsed["title"]=body.splitlines()[0].split("#",1)[0].strip()[:100]
    parsed.update(body=body,body_complete=True)
    if platform=="xhs" and not parsed["published"]:
        # Not the result-card matcher: a title such as "11.24 秋招开了" is not a date.
        parsed["published"]=comments.note_date(nodes,(parsed["title"],body))
    return parsed,nodes


def work_url(text,platform):
    for url in re.findall(r"https://[^\s<>，。；【】]+",text):
        try:
            parsed=urlsplit(url)
            host=parsed.hostname or ""
            if parsed.username or parsed.password or parsed.port:
                continue
        except ValueError:
            continue
        if (any(host==suffix or host.endswith("."+suffix) for suffix in HOSTS[platform]) and parsed.path.strip("/")
            and "/user/" not in parsed.path and "/profile/" not in parsed.path):
            return url
    return ""


def permalink(phone,nodes,platform):
    # Use visible link controls or the platform's Copy Link action on this detail only.
    for n in nodes:
        if n.rid in ("share_url","permalink","work_url"):
            url=work_url(n.text,platform)
            if url:
                return url
    share=label(nodes,"分享","分享按钮","分享作品","分享笔记") or next((n for n in nodes if platform=="xhs" and n.rid=="moreOperateIV"),None)
    if platform=="douyin":
        share=next((n for n in nodes if re.fullmatch(r"分享[\d,.万亿wW]*，按钮",n.text)),share)
    if platform=="kuaishou":
        share=video.identifier(nodes,"forward_button") or share
    if not share:
        return ""
    phone.tap(share)
    menu=phone.page()
    copy=label(menu,"复制链接","拷贝链接")
    if platform=="kuaishou" and not copy:
        for _ in range(3):
            time.sleep(.5)
            menu=phone.page()
            copy=label(menu,"复制链接","拷贝链接")
            if copy:
                break
    if not copy and platform=="douyin" and label(menu,"分享给"):
        copy=video.find_horizontal(phone,{"分享链接","复制链接"},{"转发到日常","建群分享","保存本地","身边的人","举报"})
    if copy:
        phone.tap(copy)
        if platform=="douyin":
            for _ in range(5):
                if any(n.text.startswith("链接已复制成功") for n in phone.page()):
                    break
                time.sleep(.4)
            else:
                raise Blocked("已选择分享链接，抖音未确认复制成功")
        for _ in range(4):
            url=work_url(phone.copied_text(),platform)
            if url:
                break
            time.sleep(.4)
        if platform=="douyin":
            phone.back()
        return url
    if label(menu,"取消","分享给","分享到"):
        phone.back()
        return ""
    raise Blocked("分享菜单未识别，请返回作品详情后重试")


def douyin_profile_link(phone):
    """在已核对的抖音博主主页上复制主页分享链接（LIY-1103）：「更多」→「分享主页」→「复制链接」，读剪贴板。
    拿不到返回 ""，并保证回到这个主页（看得到「更多」）；读到的页面存一份 dump，方便真机上对菜单文字。"""
    def on_profile():
        return any(n.text=="更多" for n in phone.page())
    def back_to_profile():
        for _ in range(3):
            if on_profile():
                return
            phone.back()
            time.sleep(.4)
    more=next((n for n in phone.page() if n.text=="更多"),None)
    if not more:
        return ""
    try:
        phone.tap(more)
        menu=phone.page()
        entry=label(menu,"分享主页","分享名片","分享")
        if not entry:
            dumps.save("douyin-profile-menu",menu,phone.size)
            return ""
        phone.tap(entry)
        sheet=phone.page()
        copy=label(sheet,"复制链接","复制主页链接","分享链接")
        if not copy and label(sheet,"分享给"):
            copy=video.find_horizontal(phone,{"复制链接","分享链接"},{"转发到日常","建群分享","保存本地","身边的人","举报"})
        if not copy:
            dumps.save("douyin-profile-share",sheet,phone.size)
            return ""
        phone.tap(copy)
        for _ in range(6):
            text=phone.copied_text() or ""
            if "douyin.com" in text:
                return text.strip()[:500]
            time.sleep(.4)
        return ""
    finally:
        back_to_profile()


def card_likes(card,platform):
    """The number printed on a result card, None when the app shows it elsewhere."""
    if platform=="xhs":
        match=re.search(r",([\d,.]+[万亿wW]?)赞[，,]?$",card.text)
        return number(match[1]) if match else None
    return None


def collect(phone,job,items):
    platform,term=job["platform"],job["query"]
    key=job["author_id"]
    # 小红书 accounts are searched by nickname first, then by 小红书号 (LIY-941); douyin by its ID.
    lookup=term
    if job["kind"]=="author" and key and (platform=="douyin" or (platform=="xhs" and not has_nickname(term,key))):
        lookup=key
    finder=Finder(job)
    def open_results():
        search(phone,lookup,platform)
        nodes=phone.page()
        if label(nodes,*EMPTY):
            return nodes,"App 显示没有匹配结果"
        if platform=="douyin" and job["kind"]=="topic" and not video.douyin_cards(nodes,phone.size):
            video.open_douyin_topic_results(phone)
        if platform=="kuaishou" and job["kind"]=="topic" and not video.kuaishou_cards(nodes,phone.size):
            tabs.select_kuaishou_tab(phone,"视频")
            if label(phone.page(),*EMPTY):
                return nodes,"App 显示没有匹配作品"
        return nodes,""
    try:
        nodes,nothing=open_results()
    except Blocked as exc:
        if platform!="xhs" or str(exc) not in ("搜索输入框未取得焦点","未能进入搜索输入框","未识别到搜索入口，请将 App 切到首页后重试"):
            raise
        phone.check_lease()
        phone.d.app_stop(phone.app)
        nodes,nothing=open_results()
    listed_xhs=job["kind"]=="author" and platform=="xhs" and bool(key)
    if nothing and not listed_xhs:
        return {"status":"done","detail":nothing}
    if finder.arrange:
        finder.sorted=most_liked_android(phone,platform,lambda:bool(cards(phone.page(),phone.size,platform)),open_results,finder)
    author_name=""
    profile_fields={}
    author_fans=None
    fans=Fans()
    if listed_xhs:
        author_name,profile,shown,job["found_by"]=find_xhs_author(phone,key,term,nodes)
        profile_fields=xhs_profile.header(profile,author_name,shown)
        author_fans=fans.read(android_entries(profile))
    elif job["kind"]=="author":
        tab=label(nodes,"用户","找人","用户搜索")
        if not tab and platform=="douyin":
            tab=video.find_horizontal(phone,{"用户"},{"综合","商品","视频","图文","直播"})
        if tab:
            phone.tap(tab)
        elif platform=="kuaishou":
            tabs.select_kuaishou_tab(phone,"用户")
        else:
            raise Blocked("未识别到用户搜索标签")
        if job.get("company") and not key:
            checked={}
            def read_users():
                if platform=="xhs":
                    return xhs_company_users(phone,job["company"],checked)
                return video.open_video_author(phone,"",platform,whole_page=True,
                                               keep=lambda shown:related(shown,job["company"]),checked=checked)[1]
            matches=discover(read_users,phone.scroll,job["company"])
            if not matches:
                return {"status":"done","detail":"用户搜索中没有找到昵称匹配且可核对 ID 的账号"}
            return {"status":"select_author","candidates":matches}
        if platform in ("douyin","kuaishou"):
            author_name, found=video.open_video_author(phone,key,platform)
            if not key:
                return {"status":"select_author","candidates":[{"author_id":uid,"author":name} for uid,name in found.items()]}
            # The verified profile is still on screen.
            author_fans=fans.read(android_entries(phone.page()))
            if platform=="douyin":
                # LIY-1103：主页分享链接，同步时展开取 sec_uid（稳定账号 ID）。拿不到不挡采集，作品照采，推送时留着等补。
                link=douyin_profile_link(phone)
                if link:
                    profile_fields["profile_share_url"]=link
        else:
            # 小红书 without an ID: list the people and let the operator choose.
            accounts=candidates(phone.page(),platform)
            if not accounts:
                raise Blocked("用户结果未显示可核对的平台账号 ID")
            return {"status":"select_author","candidates":[{"author_id":k,"author":v[0]} for k,v in list(accounts.items())[:30]]}
    history=History(job)
    def return_to_list():
        phone.back()
        for _ in range(3):
            page=phone.page()
            if cards(page,phone.size,platform):
                return True
            if platform=="xhs" and key:
                if label(page,"已选定笔记") or any(same_id(account_id(n.text,platform),key) for n in page):
                    return True
                if label(page,"分享至","让大家听到你的声音","笔记正文") or any(n.rid in BODY_IDS for n in page):
                    phone.back()
                    continue
            time.sleep(.4)
        return False

    screen=job.get("screen")
    seen_cards=set()
    old_pages=set()
    tried=set()
    grid_seen=set()
    idle=0
    skipped=0
    attempts=0
    while len(items)<job["limit_n"] and idle<3 and attempts<finder.budget(job["limit_n"]*3+8) and not finder.finished() and not history.exhausted():
        nodes=phone.page()
        options=cards(nodes,phone.size,platform)
        if platform=="xhs" and key:
            # The date is under the thumbnail. Scroll partial rows fully into view first.
            options=[(card,name) for card,name in options if
                     card.box[1]+card.box[3]<phone.size[1]*.97 or published_label(card.descendants())]
        if screen and key and platform=="xhs":
            recent=[]
            page_keys=[]
            page_days=[]
            for card,writer in options:
                title=card.text
                if ",来自" in title and title.startswith(("笔记,","视频,")):
                    title=title.split(",",1)[1].rsplit(",来自",1)[0]
                day=day_of(published_label(card.descendants()))
                likes=card_likes(card,platform)
                seen_cards.add((title,day))
                page_keys.append(title)
                page_days.append(day)
                if day and not screen.recent(day):
                    continue
                screen.observe(title,day,likes)
                recent.append((card,writer))
            if page_days and all(day and day<screen.cutoff for day in page_days):
                old_pages.add(tuple(page_keys))
                if len(old_pages)>=2:
                    break
            elif page_days:
                old_pages.clear()
            if len(seen_cards)>150:
                break
            # Inspect the strongest visible cards first, plus a sample for hidden save counts.
            recent.sort(key=lambda pair:card_likes(pair[0],platform) or 0, reverse=True)
            options=[pair for i,pair in enumerate(recent) if i<2 or (card_likes(pair[0],platform) or 0)>=100]
        choice=next(((card,author) for card,author in options if ((card.text,author) not in tried if card.text and card.rid!="player_cover" else card.box not in grid_seen)),None)
        if not choice:
            if idle<2:
                phone.scroll()
                grid_seen.clear()
            idle+=1
            continue
        card,author=choice
        if card.text and card.rid!="player_cover":
            tried.add((card.text,author))
        else:
            grid_seen.add(card.box)
        card_date=published_label(card.descendants()) if platform=="xhs" else ""
        card_title=card.text
        if platform=="xhs" and card_title.startswith(("笔记,","视频,")) and ",来自" in card_title:
            card_title=card_title.split(",",1)[1].rsplit(",来自",1)[0]
        # Read before: skipped without counting against the search.
        if history.card(card_title,card_date,"" if key else author):
            idle=0
            continue
        if not finder.worth_opening(card_likes(card,platform),card_date):
            idle=0
            continue
        attempts+=1
        cover=android_cover(phone,card) if platform=="xhs" else None
        phone.tap(card)
        page=phone.page()
        form=work_format.format_labels((n.text for n in page),card.text)
        # A Xiaohongshu video shows its caption in this control; some phones give no other sign of the form.
        if platform=="xhs" and not form.get("media_type") and any(n.rid=="noteContentText" and n.text for n in page):
            form["media_type"]="视频"
        first_image=work_format.photo_crop(phone,page) if form.get("media_type")=="图文" else None
        try:
            parsed,page=read_work(phone,page,platform)
        except IncompleteCopy:
            skipped+=1
            if not return_to_list():
                raise Blocked("该篇正文未完整，返回后未识别到原作品列表")
            continue
        if platform=="xhs" and key:
            parsed["published"]=parsed["published"] or card_date or next((n.text for n in page if n.rid in ("publish_time","create_time","note_date")), "")
        if key and author_name and parsed["author"] and parsed["author"]!=author_name:
            raise Blocked("作品作者与已核对的主页昵称不同")
        if platform=="xhs" and parsed["likes"] is None:
            parsed["likes"]=card_likes(card,platform)
        if platform=="xhs" and parsed["likes"] is None:
            dumps.save("no-likes",page,phone.size,card=card.text[:300],media=form.get("media_type",""))
        if not finder.keep(parsed):
            if not return_to_list():
                raise Blocked("已保存读到的作品，返回后未识别到原结果列表")
            idle=0
            continue
        parsed.update(form,**work_format.read_cover(first_image))
        parsed["author"]=parsed["author"] or author or author_name
        if platform=="kuaishou" and not parsed["published"]:
            parsed["published"]=video.row_value(card,{"bottom_created_time"},{"cover_container"})
        parsed["author_id"]=key
        if history.work(parsed["title"],parsed["body"],parsed["published"]):
            if not return_to_list():
                raise Blocked("核对到已采作品，返回后未识别到原列表")
            idle=0
            continue
        parsed["url"]=permalink(phone,page,platform)
        if profile_fields:
            parsed.update(profile_fields)
        parsed["captured"]=int(time.time())
        if any((old["author"],old["body"],old["title"])==(parsed["author"],parsed["body"],parsed["title"]) for old in items):
            phone.back()
            idle+=1
            continue
        if cover:
            parsed["cover"]=cover
        # Read what readers ask under picture notes; a video keeps its comments in a drawer.
        # This comes before the author visit: coming back from a profile often lands on the result list.
        if platform=="xhs" and parsed.get("media_type")!="视频":
            try:
                seen={"published":parsed["published"]}
                parsed["hot_comments"]=comments.read(phone,(parsed["title"],parsed["body"]),note=seen)
                parsed["published"]=seen["published"]
                if not parsed["published"] and seen.get("above"):
                    dumps.save("note-no-date",seen["above"],phone.size)
                # The note has been scrolled, so the author is looked up on the screen as it is now.
                page=phone.page()
            except Blocked:
                raise
            except Exception:
                pass
        where="detail"
        if key:
            parsed["fans"]=author_fans
        elif platform=="xhs":
            parsed["fans"],where=visit_author(phone,page,parsed["author"],fans)
            parsed.update(fans.profiles.get(parsed["author"],{}))
        items.append(parsed)
        if where=="lost":
            raise Blocked("看完作者粉丝数后没能回到作品列表，已保存读到的作品")
        if len(items)<job["limit_n"] and where=="detail":
            if not return_to_list():
                raise Blocked("已保存读到的作品，返回后未识别到原结果列表")
        idle=0
    if finder.on and (items or finder.scanned):
        return finder.result(items,history.skipped)
    if history.skipped and (items or not skipped):
        return history.result(items)
    if screen and seen_cards and not items and not skipped:
        return {"status":"done","detail":"已检查主页可见作品"}
    if not items and skipped:
        raise Blocked(f"{skipped} 篇详情未能确认全文，请检查 App 中的笔记详情")
    if not items:
        raise Blocked("结果页未识别到可核对的作品卡片")
    message="达到采集上限" if len(items)>=job["limit_n"] else "已读取可识别的作品"
    if skipped:
        message+=f"，另有 {skipped} 篇未能确认全文"
    return {"status":"done","detail":message}
