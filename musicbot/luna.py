"""Private card skin. Window controls adapted from XP.css (see assets/luna/LICENSE.txt).
Bliss: bartekl1/windows-ui-assets, Wallpapers/Windows XP/Desktop.
"""
import io
from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageOps, ImageColor, ImageFont
from . import cards

ASSETS = Path(__file__).with_name("assets") / "luna"
PAPER = "#ece9d8"


def gradient(d, x, y, w, h, stops):
    for (a, c), (b, e) in zip(stops, stops[1:]):
        start, end = round(a*(h-1)), round(b*(h-1))
        colors = list(zip(ImageColor.getrgb(c), ImageColor.getrgb(e)))
        for i in range(start, end+1):
            t = (i-start)/max(1, end-start)
            d.line((x,y+i,x+w-1,y+i), tuple(round(l+(r-l)*t) for l,r in colors))


@lru_cache(maxsize=48)
def font(size, bold=False):
    f = ImageFont.truetype(str(ASSETS/("tahomabd.ttf" if bold else "tahoma.ttf")),size)
    f.fallback_weight = 700 if bold else 500
    return f


@lru_cache(maxsize=20)
def asset(name):
    with Image.open(ASSETS/(name+".png")) as im:
        return im.convert("RGBA")


def icon_at(im, name, x, y, size):
    cards._paste(im, asset(name).resize((size,size),Image.Resampling.LANCZOS),(x,y))


def label(d, x, y, value, size, width, color="#101010", bold=False, shadow=None):
    f = font(size,bold)
    value = cards._fit(d, str(value or ""), f, width)
    if shadow:
        d.text((x+2,y+2),value,font=f,anchor="lm",fill=shadow)
    d.text((x,y),value,font=f,anchor="lm",fill=color)


APPS = {"WindowsMediaPlayer9":"Windows Media Player", "MSNMessenger":"MSN Messenger",
        "GraphView":"Диспетчер задач", "UserAccounts":"Учётные записи",
        "Notepad":"Блокнот", "WMPLibrary":"Библиотека мультимедиа"}


def desktop(size, app, status, lyrics=False):
    w,h = size
    with Image.open(ASSETS/"Bliss.bmp") as photo:
        im = ImageOps.fit(photo.convert("RGB"), size, centering=(.5,.57))
    d = cards.Draw(im)
    y = h-52
    task = asset("task")
    im.paste(task.crop((0,0,578,52)),(0,y))
    im.paste(task.crop((580,0,582,52)).resize((w-777,52)),(578,y))
    im.paste(task.crop((1001,0,1200,52)),(w-199,y))
    icon_at(im,app,185,y+9,34)
    label(d,228,y+25,APPS[app],23,330,"white")
    if lyrics:
        im.paste(task.crop((170,0,573,52)),(573,y))
        icon_at(im,"Notepad",589,y+9,34)
        label(d,632,y+25,"Текст песни — Блокнот",23,327,"white")
    label(d,w-100,y+25,status,22,95,"white")
    return im


def window(im,x,y,w,h,title,icon=None):
    d = cards.Draw(im,"RGBA")
    d.rounded_rectangle((x+4,y+7,x+w+5,y+h+7),12,(0,0,0,65))
    d.rounded_rectangle((x,y,x+w,y+h),12,"#003cc4","#00278f",2)
    bar = Image.new("RGB",(w-2,56))
    gradient(cards.Draw(bar),0,0,w-2,56,[(0,"#0997ff"),(.08,"#0053ee"),(.4,"#0050ee"),(.88,"#0066ff"),(.95,"#005bff"),(1,"#003dd7")])
    mask = Image.new("L",bar.size)
    cards.Draw(mask).rounded_rectangle((0,0,w-3,74),12,255)
    im.paste(bar,(x+1,y+1),mask)
    d.rectangle((x+5,y+56,x+w-5,y+h-6),PAPER)
    if icon:
        icon_at(im,icon,x+11,y+10,36)
    else:
        d.ellipse((x+11,y+10,x+47,y+46),"#ff9b0e","white",3)
        d.polygon([(x+24,y+18),(x+24,y+38),(x+39,y+28)],"white")
    cards._paste(im,asset(icon+"Caption"),(x+57,y+2))
    for n,key in enumerate(("close","maximize","minimize")):
        with Image.open(ASSETS/(key+".png")) as button:
            cards._paste(im,button.resize((39,39),Image.Resampling.NEAREST),(x+w-48-42*n,y+9))


