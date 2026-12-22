"""Android driver for a single explicitly selected, logged-in phone."""
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass

APPS = {"xhs":"com.xingin.xhs", "douyin":"com.ss.android.ugc.aweme", "kuaishou":"com.smile.gifmaker"}
# Seconds to wait for the target app to come to the front after a start, and after a brief interruption.
FOREGROUND_WAIT = 8
GUARD_WAIT = 2


class Blocked(Exception):
    """The foreground or page needs operator attention."""


@dataclass(eq=False)
class Element:
    text: str
    role: str
    rid: str
    box: tuple
    parent: object
    children: list

    @property
    def center(self):
        x,y,w,h=self.box
        return x+w//2,y+h//2

    def descendants(self):
        yield self
        for child in self.children:
            yield from child.descendants()


def parse(xml, app):
    nodes=[]
    def walk(raw,parent):
        if raw.get("package") and raw.get("package")!=app:
            return
        bounds=re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]",raw.get("bounds",""))
        box=(0,0,0,0)
        if bounds:
            x,y,x2,y2=map(int,bounds.groups())
            box=(x,y,x2-x,y2-y)
        text=(raw.get("text") or raw.get("content-desc","")).strip()
        node=Element(text,raw.get("class","").rsplit(".",1)[-1],raw.get("resource-id","").split("/")[-1],box,parent,[])
        if parent:
            parent.children.append(node)
        nodes.append(node)
        for child in raw:
            walk(child,node)
    walk(ET.fromstring(xml),None)
    return [n for n in nodes if n.box[2]>0 and n.box[3]>0]


class Phone:
    def __init__(self,serial,*,mute_media=False):
        import uiautomator2
        self.mute_media=mute_media
        self.serial=serial
        self.d=uiautomator2.connect(serial)
        self.size=self.d.window_size()
        self.check_lease=lambda:None
        self.app=None

    def installed(self):
        ids=set(self.d.app_list())
        return [name for name,package in APPS.items() if package in ids]

    def activate(self,platform):
        self.app=APPS[platform]
        self.check_lease()
        if self.mute_media:
            reply=self.d.shell(["cmd","media_session","volume","--stream","3","--set","0"])
            if reply.exit_code or "error" in reply.output.lower():
                raise Blocked("无法将媒体音量调到零，请检查手机媒体音量")
        # A cold start with a splash ad can take several seconds; start once more before giving up.
        for wait in (FOREGROUND_WAIT,FOREGROUND_WAIT):
            self.check_lease()
            self.d.app_start(self.app)
            if self.wait_foreground(wait):
                return
        self.guard()

    def foreground(self):
        try:
            return self.d.app_current().get("package")==self.app
        except Exception:
            return False

    def wait_foreground(self,seconds):
        deadline=time.monotonic()+seconds
        while True:
            time.sleep(.5)
            self.check_lease()
            if self.foreground():
                return True
            if time.monotonic()>=deadline:
                return False

    def guard(self):
        self.check_lease()
        # A toast, a permission sheet or a transition can take the foreground for a moment.
        if not self.foreground() and not self.wait_foreground(GUARD_WAIT):
            raise Blocked("目标 App 未在前台，请检查手机是否解锁、是否出现系统提示")

    def stop_collection(self,platform):
        """End playback in this task's app without tapping or reopening anything."""
        package=APPS[platform]
        self.d.app_stop(package)
        state=self.d.shell(["pidof",package])
        if state.exit_code not in (0,1) or state.output.strip():
            raise Blocked("未能确认采集 App 已退出，请检查手机")

    def reconnect(self):
        """The uiautomator service on the phone sometimes drops; a fresh connection usually recovers it."""
        import uiautomator2
        self.d=uiautomator2.connect(self.serial)
        self.size=self.d.window_size()

    def page(self):
        self.guard()
        nodes=parse(self.d.dump_hierarchy(),self.app)
        markers=("验证码登录","手机号登录","一键登录","安全验证","拖动滑块","向右滑动","请输入验证码","同意并登录","在线设备数量已达上限","网络好像断了","登录后查看")
        for n in nodes:
            if len(n.text)<=45 and any(s in n.text for s in markers):
                raise Blocked("页面需要本人处理：" + n.text)
        return nodes

    def raw_page(self):
        """The raw node tree, for failure evidence only. No foreground check: the failed screen is what we want."""
        return self.d.dump_hierarchy()

    def screenshot_to(self,path):
        self.d.screenshot(str(path))

    def tap(self,node):
        self.touch(*node.center)

    def touch(self,x,y):
        self.guard()
        self.check_lease()
        self.d.click(x,y)
        time.sleep(.8)

    def enter(self,value):
        self.guard()
        field=self.d(className="android.widget.EditText",focused=True)
        if not field.exists:
            raise Blocked("搜索输入框未取得焦点")
        self.check_lease()
        field.set_text(value)
        if field.get_text() not in (value,"搜索, "+value,"搜索，"+value):
            raise Blocked("输入框中的关键词与任务不一致")
        submit=next((n for n in self.page() if n.text=="搜索" and n.box[0]>self.size[0]*.7 and n.box[1]<self.size[1]*.22),None)
        if submit:
            self.tap(submit)
        else:
            self.check_lease()
            self.d.press("enter")
        time.sleep(1.5)

    def scroll(self):
        self.guard()
        w,h=self.size
        self.check_lease()
        self.d.swipe(w//2,int(h*.79),w//2,int(h*.36),duration=.45)
        time.sleep(.8)

    def back(self):
        self.guard()
        self.check_lease()
        self.d.press("back")
        time.sleep(.8)

    def copied_text(self):
        self.guard()
        return self.d.clipboard or ""
