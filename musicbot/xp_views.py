"""Native-size XP layouts. Keep the free editor independent of presets."""
from PIL import Image, ImageOps
from . import cards, platforms
from .luna import desktop, window, label, font, asset, icon_at, jpeg, gradient, PAPER, APPS

BLUE = "#316ac5"
INK = "#14356e"


class View:
    def __init__(self, app, style, menu, square=False):
        self.w = w = 1350 if square else 1080
        self.left = a = 84 if square else 43
        self.right = b = w-a
        self.im = desktop((w,1350),app,"RU")
        self.d = d = cards.Draw(self.im)
        self.style = style
        window(self.im,a-6,32,b-a+12,1222,APPS[app],app)
        self.text(a+17,111,menu,26,b-a-30)
        d.line((a,134,b-1,134),"#aca899",2)
        d.line((a,136,b-1,136),"white",2)
        self.box(a+4,1196,b-4,1243,PAPER)
        self.text(a+17,1218,style["footer"],24,b-a-240,"#363636")

    def text(self,x,y,value,size,width,color="#101010",bold=False):
        label(self.d,x,y,value,size,width,color,bold)

    def edge(self,right,y,value,size,width,color="#111",bold=False):
        f=font(size,bold)
        self.d.text((right,y),cards._fit(self.d,str(value or ""),f,width),font=f,anchor="rm",fill=color)

    def box(self,x,y,r,b,fill="white"):
        self.d.rectangle((x,y,r,b),fill,"#88887e",2)
        self.d.line([(x,b),(r,b),(r,y)],"white",2)

    def pic(self,x,y,size,raw,fallback,round_art=False):
        art=cards._open(raw)
        if art:
            if round_art:
                cards._paste(self.im,cards._circle(art,size),(x,y))
            else:
                self.box(x-3,y-3,x+size+2,y+size+2)
                self.im.paste(cards._square(art,size),(x,y))
        else:
            icon_at(self.im,fallback,x,y,size)

    def owner(self,y,name,avatar,badge):
        x=self.left+24
        if self.style["showAvatar"]:
            self.pic(x,y-26,52,avatar,"UserAccounts")
            x+=68
        self.text(x,y,name,31,self.right-x-265,INK,True)
        if badge and self.style["showBadge"]:
            self.edge(self.right-22,y,badge.name,26,228,INK)

    def tabs(self,items):
        x=self.left+15
        for i,item in enumerate(items):
            w=int(self.d.textlength(item,font=font(27)))+42
            self.d.rounded_rectangle((x,148+i//10,x+w,206),6,"#fff" if not i else "#e5e3db","#919b9c",2)
            if not i:
                self.d.line((x+3,151,x+w-3,151),"#f5a733",6)
            self.text(x+20,177,item,27,w-36)
            x+=w+2

    def columns(self,y,columns):
        for x,r,title in columns:
            gradient(self.d,x,y,r-x,49,[(0,"#fff"),(.84,"#eeece3"),(1,"#d4d0c8")])
            self.d.line((r-2,y+5,r-2,y+43),"#aaa99d",2)
            self.text(x+12,y+23,title,24,r-x-22)


def contacts(style,slots,info,avatar,badge,pages):
    from .friendboard import details
    v=View("MSNMessenger",style,"Файл    Контакты    Действия    Сервис    Справка",pages>1)
    a,b,d=v.left,v.right,v.d
    v.im.paste(asset("messenger").resize((b-a,185)),(a,138))
    icon_at(v.im,"MSNMessenger",b-143,155,119)
    x=a+30
    if style["showAvatar"]:
        d.rounded_rectangle((x-8,161,x+115,284),14,"white","#5783bf",3)
        v.pic(x,169,108,avatar,"UserAccounts")
        x+=140
    v.text(x,189,info["name"],39,b-x-160,INK,True)
    v.text(x,246,info["subtitle"],28,b-x-156,"#204e92")
    if badge and style["showBadge"]:
        v.edge(b-22,1219,badge.name,24,201,INK)
    v.box(a+10,320,b-10,1188)
    d.rectangle((a+13,324,b-13,389),"#e4effd")
    d.polygon([(a+31,350),(a+55,350),(a+43,363)],"#426599")
    v.text(a+72,354,info["heading"],32,b-a-94,INK,True)
    grid=style["friendLayout"]=="grid"
    width=(b-a-32)//(2 if grid else 1)
    h=263 if grid else 131
    for i,slot in enumerate(slots[:6]):
        x=a+17+(i%2*width if grid else 0)
        y=393+(i//2 if grid else i)*h
        right=x+width-18
        live=bool(slot.song and slot.song.playing)
        title,stamp,frac=details(slot)
        if grid and i%2:
            d.line((x,y+4,x,y+h-5),"#c4d6eb",2)
        d.line((x+10,y+h-1,right,y+h-1),"#c4d6eb",2)
        cy=y+35
        d.ellipse((x+14,cy-11,x+36,cy+11),"#55bf15" if live else "#ccc","#528438" if live else "#888",2)
        d.ellipse((x+19,cy-7,x+26,cy-3),"white")
        start=x+47
        if style["showFriendAvatars"]:
            v.pic(start,cy-22,44,slot.avatar,"MSNMessenger")
            start+=56
        service=slot.platform
        code=next((k for k,(n,_) in platforms.PLATFORMS.items() if service.casefold() in (k,n.casefold())),None)
        logo=cards._icon(platforms.icon(code),34) if code and style["showServiceIcons"] else None
        if logo:
            cards._paste(v.im,logo,(right-34,cy-17))
            sw=46
        else:
            sw=min(166,int(d.textlength(service,font=font(23))))+12
            v.edge(right,cy,service,23,sw-10,"#375784")
        v.text(start,cy,slot.name,28 if grid else 31,right-start-sw,"#10376e" if live else "#414e63",True)
        size=94 if grid else 53
        v.pic(x+18,y+72,size,slot.cover,"MyMusic")
        left=x+size+34
        v.text(left,y+90 if grid else y+77,title,29 if grid else 30,right-left-(0 if grid else 178),"#141b29",True)
        v.text(left,y+133 if grid else y+109,slot.song.artist if slot.song else "",24,right-left-(0 if grid else 178),"#435578")
        if grid:
            v.text(x+20,y+205,"Сейчас играет" if live else "Недавно" if slot.song else "",23,205,"#26811c" if live else "#637793")
        if style["showCounts"]:
            v.edge(right,y+205 if grid else y+90,stamp,23,176,INK)
            if frac is not None:
                lx=x+18 if grid else right-164
                ty=y+234 if grid else y+112
                d.rectangle((lx,ty,right,ty+7),"#dce4ef")
                d.rectangle((lx,ty,lx+int((right-lx)*frac),ty+7),"#61b62b")
    if not slots:
        v.text(a+50,520,"Список контактов пуст",34,b-a-100,INK)
    return jpeg(v.im)


def library(style,name,avatar,badge,title,subtitle,rows,images,round_images):
    v=View("WindowsMediaPlayer9",style,"Файл    Вид    Воспроизведение    Сервис    Справка")
    a,b,d=v.left,v.right,v.d
    gradient(d,a,138,b-a,107,[(0,"#465e94"),(.47,"#657fb6"),(.5,"#425e9e"),(1,"#334581")])
    icon_at(v.im,"WMPLibrary",a+18,149,82)
    v.text(a+120,190,"Библиотека мультимедиа",40,805,"#243e70",True)
    v.text(a+119,188,"Библиотека мультимедиа",40,805,"white",True)
    d.rectangle((a,245,b-1,1190),"#d3def1")
    v.owner(289,name,avatar,badge)
    v.box(a+11,335,b-11,1178)
    d.rectangle((a+14,338,b-14,406),"#263755")
    v.text(a+31,371,style["title"] or title,32,602,"white",True)
    v.edge(b-25,371,subtitle,24,300,"#bdd8ff")
    counts=style["showCounts"] and any(r.value for r in rows)
    right=b-246 if counts else b-15
    cols=[(a+14,a+95,"№"),(a+95,right,"Исполнитель" if round_images else "Название")]
    if counts:cols.append((right,b-15,"Прослушивания"))
    v.columns(407,cols)
    for i,row in enumerate(rows[:5]):
        y=457+143*i
        color="white" if not i else "#141414"
        d.rectangle((a+14,y,b-14,y+142),BLUE if not i else "#f0f5fc" if i%2 else "white")
        v.text(a+44,y+71,i+1,32,55,color)
        v.pic(a+105,y+16,110,images[i] if i<len(images) else None,"UserAccounts" if round_images else "MyMusic",round_images)
        v.text(a+239,y+(49 if row.subtitle else 70),row.title,35,right-a-255,color,True)
        v.text(a+239,y+97,row.subtitle,28,right-a-255,"white" if not i else "#525c73")
        if counts:v.edge(b-35,y+70,row.value,27,199,color)
    v.edge(b-20,1219,str(len(rows))+" в списке",24,209)
    return jpeg(v.im)


def recap(style,name,avatar,badge,data,covers,info,period):
    v=View("GraphView",style,"Файл    Параметры    Вид    Справка")
    a,b,d=v.left,v.right,v.d
    v.tabs(["Быстродействие","Исполнители","Треки"])
    v.box(a+12,203,b-12,1183,"#fbfbf9")
    v.owner(246,name,avatar,badge)
    v.text(a+34,309,style["title"] or period,30,920,INK,True)
    v.box(a+33,347,b-33,475,"#050d05")
    v.text(a+57,405,info["number"],58,308,"#65ff38",True)
    v.text(a+371,385,info["numberLabel"],28,542,"#9aff8b")
    v.text(a+371,432,info["summary"],24,542,"#e7ffe2")
    for section in range(2):
        tracks=(section==0)==(style["order"]=="tracks")
        y=498+338*section
        rows=data.tracks if tracks else data.artists
        v.columns(y,[(a+34,a+108,"№"),(a+108,b-295,"Топ треков" if tracks else "Топ артистов"),(b-295,b-32,"Прослушивания" if style["showCounts"] else "")])
        v.box(a+34,y+49,b-32,y+327)
        peak=max([n or 0 for _,n in rows[:5]]+[1])
        for i,(entry,n) in enumerate(rows[:5]):
            cy=y+78+55*i
            v.text(a+54,cy,i+1,26,53,INK)
            if tracks:v.pic(a+116,cy-20,40,covers[i] if i<len(covers) else None,"MyMusic")
            text=entry.title+" — "+entry.artist if tracks else entry
            start=a+(170 if tracks else 116)
            v.text(start,cy,text,27,(b-309 if style["showCounts"] else b-52)-start)
            if style["showCounts"] and n is not None:
                v.edge(b-218,cy,str(n),26,84)
                d.rectangle((b-204,cy-13,b-51,cy+13),"#001800")
                for j in range(round(15*n/peak)):
                    d.rectangle((b-201+j*10,cy-9,b-195+j*10,cy+9),"#52ee36")
    return jpeg(v.im)


def account(style,user,avatar,badge,cover):
    v=View("UserAccounts",style,"Назад      Вперёд      Домой      Справка")
    a,b,d=v.left,v.right,v.d
    gradient(d,a,138,b-a,1052,[(0,"#6375d6"),(.35,"#748ce3"),(1,"#5370d0")])
    d.rectangle((a,138,b-1,248),"#1d3c9b")
    d.line((a,247,b-1,247),"#ffc76e",4)
    icon_at(v.im,"UserAccounts",a+23,151,84)
    v.text(a+131,192,"Музыкальный профиль",43,800,"white",True)
    x=a+54
    if style["showAvatar"]:
        d.rounded_rectangle((x-7,289,x+153,449),14,"white","#eec472",4)
        v.pic(x,296,146,avatar,"UserAccounts")
        x+=185
    v.text(x,334,style["title"] or user.name,46,b-x-35,"white",True)
    v.text(x,399,"  ·  ".join(filter(None,["@"+user.username if user.username else "",badge.name if badge and style["showBadge"] else user.source])),30,b-x-32,"#f4f6ff")
    if style["showCounts"]:
        v.box(a+49,484,b-49,602,"#edf3ff")
        for i,(value,desc) in enumerate((user.metric,(user.tracks_month,"Треков за месяц"),(user.playlists,"Плейлистов"))):
            lx=a+74+i*294
            v.text(lx,524,str(value),40,271,INK,True)
            v.text(lx,570,desc,23,275,INK)
    y=644 if style["showCounts"] else 497
    for tracks in [style["order"]=="tracks",style["order"]!="tracks"]:
        v.text(a+50,y,"На повторе" if tracks else "Любимые исполнители",32,900,"white",True)
        d.line((a+52,y+31,b-50,y+31),"#b9ccff",2)
        if tracks:
            if user.on_repeat:
                t,n=user.on_repeat
                v.pic(a+59,y+59,118,cover,"MyMusic")
                v.text(a+205,y+89,t.title,33,697,"white",True)
                v.text(a+205,y+143,t.artist+("  ·  ×"+str(n) if style["showCounts"] else ""),27,710,"white")
            else:v.text(a+60,y+94,"Нет прослушиваний",27,760,"white")
            y+=224
        else:
            for i,(artist,_) in enumerate(user.artists[:5]):
                v.text(a+59,y+64+i*42,str(i+1)+".   "+artist,28,838,"white")
            y+=300
    return jpeg(v.im)

