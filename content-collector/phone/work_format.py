"""Classify presentation from the app's labels and the actual first image, not the caption."""
import io
import json
import re
import shutil
import subprocess
from pathlib import Path

PHOTO = re.compile(r"^(?:图片|照片)[,，、 ]*第\s*(\d+)\s*张[,，、 ]*共\s*(\d+)\s*张")
COVER = Path(__file__).with_name('ios_screen.swift')


def format_labels(labels, card=''):
    labels=list(labels)
    photos=[m for text in labels if (m:=PHOTO.match(text))]
    result={}
    if photos:
        result['media_type']='图文'
        if len({m[2] for m in photos})==1:
            result['image_count']=int(photos[0][2])
    elif any(t in ('纯文字笔记','文字作品','纯文字作品') for t in labels):
        result['media_type']='纯文字'
    elif card.startswith(('视频,','视频，')) or any(t in ('暂停视频','播放视频','视频播放器','视频进度条') for t in labels):
        result['media_type']='视频'
    elif any(t in ('图文笔记','图文作品') for t in labels):
        result['media_type']='图文'
    for t in labels:
        m=re.fullmatch(r'(?:视频)?总时长[ ：:]*(\d{1,3}):([0-5]\d)',t)
        if m:
            result['duration_seconds']=int(m[1])*60+int(m[2]);break
        # Xiaohongshu's seek bar: "已播放到0分4秒，共1分17秒".
        m=re.fullmatch(r'已播放到.*[，,]\s*共(?:(\d+)时)?(?:(\d+)分)?(\d+)秒',t)
        if m:
            result['duration_seconds']=int(m[1] or 0)*3600+int(m[2] or 0)*60+int(m[3])
            result.setdefault('media_type','视频');break
    return result


def cover_excerpt(text):
    # The workbench counts UTF-16 units; an emoji can use two.
    return text.encode('utf-16-le')[:640].decode('utf-16-le', errors='ignore')


def cover_words(boxes):
    lines=[b for b in boxes if not b.get('rail') and len(re.sub(r'[^\w]','',b['text']))>=2]
    large=any(b['h']>=.055 and b['w']>=.20 for b in lines)
    return {'cover_style':'醒目大字' if large else '含普通文字' if lines else '未识别到文字',
            'cover_text':cover_excerpt(' / '.join(b['text'] for b in lines))}


def photo_crop(phone,page):
    el=next((n for n in page if (m:=PHOTO.match(n.text)) and int(m[1])==1),None)
    if not el or not hasattr(phone,'d') or not shutil.which('xcrun'): return None
    x,y,w,h=el.box
    if w<120 or h<120 or x<0 or y<0 or x+w>phone.size[0] or y+h>phone.size[1]: return None
    try:
        image=phone.d.screenshot().crop((x,y,x+w,y+h))
        image.thumbnail((900,1200))
        return image
    except (OSError,RuntimeError):
        return None


def read_cover(image):
    if image is None: return {}
    buf=io.BytesIO();image.save(buf,format='PNG')
    try:
        run=subprocess.run(['xcrun','swift',str(COVER),'cover'],input=buf.getvalue(),capture_output=True,timeout=15,check=True)
        return cover_words(json.loads(run.stdout))
    except (OSError,subprocess.SubprocessError,ValueError):
        return {}
