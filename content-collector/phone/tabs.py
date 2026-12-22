"""Read Kuaishou's two image-rendered search tabs inside their accessibility bounds."""
from functools import lru_cache
from pathlib import Path
from statistics import median

from PIL import Image, ImageChops, ImageStat

from device import Blocked


def shape(cell):
    gray = cell.convert("L")
    if min(gray.size) < 8:
        return None
    # App themes invert foreground/background. Use both upper corners as the ground.
    corners = [gray.getpixel((x,2)) for x in (1,gray.width//2,gray.width-2)]
    back = median(corners)
    ink = gray.point(lambda pixel: 255 if abs(pixel-back) > 64 else 0)
    runs = []
    for y in range(ink.height):
        if ink.crop((0,y,ink.width,y+1)).getbbox():
            if not runs or y != runs[-1][1]:
                runs.append([y,y+1])
            else:
                runs[-1][1] += 1
    if not runs:
        return None
    # Keep the letters and omit the separate underline of the selected tab.
    top,bottom = max(runs,key=lambda r:r[1]-r[0])
    letters = ink.crop((0,top,ink.width,bottom))
    box = letters.getbbox()
    if not box or not 1.5 < (box[2]-box[0])/letters.height < 2.9:
        return None
    return letters.crop(box).resize((40,22),Image.Resampling.BILINEAR).point(lambda v:255 if v>=128 else 0)


@lru_cache(maxsize=2)
def reference(label):
    filename = {"视频":"kuaishou-video.png","用户":"kuaishou-user.png"}[label]
    with Image.open(Path(__file__).with_name(filename)) as image:
        return image.convert("L").resize((40,22),Image.Resampling.BILINEAR).point(lambda v:255 if v>=128 else 0)


def match_tab(image, cells, label):
    target = reference(label)
    scores = []
    for node in cells:
        x,y,w,h = node.box
        current = shape(image.crop((x,y,x+w,y+h)))
        if current is None:
            continue
        intersection = ImageStat.Stat(ImageChops.darker(current,target)).sum[0]
        union = ImageStat.Stat(ImageChops.lighter(current,target)).sum[0]
        if union:
            scores.append((intersection/union,node))
    scores.sort(key=lambda pair:pair[0],reverse=True)
    if scores and scores[0][0]>=.65 and (len(scores)==1 or scores[0][0]-scores[1][0]>=.08):
        return scores[0][1]
    return None


def select_kuaishou_tab(phone,label):
    import video
    for attempt in range(3):
        nodes=phone.page()
        band=next((n for n in nodes if n.rid=="tabs" and n.role=="HorizontalScrollView"),None)
        if not band:
            break
        cells=[child for mid in band.children for child in mid.children
               if child.role=="View" and child.box[2]>band.box[3]*.72]
        if not cells:
            break
        phone.guard()
        match=match_tab(phone.d.screenshot(),cells,label)
        if match:
            phone.tap(match)
            return
        if attempt<2:
            video.swipe_left(phone,band)
    raise Blocked("未能在快手搜索标签栏核对“"+label+"”")
