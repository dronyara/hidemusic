"""Classic player cards. Shared images are immutable, each render owns its canvas."""
import hashlib
import io
import json
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageColor, ImageDraw
from . import cards

ROOT = Path(__file__).with_name("assets") / "amp"
VIS = json.loads((ROOT/"vis.json").read_text())
PALETTES = [
    "30304a d6bf89 00ff00", "254b78 94c7fa a3eaff", "94242d fffdff ffd14e",
    "663123 ffb538 ff7050", "084536 43ae70 88ffad", "45235f ac72e4 e3a4ff",
    "a57819 ffdf70 ffea72", "822026 ed5952 ffc479", "813207 f78027 ffac55",
    "006b86 3bd6eb ffd747", "2f1546 73458a e2a3ff", "261921 d22536 ff5964",
    "15161a 505058 eaeaea", "7a8297 ffffff e6f2ff", "710818 b9273e ff828a"]
THEMES = {f"amp{i:02}": ("Winamp" if i != 14 else "Winamp Red",
          {"bg":"color","color1":"#"+p.split()[0],"accent":"#"+p.split()[2],"text":"light"})
          for i,p in enumerate(PALETTES)}
WHITE=(255,255,255)
BLACK=(0,0,0)

async def allowed(db, uid, admins):
    if uid in admins:
        return "amp14"
    async with db.conn.execute("""SELECT 1 FROM wishes_2027 w JOIN users u ON u.id=w.user_id
         WHERE w.user_id=? AND u.banned=0 AND EXISTS
         (SELECT 1 FROM new_year_2027 WHERE drawn_at IS NOT NULL)""",(uid,)) as cur:
        if not await cur.fetchone():
            return None
    from .postoffice import DESIGNS
    async with db.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='letters27'") as cur:
        frozen = await cur.fetchone()
    if frozen:
        async with db.conn.execute("SELECT design FROM letters27 WHERE uid=?", (uid,)) as cur:
            row = await cur.fetchone()
        if row and row[0] is not None and 0 <= row[0] < 13:
            return f"amp{row[0]+1:02}"
    account=hashlib.sha256(f"winter27:{uid}".encode()).hexdigest()
    return next((f"amp{i:02}" for i,t in enumerate(DESIGNS[:13],1)
                 if t.get("account")==account),"amp00")

def mix(a,b,v):
    return tuple(round(x+(y-x)*v) for x,y in zip(a,b))

@lru_cache(None)
def asset(name):
    with Image.open(ROOT/(name+".png")) as im:
        return im.convert("RGB")