class PosterDraw(cards.Draw):
    """Match measurement and drawing, scoped to this XP poster only."""
    @staticmethod
    def _face(face):
        if hasattr(face, "fallback_weight"):
            return font(face.size,face.fallback_weight >= 800)
        return face

    def textlength(self,text,font=None,*args,**kw):
        return super().textlength(text,self._face(font),*args,**kw)

    def text(self,xy,text,fill=None,font=None,*args,**kw):
        return super().text(xy,text,fill,self._face(font),*args,**kw)


def jpeg(im):
    buf = io.BytesIO()
    im.save(buf,"JPEG",quality=94,subsampling=0)
    return buf.getvalue()


def track(card):
    platform = card.badge.name if card.badge else "HideMusic"
    split = bool(card.lyrics)
    im = desktop((1200,600),"WindowsMediaPlayer9",card.elapsed or "00:00",split)
    d = cards.Draw(im)
    x,y,w = (17,35,675) if split else (96,35,1008)
    window(im,x,y,w,477,APPS["WindowsMediaPlayer9"],"WindowsMediaPlayer9")
    l = x+6
    inner = w-12
    im.paste(asset("menu").crop((0,0,inner,40)),(l,y+56))
    top = y+96
    d.rectangle((l,top,l+inner-1,top+256),"#080b11")
    side = 166 if split else 225
    ax,ay = l+18,top+(257-side)//2
    im.paste(cards._square(cards._open(card.cover) or cards._placeholder(side,(8,71,157)),side),(ax,ay))
    tx = ax+side+24
    width = l+inner-tx-16
    face = cards._open(card.avatar)
    offset = 0
    if face:
        im.paste(cards._square(face,32),(tx,top+13))
        offset = 43
    label(d,tx+offset,top+29,card.name+" · "+card.caption,22 if split else 25,width-offset,"#a4cbf6")
    label(d,tx,top+91,card.title,34 if split else 44,width,"white",True)
    label(d,tx,top+147,card.artist,29 if split else 34,width,"#e3efff")
    label(d,tx,top+191,card.album,23 if split else 26,width,"#b5bdd0")
    label(d,tx,top+231,platform,22,width,"#80caff")
    py = top+257
    im.paste(asset("compact" if split else "panel"),(l,py))
    # Position and played time share the same source as the normal card.
    if card.progress is not None:
        z = l+28+round((inner-56)*min(1,max(0,card.progress)))
        d.rounded_rectangle((z-18,py+4,z+18,py+27),5,"#29ac25","#225327",2)
        gradient(d,z-10,py+6,21,20,[(0,"#fff"),(.65,"#aabdd4"),(1,"#eef1fb")])
    times=" / ".join(t for t in (card.elapsed,card.total) if t)
    d.text((l+inner-165,py+68),times or "HideMusic",font=font(29,True),anchor="mm",fill="#a0e8ff")
    if split:
        window(im,706,35,477,477,"Блокнот","Notepad")
        d.rectangle((712,91,1177,130),PAPER)
        label(d,722,110,"Файл    Правка    Формат    Вид    Справка",20,452)
        d.rectangle((712,131,1177,505),"white","#747474",2)
        mono=ImageFont.truetype(str(ASSETS/"Cousine.ttf"),23)
        mono.fallback_weight = 500
        lines=[]
        for i,line in enumerate(card.lyrics[:4]):
            parts=[""]
            for word in line.split():
                v=(parts[-1]+" "+word).strip()
                if parts[-1] and d.textlength(v,font=mono)>421 and len(parts)<2:
                    parts.append(word)
                else:
                    parts[-1]=v
            lines.extend((s,i==card.lyric_active) for s in parts)
        for i,(s,active) in enumerate(lines):
            cy = 318+41*i-20*(len(lines)-1)
            if active:
                d.rectangle((724,cy-20,1165,cy+20),"#316ac5")
            d.text((733,cy),cards._fit(d,s,mono,424),font=mono,anchor="lm",fill="white" if active else "#111111")
    return jpeg(im)


def poster(canvas, square=False, app="GraphView"):
    w,h = canvas.size
    if square:
        h = w
    im = desktop((w,h),app,"RU")
    inside = ImageOps.contain(canvas.convert("RGB"),(w-102,h-234),Image.Resampling.LANCZOS)
    x,y = (w-inside.width)//2,(h-inside.height-157)//2
    width=inside.width
    window(im,x-6,y,width+12,inside.height+118,APPS[app],app)
    im.paste(asset("messenger").resize((width,56)),(x,y+56))
    menu = {"MSNMessenger":"Файл    Контакты    Действия    Сервис    Справка",
            "UserAccounts":"Назад      Вперёд      Домой      Справка",
            "GraphView":"Файл    Параметры    Вид    Справка"}[app]
    label(cards.Draw(im),x+18,y+82,menu,25,width-28,"#102d61")
    im.paste(inside,(x,y+112))
    return jpeg(im)
