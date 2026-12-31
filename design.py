"""One renderer for the native widget, offline preview and shareable statistics."""
from __future__ import annotations

import math
import os
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from tracker_core import Snapshot, format_time

W, H = 420, 610
S = 2
BG = "#101014"
CARD = "#17171D"
CARD2 = "#1C1B23"
BORDER = "#302C3A"
WHITE = "#F3F0F7"
MUTED = "#A6A1B2"
PURPLE = "#B287FF"
VIOLET = "#8856E8"
GREEN = "#9EE8C2"

BUTTONS = {
    "settings": (304, 10, 340, 46),
    "hide": (340, 10, 376, 46),
    "close": (376, 10, 412, 46),
    "pause": (18, 548, 202, 590),
    "export": (214, 548, 402, 590),
}

STATUS = {
    "active": ("Активен", GREEN, "#192D26"),
    "idle": ("Нет активности", "#E6BB8F", "#2B221D"),
    "waiting": ("Ожидаю VS Code", MUTED, "#25232C"),
    "paused": ("На паузе", PURPLE, "#30213E"),
    "unavailable": ("Нет доступа", "#E6BB8F", "#2B221D"),
}


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False):
    root = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = [
        root / ("segoeuib.ttf" if bold else "segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu") / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2") / ("LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf"),
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


class Painter:
    def __init__(self, im, scale=1):
        self.im = im
        self.d = ImageDraw.Draw(im)
        self.s = scale

    def coords(self, xy):
        return tuple(round(x * self.s) for x in xy)

    def text(self, x, y, string, size=13, color=WHITE, bold=False, anchor="lt"):
        self.d.text(self.coords((x, y)), str(string), fill=color,
                    font=font(round(size * self.s), bold), anchor=anchor)

    def rr(self, box, radius=10, fill=CARD, outline=None, width=1):
        self.d.rounded_rectangle(self.coords(box), radius=round(radius * self.s),
                                 fill=fill, outline=outline, width=max(1, round(width * self.s)))

    def line(self, points, fill, width=1):
        self.d.line([self.coords(pt) for pt in points], fill=fill,
                    width=max(1, round(width * self.s)), joint="curve")

    def dot(self, x, y, radius, fill, outline=None, width=1):
        self.d.ellipse(self.coords((x-radius, y-radius, x+radius, y+radius)),
                       fill=fill, outline=outline, width=max(1, round(width * self.s)))

    def width(self, s, size, bold=False):
        return self.d.textlength(str(s), font=font(round(size*self.s), bold)) / self.s


def logo(p: Painter, x, y, size=30):
    p.rr((x, y, x+size, y+size), size*.25, "#2B2040", "#604197")
    # Original angular A-shaped mark: no existing product UI assets.
    p.line([(x+size*.22,y+size*.75),(x+size*.5,y+size*.23),(x+size*.78,y+size*.75)], PURPLE, size*.075)
    p.line([(x+size*.34,y+size*.57),(x+size*.66,y+size*.57)], WHITE, size*.055)


def icon(p, name, x, y, col=MUTED):
    if name == "settings":
        p.dot(x, y, 7, None, col, 1.4)
        p.dot(x, y, 2.4, None, col, 1.4)
        for k in range(8):
            a = k * math.pi/4
            p.line([(x+7*math.cos(a),y+7*math.sin(a)),(x+10*math.cos(a),y+10*math.sin(a))],col,1.3)
    elif name == "hide":
        p.line([(x-7,y+3),(x+7,y+3)],col,1.6)
    elif name == "close":
        p.line([(x-5,y-5),(x+5,y+5)],col,1.5)
        p.line([(x+5,y-5),(x-5,y+5)],col,1.5)
    elif name == "pause":
        p.line([(x-3,y-6),(x-3,y+6)],col,2)
        p.line([(x+3,y-6),(x+3,y+6)],col,2)
    elif name == "play":
        p.line([(x-4,y-6),(x+5,y),(x-4,y+6),(x-4,y-6)],col,1.8)
    elif name == "export":
        p.line([(x,y-8),(x,y+3),(x-4,y-1)],col,1.5)
        p.line([(x,y+3),(x+4,y-1)],col,1.5)
        p.line([(x-7,y+4),(x-7,y+8),(x+7,y+8),(x+7,y+4)],col,1.5)


@lru_cache(maxsize=1)
def widget_base():
    im = Image.new("RGB",(W*S,H*S),BG)
    p = Painter(im,S)
    # Restrained purple halo only behind the hero.
    halo = Image.new("RGBA",im.size)
    hd = ImageDraw.Draw(halo)
    hd.ellipse((202*S,40*S,470*S,278*S),fill=(114,57,195,32))
    halo = halo.filter(ImageFilter.GaussianBlur(40*S))
    im = Image.alpha_composite(im.convert("RGBA"),halo).convert("RGB")
    p = Painter(im,S)
    p.rr((0,0,W-1,H-1),16, None, BORDER)
    logo(p,18,14,30)
    p.text(58,19,"ALTESOL",16,WHITE,True)
    p.text(58,38,"TRACKER",9,MUTED,True)
    # A particularly dark hero panel, not a generic glass-style gradient.
    p.rr((18,60,402,204),14,"#1A1721","#3D3053")
    p.line([(32,61),(130,61),(178,61)],"#7147BA",1)
    p.text(31,77,"Сегодня",16,WHITE,True)
    p.text(31,178,"Активное время в VS Code",12,MUTED)
    for name,x in (("settings",322),("hide",358),("close",394)):
        icon(p,name,x,28)
    p.rr((18,216,203,289),12,CARD,BORDER)
    p.rr((215,216,402,289),12,CARD,BORDER)
    p.text(30,229,"На этой неделе",12,MUTED)
    p.text(227,229,"В этом месяце",12,MUTED)
    p.rr((18,301,402,459),12,CARD,BORDER)
    p.text(30,315,"Последние 7 дней",13,WHITE,True)
    p.rr((18,471,402,535),12,CARD,BORDER)
    p.line([(211,480),(211,525)],BORDER)
    p.text(30,481,"Всё время",12,MUTED)
    p.text(227,481,"Серия · от 1 ч/день",12,MUTED)
    return im


def render_widget(snap: Snapshot, status="waiting", goal=20, demo=False, hover="") -> Image.Image:
    im = widget_base().copy()
    p = Painter(im,S)
    label,col,pill = STATUS.get(status,STATUS["unavailable"])
    chip_w = p.width(label,11,True)+30
    x = 388-chip_w
    p.rr((x,73,388,96),11,pill,None)
    p.dot(x+10,84.5,3,col)
    p.text(x+19,79,label,11,col,True)
    p.text(30,113,format_time(snap.today,True),44,WHITE,True)
    p.text(30,249,format_time(snap.week),21,PURPLE,True)
    p.text(227,249,format_time(snap.month),21,WHITE,True)

    points=snap.daily
    peak=max(3600.0,max((v for _,v in points),default=0))
    p.text(388,316,("ДЕМО" if demo else "часы в VS Code"),10,MUTED,False,"rt")
    labels=("Пн","Вт","Ср","Чт","Пт","Сб","Вс")
    for j,(day_string,seconds) in enumerate(points):
        xx=35+j*51
        hh=max(3,round(46*seconds/peak))
        today=j==len(points)-1
        p.rr((xx,392-hh,xx+33,392),4,
             PURPLE if today and seconds else ("#7953BC" if seconds else "#342E3D"))
        dt=date.fromisoformat(day_string)
        p.text(xx+16.5,399,labels[dt.weekday()],10,PURPLE if today else MUTED,today,"mt")
    if goal>0:
        fraction=min(1.,snap.week/(goal*3600))
        p.text(30,425,"Цель недели",11,MUTED)
        p.text(388,425,f"{format_time(snap.week)} / {goal:g} ч",11,WHITE,True,"rt")
        p.rr((30,444,388,450),3,"#342F3E")
        if fraction>0:p.rr((30,444,30+358*fraction,450),3,VIOLET)
    else:
        p.text(30,428,"Цель недели выключена",11,MUTED)
    total=format_time(snap.total)
    p.text(30,503,total,19 if len(total)<14 else 16,WHITE,True)
    p.text(227,503,f"{snap.streak} дн.",20,PURPLE,True)
    btn_fill="#6544AA" if hover=="pause" else "#513588"
    p.rr(BUTTONS["pause"],10,btn_fill,"#8157C6")
    icon(p,"play" if status=="paused" else "pause",39,569,WHITE)
    p.text(54,569,"Продолжить" if status=="paused" else "Пауза",13,WHITE,True,"lm")
    p.rr(BUTTONS["export"],10,"#29243A" if hover=="export" else "#201D2A","#47405B")
    icon(p,"export",235,569,PURPLE)
    p.text(251,569,"Экспорт PNG",13,WHITE,True,"lm")
    if hover in ("settings","hide","close"):
        x1,y1,x2,y2=BUTTONS[hover]
        p.rr((x1+2,y1+4,x2-2,y2-4),9,"#302435" if hover!="close" else "#42272E")
        icon(p,hover,(x1+x2)/2,(y1+y2)/2,WHITE)
    return im.resize((W,H),Image.Resampling.LANCZOS)


def export_card(snap: Snapshot, destination: Path | str, goal=20, day: date | None=None):
    """Vertical 1080×1920 share image. No monitor, source code, or paths."""
    day=day or date.today()
    im=Image.new("RGB",(1080,1920),"#101015")
    halo=Image.new("RGBA",im.size)
    d=ImageDraw.Draw(halo)
    d.ellipse((360,-160,1550,850),fill=(102,49,188,85))
    halo=halo.filter(ImageFilter.GaussianBlur(180))
    im=Image.alpha_composite(im.convert("RGBA"),halo).convert("RGB")
    p=Painter(im)
    logo(p,80,150,80)
    p.text(182,161,"ALTESOL",42,WHITE,True)
    p.text(183,218,"ДНЕВНИК РАЗРАБОТЧИКА",22,PURPLE,True)
    p.text(80,338,"Итоги практики",62,WHITE,True)
    p.text(80,425,day.strftime("%d.%m.%Y"),27,MUTED)
    p.rr((80,510,1000,830),35,"#1A1721","#4D356E",2)
    p.text(122,560,"Активное время в VS Code",31,MUTED)
    p.text(120,638,format_time(snap.today),80,WHITE,True)
    p.line([(122,780),(956,780)],"#7750C7",3)
    p.rr((80,880,524,1090),28,CARD,BORDER,2)
    p.rr((556,880,1000,1090),28,CARD,BORDER,2)
    p.text(116,920,"Эта неделя",28,MUTED)
    p.text(116,988,format_time(snap.week),42,PURPLE,True)
    p.text(590,920,"Серия занятий",28,MUTED)
    p.text(590,988,f"{snap.streak} дн.",48,WHITE,True)
    p.rr((80,1140,1000,1490),30,CARD,BORDER,2)
    p.text(116,1176,"Последние 7 дней",31,WHITE,True)
    peak=max(3600,max((v for _,v in snap.daily), default=0))
    labels=("Пн","Вт","Ср","Чт","Пт","Сб","Вс")
    for j,(ds,v) in enumerate(snap.daily):
        x=126+j*120
        height=max(7,round(v/peak*190))
        p.rr((x,1415-height,x+83,1415),10,PURPLE if j==6 else ("#7050AC" if v else "#373040"))
        p.text(x+42,1434,labels[date.fromisoformat(ds).weekday()],26,MUTED,j==6,"mt")
    p.text(80,1585,"Мой путь продолжается",33,MUTED)
    p.text(80,1650,"@ALTESOL",66,WHITE,True)
    p.line([(81,1742),(462,1742)],VIOLET,4)
    im.save(destination,"PNG")


def demo_snapshot():
    day=date.today()
    daily=tuple(((day-timedelta(days=i)).isoformat(),v*60) for i,v in zip(reversed(range(7)),[0,36,82,55,0,124,155]))
    week_start=day-timedelta(days=day.weekday())
    week=sum(v for ds,v in daily if ds>=week_start.isoformat())
    return Snapshot(155*60,week,max(week,726*60),1576*60,2,daily,(0,)*24)


def tray_image():
    im=Image.new("RGB",(64,64),BG)
    p=Painter(im)
    logo(p,4,4,56)
    return im


if __name__ == "__main__":
    render_widget(demo_snapshot(),"active",20,True).save("preview.png")
    export_card(demo_snapshot(),"preview-card.png")
