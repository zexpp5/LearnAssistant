"""Run the generic collector and Android node as macOS login services."""
import argparse
import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = f"gui/{os.getuid()}"


def ctl(*args, **kwargs):
    return subprocess.run(["/bin/launchctl", *args], **kwargs)


def loaded(label):
    return ctl("print", f"{DOMAIN}/{label}", stdout=subprocess.DEVNULL,
               stderr=subprocess.DEVNULL).returncode == 0


def stop(label):
    if loaded(label):
        ctl("bootout", f"{DOMAIN}/{label}", check=True)


def start(label, args, log, environment, data_dir):
    service = f"{DOMAIN}/{label}"
    if loaded(label):
        ctl("kickstart", service, check=True)
        return
    plist_path = data_dir / f"{label}.plist"
    with plist_path.open("wb") as output:
        plistlib.dump({
            "Label": label,
            "ProgramArguments": list(map(str, args)),
            "WorkingDirectory": str(ROOT),
            "RunAtLoad": True,
            "KeepAlive": True,
            "EnvironmentVariables": {"PATH": os.environ["PATH"], **environment},
            "StandardOutPath": str(data_dir / log),
            "StandardErrorPath": str(data_dir / log),
        }, output)
    ctl("bootstrap", DOMAIN, str(plist_path), check=True)


def ready(url):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url + "/api/state", timeout=1) as response:
            return response.status == 200
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", default="auto")
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=Path(".local"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("CONTENT_PORT", "8793")))
    parser.add_argument("--auto-start", action="store_true")
    parser.add_argument("action", nargs="?", choices=("start", "stop", "stop-center"), default="start")
    args = parser.parse_args()

    if sys.platform != "darwin":
        parser.error("此后台入口需要 macOS")
    if not args.token_file.is_file():
        parser.error("找不到 --token-file 指定的节点配置")

    data_dir = args.data_dir.expanduser()
    if not data_dir.is_absolute():
        data_dir = (ROOT / data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    url = f"http://127.0.0.1:{args.port}"
    key = hashlib.sha256(f"{ROOT}\n{data_dir}\n{args.port}".encode()).hexdigest()[:12]
    center_label = "generic-collector." + key + ".center"
    phone_label = "generic-collector." + key + ".phone"
    scheduler_label = "generic-collector." + key + ".scheduler"

    if args.action != "start":
        if args.action == "stop-center":
            stop(scheduler_label)
            stop(center_label)
        else:
            stop(phone_label)
            stop(scheduler_label)
        return

    node = shutil.which("node")
    adb = shutil.which("adb") or str(Path.home() / "Library/Android/sdk/platform-tools/adb")
    if not node or not adb:
        parser.error("需要安装 Node.js 和 adb")
    import uiautomator2  # noqa: F401

    environment = {
        "CONTENT_DATA_DIR": str(data_dir),
        "CONTENT_PORT": str(args.port),
    }
    if not loaded(center_label):
        if ready(url):
            parser.error(f"已有工作台占用 {args.port}")
        start(center_label, [node, ROOT / "server.mjs"], "android-center.log", environment, data_dir)
    for _ in range(30):
        if ready(url):
            break
        time.sleep(.3)
    else:
        sys.exit(f"工作台启动失败，请查看 {data_dir / 'android-center.log'}")

    start(phone_label, [
        sys.executable, "-u", ROOT / "phone/node.py",
        "--center", url, "--serial", args.serial,
        "--state", data_dir / "node-state",
        "--token-file", args.token_file.resolve(), "--mute-media",
    ], "android-collector.log", environment, data_dir)

    if args.auto_start:
        start(scheduler_label, [
            sys.executable, "-u", ROOT / "scripts/auto_start.py", "--center", url,
        ], "android-scheduler.log", environment, data_dir)

    print("后台服务已启动，工作台地址：" + url)
    print("手机序列号：" + ("自动选择唯一在线设备" if args.serial == "auto" else args.serial))


if __name__ == "__main__":
    main()
