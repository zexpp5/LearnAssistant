"""XCTest device connection through the selected iPhone's CoreDevice tunnel."""
import json
import ipaddress
import re
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

from device import Blocked

XHS = "com.xingin.discover"
DOUYIN = "com.ss.iphone.ugc.Aweme"
KUAISHOU = "com.jiangjia.gif"


def visible(root, kind=None):
    tag = "XCUIElementType" + kind if kind else None
    return [e for e in root.iter() if e.get("visible") == "true" and (not tag or e.tag == tag)]


def named(root, text, kind=None):
    return next((e for e in visible(root, kind) if text in (e.get("label"), e.get("name"))), None)


def bounds(e):
    return tuple(int(float(e.get(k, 0))) for k in ("x", "y", "width", "height"))


class IOSPhone:
    def __init__(self, serial, runner=None):
        self.serial = serial
        self.check_lease = lambda: None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.sid = None
        self.app = None
        details = self.device_info("details")
        address = re.search(r"(?:Tunnel IP Address|tunnelIPAddress):\s*(\S+)", details)
        if not address:
            raise Blocked("真机隧道未就绪，请解锁并在 Xcode 中确认已配对")
        ip = ipaddress.ip_address(address[1])
        self.base = "http://" + (f"[{ip}]" if ip.version == 6 else str(ip)) + ":8100"
        try:
            self.request("/status", timeout=3)
        except (OSError, urllib.error.URLError):
            if not runner:
                raise Blocked("WebDriverAgent 未运行，请启动已签名的测试驱动或指定 --ios-xctestrun")
            self.proc = subprocess.Popen(["xcodebuild", "test-without-building", "-xctestrun", str(runner),
                                          "-destination", "id=" + serial, "-parallel-testing-enabled", "NO"])
            for _ in range(60):
                time.sleep(1)
                if self.proc.poll() is not None:
                    raise Blocked("WebDriverAgent 启动失败，请检查 Xcode 签名及设备解锁状态")
                try:
                    self.request("/status", timeout=2)
                    break
                except OSError:
                    continue
            else:
                self.proc.terminate()
                raise Blocked("等待 WebDriverAgent 启动超时")
        self.checked = 0
        self.platforms = []

    def device_info(self, command, *args):
        return subprocess.check_output(["xcrun", "devicectl", "device", "info", command,
                                        "--device", self.serial, "--timeout", "15", *args], text=True, timeout=22)

    def installed(self):
        if not self.checked or time.monotonic() - self.checked > 60:
            self.request("/status", timeout=4)
            apps = set(self.device_info("apps", "--include-all-apps").split())
            self.platforms = [key for key, bundle in (("xhs", XHS), ("douyin", DOUYIN), ("kuaishou", KUAISHOU)) if bundle in apps]
            self.checked = time.monotonic()
        return self.platforms

    def request(self, path, data=None, timeout=25):
        req = urllib.request.Request(self.base + path, data=json.dumps(data).encode() if data is not None else None,
                                     headers={"Content-Type": "application/json"})
        with self.opener.open(req, timeout=timeout) as resp:
            return json.load(resp)["value"]

    def session(self, path, data=None):
        self.check_lease()
        return self.request("/session/" + self.sid + path, data)

    def activate(self, bundle):
        self.check_lease()
        if self.request("/wda/locked"):
            raise Blocked("请在 iPhone 上解锁后重试")
        self.app = bundle
        caps = {"bundleId": bundle, "shouldWaitForQuiescence": False}
        self.check_lease()
        self.sid = self.request("/session", {"capabilities": {"alwaysMatch": caps}})["sessionId"]
        size = self.session("/window/size")
        self.w, self.h = size["width"], size["height"]

    def stop_collection(self,platform):
        """Termination is cleanup, so it must remain available after the lease is cancelled."""
        bundle={"xhs":XHS,"douyin":DOUYIN,"kuaishou":KUAISHOU}[platform]
        if not self.sid:
            self.sid=self.request("/session",{"capabilities":{"alwaysMatch":{}}})["sessionId"]
        self.request("/session/"+self.sid+"/wda/apps/terminate",{"bundleId":bundle})
        state=self.request("/session/"+self.sid+"/wda/apps/state",{"bundleId":bundle})
        if state not in (0,1):
            raise Blocked("未能确认 iPhone 上的采集 App 已退出")

    def guard(self):
        self.check_lease()
        if self.session("/wda/activeAppInfo").get("bundleId") != self.app:
            raise Blocked("目标 App 已离开前台，请检查 iPhone 上是否有系统提示")

    def page(self):
        self.guard()
        root = ET.fromstring(self.session("/source"))
        prompts = {"请输入验证码", "验证码登录", "手机号登录", "安全验证", "同意并登录"}
        if any(e.get("label") in prompts for e in visible(root)):
            raise Blocked("请在 iPhone 上完成登录或验证后重试")
        return root

    def gesture(self, x, y, end=None):
        self.guard()
        steps = [{"type":"pointerMove","duration":0,"x":x,"y":y},{"type":"pointerDown","button":0}]
        if end:
            steps.append({"type":"pointerMove","duration":420,"x":end[0],"y":end[1]})
        steps.append({"type":"pointerUp","button":0})
        self.session("/actions", {"actions":[{"type":"pointer","id":"finger","parameters":{"pointerType":"touch"},
                                               "actions":steps}]})
        time.sleep(.55)

    def tap(self, el):
        x,y,w,h = bounds(el)
        if not w or not h or not (0 <= x+w//2 < self.w and 0 <= y+h//2 < self.h):
            raise Blocked("目标控件不在可操作区域")
        self.gesture(x+w//2,y+h//2)

    def scroll(self):
        self.gesture(self.w//2,int(self.h*.81),(self.w//2,int(self.h*.37)))

    def screenshot(self):
        import base64, io
        from PIL import Image
        self.guard()
        return Image.open(io.BytesIO(base64.b64decode(self.request("/screenshot"))))

    def screenshot_to(self, path):
        self.screenshot().save(str(path))

    def full_value(self, name):
        self.guard()
        ref=self.session("/element",{"using":"accessibility id","value":name})
        eid=ref.get("ELEMENT") or ref["element-6066-11e4-a52e-4f735466cecf"]
        return self.session("/element/"+eid+"/attribute/value") or ""

    def enter(self, value, clear=False):
        self.guard()
        if clear:
            el = self.session("/element", {"using":"predicate string","value":
                "visible == 1 AND type IN {'XCUIElementTypeTextView','XCUIElementTypeSearchField','XCUIElementTypeTextField'}"})
            element = el.get("ELEMENT") or el["element-6066-11e4-a52e-4f735466cecf"]
            self.session("/element/"+element+"/clear", {})
        self.session("/wda/keys", {"value": list(value)})
