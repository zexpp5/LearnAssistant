"""Run the Android or iOS collection node for one selected physical device."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from device import Phone, Blocked
import evidence


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


class Center:
    def __init__(self,base):
        url=urllib.parse.urlsplit(base)
        local=url.hostname in ("127.0.0.1","::1","localhost")
        if (not url.hostname or url.username or url.password or url.path not in ("","/","/content","/content/") or url.query or url.fragment or
            not (url.scheme=="https" or local and url.scheme=="http")):
            raise ValueError("中心地址必须为 HTTPS，或本机回环 HTTP")
        self.base=base.rstrip("/")
        self.headers={"Content-Type":"application/json","Authorization":"Bearer "+os.environ["CONTENT_NODE_TOKEN"]}
        service=os.environ.get("CONTENT_SITE_ACCESS")
        if service and url.hostname.endswith(".chatgpt.site"):
            self.headers["OAI-Sites-Authorization"]="Bearer "+service
        self.opener=urllib.request.build_opener(NoRedirect())

    def post(self,path,payload):
        req=urllib.request.Request(self.base+"/api/phone/"+path,data=json.dumps(payload).encode(),headers=self.headers)
        with self.opener.open(req,timeout=3 if path=="heartbeat" else 30) as response:
            return json.load(response)


class Cancelled(Blocked):
    """Cancellation skips diagnostic capture and goes directly to device cleanup."""


def online_android_serials():
    adb = shutil.which("adb") or str(Path.home() / "Library/Android/sdk/platform-tools/adb")
    try:
        result = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Blocked("找不到 adb，无法等待 Android 手机") from exc
    if result.returncode:
        raise Blocked("adb 还没有启动")
    devices=[]
    for line in result.stdout.splitlines()[1:]:
        fields=line.split()
        if len(fields)>=2 and fields[1]=="device":
            devices.append(fields[0])
    return devices


def selected_android_serial(requested):
    if requested!="auto":
        return requested
    devices=online_android_serials()
    if len(devices)==1:
        return devices[0]
    if not devices:
        raise Blocked("等待已授权的 Android 手机通过 USB 连接")
    raise Blocked("检测到多台 Android 手机，请改用 --serial 指定设备")


def stop_device(phone,platform):
    try:
        phone.stop_collection(platform)
        return {"device_stopped":True,"stop_error":""}
    except Exception as exc:
        return {"device_stopped":False,"stop_error":(type(exc).__name__+"："+str(exc))[:250]}


def flush(center,outbox,phone=None):
    payload=json.loads(outbox.read_text(encoding="utf8"))
    if payload.get("device_stopped") is False:
        if phone is None:
            raise Blocked("等待连接手机以停止播放")
        payload.update(stop_device(phone,payload["platform"]))
        outbox.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf8")
    try:
        reply=center.post("finish",payload)
    except urllib.error.HTTPError as exc:
        if exc.code!=409:
            raise
        print("原执行凭据已过期，保留本次采集供本机核对",flush=True)
        outbox.replace(outbox.with_name("expired-"+payload["lease"]+".json"))
        return
    if isinstance(reply,dict) and reply.get("device_stop_pending"):
        raise Blocked("采集已中断，等待手机退出采集 App："+payload.get("stop_error",""))
    outbox.unlink()
    print(f"{payload['status']} · {len(payload['items'])} 条 · {payload.get('detail','')}",flush=True)


def failure(exc):
    text=" ".join(str(exc).split())[:120]
    return "设备读取失败："+type(exc).__name__+("（"+text+"）" if text else "")+"，请检查手机连接和当前页面"


def run_collect(phone,job,items,collect):
    """One explicit start is one attempt. A device failure requires another start click."""
    try:
        return collect(phone,job,items)
    except Cancelled as exc:
        return {"status":"blocked","detail":str(exc)[:500]}
    except Blocked as exc:
        evidence.save(phone,job,str(exc)[:500])
        return {"status":"blocked","detail":str(exc)[:500]}
    except Exception as exc:
        print("设备读取异常",type(exc).__name__,str(exc)[:200],file=sys.stderr,flush=True)
        evidence.save(phone,job,failure(exc))
        return {"status":"blocked","detail":failure(exc)}


def execute(phone,center,job,outbox,collect):
    identity={"id":job["id"],"lease":job["lease"]}
    stopped=threading.Event()
    lost=threading.Event()
    cleanup_lock=threading.Lock()
    cleanup={}
    def close_app():
        with cleanup_lock:
            if not cleanup.get("device_stopped"):
                cleanup.update(stop_device(phone,job["platform"]))
        return cleanup
    def cancel():
        lost.set()
        close_app()
    def pulse():
        while not stopped.wait(1):
            try:
                center.post("heartbeat",identity)
            except urllib.error.HTTPError as exc:
                if exc.code in (401,403,409):
                    cancel()
                    return
            except OSError:
                cancel()
                return
    def check():
        if lost.is_set():
            raise Cancelled("采集已停止或连接中断，请在界面手动开始")
        # Check synchronously before every device action; never continue through a network outage.
        try:
            center.post("heartbeat",identity)
        except OSError:
            cancel()
            raise Cancelled("采集已停止或连接中断，请在界面手动开始")
    phone.check_lease=check
    thread=threading.Thread(target=pulse,daemon=True)
    thread.start()
    items=[]
    screen=None
    if job.get("quality") and job.get("author_id"):
        from history import Screening
        screen=Screening(job)
        job={**job,"screen":screen,"limit_n":min(60,max(12,job["limit_n"]*2))}
    try:
        result=run_collect(phone,job,items,collect)
    finally:
        stopped.set()
        thread.join(32)
        phone.check_lease=lambda:None
    # A task is not finished on the device while its video is still playing.
    close_app()
    if screen:
        screen.finish(items,result)
    if job.get("found_by"):
        # How the 小红书 account was found: "name" (by nickname) or "id" (by 小红书号).
        result={**result,"found_by":job["found_by"]}
    pending=outbox.with_suffix(".tmp")
    pending.write_text(json.dumps({**identity,**result,**cleanup,"platform":job["platform"],"items":items},ensure_ascii=False),encoding="utf8")
    pending.replace(outbox)
    flush(center,outbox,phone)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--center",required=True)
    parser.add_argument("--serial",default="auto",help="设备序列号，默认自动选择唯一在线 Android 手机")
    parser.add_argument("--device-os",choices=("android","ios"),default="android")
    parser.add_argument("--ios-xctestrun",type=Path,help="为选定的 iPhone 启动已签名的 WebDriverAgent")
    parser.add_argument("--mute-media",action="store_true",help="安卓采集开始时静音媒体")
    parser.add_argument("--token-file",type=Path,help="从本机 JSON 文件读取节点 token")
    parser.add_argument("--once",action="store_true")
    parser.add_argument("--state",type=Path,default=Path.home()/".content-research-node")
    args=parser.parse_args()
    if args.token_file:
        os.environ["CONTENT_NODE_TOKEN"]=json.loads(args.token_file.read_text(encoding="utf8"))["token"]
    if args.device_os=="ios":
        from ios_device import IOSPhone
        from ios_collect import collect_ios as collect
        def connect():
            return IOSPhone(args.serial,args.ios_xctestrun)
    else:
        from collect import collect
        def connect():
            return Phone(selected_android_serial(args.serial),mute_media=args.mute_media)
    center=Center(args.center)
    # One outbox per center, credential and phone. Avoid mixing users after re-pairing.
    import hashlib
    identity=hashlib.sha256((center.base+"\n"+center.headers["Authorization"]+"\n"+args.serial).encode()).hexdigest()[:24]
    os.umask(0o077)
    folder=args.state/identity
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    outbox=folder/"pending.json"
    # A single active process owns this phone on this computer.
    import tempfile
    lock_id=hashlib.sha256(args.serial.encode()).hexdigest()[:24]
    lock=open(Path(tempfile.gettempdir())/("content-research-"+lock_id+".lock"),"a+b")
    if os.name=="nt":
        import msvcrt
        lock.seek(0)
        lock.write(b"0")
        lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    phone=None
    session=None
    while True:
        try:
            if phone is None:
                phone=connect()
                session=uuid.uuid4().hex
            if outbox.exists():
                flush(center,outbox,phone)
            installed=phone.installed()
            response=center.post("claim",{"platforms":installed,"session":session})
            if response.get("stop"):
                request=response["stop"]
                result=stop_device(phone,request["platform"])
                center.post("stopped",{**request,**result})
                if not result["device_stopped"]:
                    raise Blocked("等待手机停止播放："+result["stop_error"])
            elif response["job"]:
                execute(phone,center,response["job"],outbox,collect)
        except urllib.error.HTTPError as exc:
            print("中心返回 HTTP",exc.code,file=sys.stderr,flush=True)
            if args.once or exc.code in (400,401,403,404,415):
                return 1
        except Exception as exc:
            phone=None
            print("连接失败",str(exc) if isinstance(exc,Blocked) else type(exc).__name__,file=sys.stderr,flush=True)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(6)


if __name__=="__main__":
    raise SystemExit(main())