def spectrum(artist,title,elapsed,total):
    # Scrobblers report metadata, not waveform samples. Model an envelope per track.
    key=f"{artist}\0{title}\0{total}".encode()
    shape=hashlib.sha256(key).digest()
    beat=hashlib.sha256(key+str(elapsed).encode()).digest()
    return [min(15,1+round((.50+shape[i//3]/360)*(1-i/30)*(5+beat[i]/27))) for i in range(19)]

@lru_cache(15)
def palette(theme):
    base,edge,led=tuple(ImageColor.getrgb("#"+v) for v in PALETTES[int(theme[3:])].split())
    @lru_cache(4096)
    def tint(color):
        r,g,b=color
        if theme=="amp00" or max(color)<8:return color
        if g>r*1.6 and g>b*1.5:return mix(BLACK,led,g/255)
        if b>r+3 and b>=g:
            lum=sum(color)/3
            if lum>135:return mix(color,edge,.24)
            target=mix(base,edge,.12)
            factor=lum/(sum(target)/3)*(.89 if theme!="amp13" else 1.34)
            return mix(color,tuple(min(255,round(v*factor)) for v in target),.92)
        if r>b*1.2 and g>b*1.1:return mix(color,mix(BLACK,edge,max(color)/255),.86)
        return color
    return led, (0,0,255) if theme=="amp00" else mix(base,BLACK,.36), tint

def crop(name,x,y,w,h):
    return asset(name).crop((x,y,x+w,y+h))

def bitmap(im,x,y,s):
    for c in s.upper():
        for j,row in enumerate(('ABCDEFGHIJKLMNOPQRSTUVWXYZ"@',"0123456789….:()-'!_+\\/[]^&%,=$#")):
            if c in row:
                im.paste(crop("TEXT",row.index(c)*5,j*6,5,6),(x,y))
                break
        x+=5

def clock(value):
    try:
        parts=list(map(int,value.split(":")))
        sec=sum(n*60**i for i,n in enumerate(reversed(parts)))
        return f"{min(99,sec//60):02}{sec%60:02}"
    except (AttributeError,ValueError):
        return "0000"

class Player:
    def __init__(self,theme,h,artist,title,elapsed=None,total=None,progress=None,eq=False,playing=False):
        self.led,self.sel,tint=palette(theme)
        top=232 if eq else 116
        self.start=top+20
        im=Image.new("RGB",(275,top+h))
        im.paste(asset("main"+str(int(eq))))
        if eq:im.paste(asset("eq"),(0,116))
        im.paste(asset("p"+str(h)),(0,top))
        d=ImageDraw.Draw(im)
        im.paste(crop("PLAYPAUS",0 if playing else 18,0,9,9),(26,28))
        im.paste(crop("PLAYPAUS",36,0,2,9),(24,28))
        digits=clock(elapsed)
        bitmap(im,111,43,"---")
        bitmap(im,156,43,"--")
        for digit,x in zip(digits,(48,60,78,90)):
            im.paste(crop("NUMBERS",int(digit)*9,0,9,13),(x,26))
        for i,v in enumerate(spectrum(artist,title,elapsed,total)):
            x=24+i*4
            for k in range(v):d.line((x,58-k,x+2,58-k),tuple(VIS[17-k]))
            d.line((x,57-v,x+2,57-v),tuple(VIS[19]))
        im.paste(crop("POSBAR",248,0,29,10),(16+round(219*min(1,max(0,progress or 0))),72))
        label=" - ".join(filter(None,[artist,title])) or "HideMusic"
        line="1. "+label+(f" ({total})" if total else "")
        ascii_only=all(c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .:-()/&+_' for c in line.upper())
        if ascii_only:bitmap(im,111,27,line[:30])
        bitmap(im,134,top+h-28,(total or "HIDEMUSIC")[:18])
        bitmap(im,192,top+h-15,digits[:2]+":"+digits[2:])
        pixels = im.get_flattened_data() if hasattr(im,"get_flattened_data") else im.getdata()
        im.putdata([tint(c) for c in pixels])
        self.im=im.resize((1100,im.height*4),Image.Resampling.NEAREST)
        self.d=cards.Draw(self.im)
        if not ascii_only:self.text(111,30-self.start,line,7,width=152,bold=True)

    def text(self,x,y,s,size=10,color=None,width=234,bold=False,right=False):
        if not s:return
        font=cards._font(800 if bold else 500,round(4*size))
        text=cards._fit(self.d," ".join(str(s).split())[:110],font,width*4)
        self.d.text((round(4*x),round(4*(self.start+y))),text,font=font,fill=color or self.led,anchor="rm" if right else "lm")

    def block(self,x,y,w,h,color=None):
        y+=self.start
        self.d.rectangle((x*4,y*4,(x+w)*4-1,(y+h)*4-1),color or self.sel)

    def cover(self,x,y,data,sz,circle=False):
        img=cards._open(data) or cards._placeholder(sz*4,self.sel)
        point=(x*4,(self.start+y)*4)
        if circle:cards._paste(self.im,cards._circle(img,sz*4),point)
        else:self.im.paste(cards._square(img,sz*4),point)

    def heading(self,title,name):
        self.text(16,9,title,10,WHITE,137,True)
        self.text(251,9,name,10,self.led,93,False,True)

    def jpeg(self):
        buf=io.BytesIO()
        self.im.save(buf,"JPEG",quality=94,subsampling=0)
        return buf.getvalue()

def track(c,theme):
    p=Player(theme,174 if c.lyrics else 116,c.artist,c.title,c.elapsed,c.total,c.progress,
             playing=bool(c.progress is not None or "сейчас" in c.caption.lower()))
    p.cover(16,4,c.cover,50)
    p.text(72,8,c.name+" · "+(c.badge.name if c.badge else c.caption),9,width=178)
    p.text(72,23,c.title,12,WHITE,178,True)
    p.text(72,36,c.artist,10,width=178)
    p.text(72,49," · ".join(filter(None,[c.album,c.caption])),8.5,width=178)
    for i,line in enumerate((c.lyrics or [])[:4]):
        if i==c.lyric_active:p.block(12,58+14*i,243,14)
        p.text(18,65+14*i,line,10,WHITE if i==c.lyric_active else p.led,228)
    return p.jpeg()

def library(style,name,title,subtitle,rows,images,artists):
    p=Player(style["theme"],232,name,subtitle or style["title"] or title)
    p.heading(style["title"] or title,name)
    for i,row in enumerate(rows[:5]):
        y=19+31*i
        if not i:p.block(12,y,243,31)
        ink=WHITE if not i else p.led
        p.text(16,y+15,str(i+1)+".",10,ink)
        p.cover(29,y+3,images[i] if i<len(images) else None,25,artists)
        counts=row.value if style["showCounts"] else ""
        p.text(60,y+(10 if row.subtitle else 15),row.title,10.5,ink,133 if counts else 190,True)
        p.text(60,y+22,row.subtitle,9,ink,133 if counts else 190)
        p.text(250,y+15,counts,9,ink,55,False,True)

    return p.jpeg()

def recap(style,name,data,covers,period):
    p=Player(style["theme"],290,name,period)
    p.heading(style["title"] or "Итоги месяца",name)
    p.block(12,20,243,20)
    p.text(16,30,(f"{data.minutes} мин · " if data.minutes is not None else "")+
           f"{data.plays} прослушиваний · {data.distinct} треков",10,WHITE,234,True)
    for j,caption in enumerate(("Топ артистов","Топ треков")):
        p.text(16,51+j*90,caption,10,WHITE,210,True)
        for i,(item,count) in enumerate((data.tracks if j else data.artists)[:5]):
            y=59+j*90+i*15
            if j:p.cover(16,y,covers[i] if i<len(covers) else None,13)
            else:p.text(17,y+7,str(i+1)+".",9)
            p.text(34,y+7,item.title if j else item,10,width=170)
            if style["showCounts"]:p.text(250,y+7,"× "+str(count),10,width=43,right=True)
    return p.jpeg()

def account(style,u,avatar,art):
    t=u.on_repeat[0] if u.on_repeat else None
    p=Player(style["theme"],145,t.artist if t else u.name,t.title if t else "Профиль",eq=True)
    p.cover(16,4,art if t else avatar,50,not t)
    p.text(72,10,u.name,11,width=178,bold=True)
    p.text(72,27,t.title if t else style["footer"],11,WHITE,178,True)
    p.text(72,44,t.artist if t else u.source,10,width=178)
    p.block(12,57,243,14)
    p.text(16,64," ".join(u.metric)+f" · {u.tracks_month} треков",9,WHITE,234)
    p.text(16,79," · ".join([a for a,_ in u.artists[:3]]) or style["footer"],9)
    return p.jpeg()

def contacts(style,slots,page,pages,name):
    from .friendboard import details
    grid=style["friendLayout"]=="grid"
    slide=pages>1
    p=Player(style["theme"],159 if slide else 232,name,style["title"] or "Что слушают друзья")
    playing=sum(bool(s.song and s.song.playing) for s in slots)
    p.text(16,9,name+" / Друзья",10,WHITE,150,True)
    p.text(251,9,f"{playing} из {len(slots)}"+(f" · {page}/{pages}" if slide else ""),9,width=78,right=True)
    if not slots:p.text(16,47,"Добавь друзей во вкладке «Друзья»")
    for i,s in enumerate(slots[:6]):
        title,stamp,progress=details(s)
        artist=s.song.artist if s.song else ""
        ink=WHITE if not i else p.led
        face=bool(style.get("showFriendAvatars") and s.avatar)
        if not grid:
            step=14 if slide else 26
            y=18+i*step
            if not i:p.block(12,y,243,step)
            p.cover(16,y+2,s.cover,step-4)
            x=16+step
            if face:p.cover(x,y+2,s.avatar,9,True);x+=11
            if slide:
                p.text(x,y+7,s.name+" · "+title,9,ink,199-x,True)
            else:
                p.text(x,y+7,s.name+" · "+s.platform,9,ink,197-x)
                p.text(42,y+18,title+" — "+artist,9,ink,154,True)
            p.text(251,y+step/2,stamp,8,ink,52,False,True)
        else:
            step=28 if slide else 52
            x=12+i%2*122;y=17+i//2*step
            if not i:p.block(x,y,121,step)
            if slide:
                p.cover(x+3,y+3,s.cover,21)
                p.text(x+27,y+7,s.name,9,ink,57,True)
                p.text(x+117,y+7,stamp.split(" / ")[-1],8,ink,31,False,True)
                p.text(x+27,y+18,title,9,ink,90)
            else:
                if face:p.cover(x+4,y+2,s.avatar,10,True)
                p.text(x+(16 if face else 4),y+7,s.name+" · "+s.platform,8.5,ink,101 if face else 113)
                p.cover(x+4,y+16,s.cover,29)
                p.text(x+37,y+21,title,9,ink,80,True)
                p.text(x+37,y+32,artist,8.5,ink,80)
                p.text(x+37,y+43,stamp,8.5,ink,80)
    return p.jpeg()

