"""Read the public Douyin playback overlay locally without transcribing the caption."""
import base64
import json
import re
import subprocess
import time
from pathlib import Path

from device import Blocked
from ios_device import DOUYIN

OCR = Path(__file__).with_name("ios_screen.swift")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?[万亿wW]?")
PUBLISHED = re.compile(r"(?:20\d\d年)?\d{1,2}月\d{1,2}日|\d+(?:分钟|小时|天)前|昨天|前天|刚刚")


def foreground(phone):
    phone.check_lease()
    if phone.session("/wda/apps/state", {"bundleId": DOUYIN}) != 4:
        raise Blocked("抖音已离开前台，已暂停读取")


def screen(phone):
    foreground(phone)
    data = base64.b64decode(phone.request("/screenshot"))
    result = subprocess.run(["xcrun", "swift", str(OCR)], input=data, capture_output=True, timeout=90)
    if result.returncode:
        raise Blocked("无法调用 Mac 上的 Vision 读取抖音播放页")
    return json.loads(result.stdout)


def compact(text):
    return "".join(ch.lower() for ch in text if ch.isalnum())


def same_post(boxes, author, body):
    text = "".join(compact(b["text"]) for b in boxes if not b["rail"] and b["y"]>.28)
    start = compact(body)[:22]
    width = min(6,len(start))
    return bool(width and compact(author) in text and
                any(start[i:i+width] in text for i in range(len(start)-width+1)))


def counts(boxes, like_count):
    from ios_douyin import metric
    numbers = sorted((b["y"], metric(b["text"])) for b in boxes if b["rail"]
                     and NUMBER.fullmatch(b["text"]) and .06 < b["x"]+b["w"]/2 < .9)
    # The cropped right-hand toolbar exposes likes, comments, saves and shares
    # at equal vertical intervals. Check all four and anchor on the card count.
    rows = []
    for i in range(len(numbers)-3):
        four = numbers[i:i+4]
        gaps = [four[j+1][0]-four[j][0] for j in range(3)]
        if four[0][1] == like_count and min(gaps)>.09 and max(gaps)<.2 and max(gaps)-min(gaps)<.022:
            rows.append((four[1][1], four[2][1], four[3][1]))
    return rows[0] if len(rows)==1 else (None,None,None)


def date_at_tail(boxes, body):
    lines = [b["text"] for b in sorted(boxes, key=lambda b:b["y"]) if not b["rail"]]
    tail = compact(body)[-7:]
    if len(tail)<3:
        return ""
    for i, line in enumerate(lines):
        match = PUBLISHED.search(line)
        if match and tail in compact("".join(lines[max(0,i-1):i])+line[:match.start()])[-35:]:
            return match[0]
    return ""


def button(boxes, label):
    return next((b for b in boxes if not b["rail"] and b["text"]==label
                 and .3<b["y"]<.94 and b["w"]<.23), None)


def tap_screen(phone, x, y):
    foreground(phone)
    phone.session("/wda/tap", {"x":int(x), "y":int(y)})
    time.sleep(.45)


def enrich(phone, card, author, body, likes):
    phone.tap(card)
    # Playback can keep XCTest's app snapshot busy for over a minute. Anchor
    # screen coordinates on the system window while checking the target's state.
    phone.session("/appium/settings", {"settings":{"defaultActiveApplication":"com.apple.springboard", "waitForIdleTimeout":0, "animationCoolOffTimeout":0}})
    comments = saves = shares = None
    date = ""
    try:
        time.sleep(.6)
        boxes = screen(phone)
        if not same_post(boxes, author, body):
            boxes = screen(phone)
        if same_post(boxes, author, body):
            comments, saves, shares = counts(boxes, likes)
            if saves is None:
                another = screen(phone)
                if same_post(another,author,body):
                    comments, saves, shares = counts(another, likes)
                    boxes = another
            expand = button(boxes, "展开")
            if expand:
                tap_screen(phone, (expand["x"]+expand["w"]/2)*phone.w, (expand["y"]+expand["h"]/2)*phone.h)
                sheet = screen(phone)
                if same_post(sheet,author,body):
                    date = date_at_tail(sheet, body)
                # The author/caption sheet covers the lower part of the video.
                if date or (button(sheet,"展开") is None and any("相关推荐" in b["text"] for b in sheet)):
                    tap_screen(phone, phone.w*.18, phone.h*.19)
            else:
                # Plain captions show the publication date on the author's row.
                for box in boxes:
                    text = box["text"]
                    if not box["rail"] and compact(author) in compact(text) and (m:=PUBLISHED.search(text)):
                        again = screen(phone)
                        if any(compact(author) in compact(b["text"]) and m[0] in b["text"] for b in again):
                            date = m[0]
                        break
        # Use the standard left-edge back gesture; it cannot like/follow a post.
        foreground(phone)
        phone.session("/actions", {"actions":[{"type":"pointer","id":"back","parameters":{"pointerType":"touch"},
            "actions":[{"type":"pointerMove","duration":0,"x":1,"y":int(phone.h*.49)},
                       {"type":"pointerDown","button":0},
                       {"type":"pointerMove","duration":350,"x":int(phone.w*.84),"y":int(phone.h*.49)},
                       {"type":"pointerUp","button":0}]}]})
        time.sleep(.5)
    finally:
        phone.session("/appium/settings", {"settings":{"defaultActiveApplication":"auto"}})
    return comments, saves, shares, date
