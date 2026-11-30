"""Original code-drawn artwork; no external images, fonts or downloads required."""
import math
import random
from pathlib import Path
import pygame
from .data import HEROES

INK = (13, 19, 24)
GOLD = (202, 165, 99)


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def diamond(surface, center, radius, color, width=0):
    x, y = center
    pygame.draw.polygon(surface, color, [(x, y-radius), (x+radius, y), (x, y+radius), (x-radius, y)], width)


def emblem(surface, kind, center, color=GOLD, scale=1):
    x, y = center
    def line(a, b, w=2):
        pygame.draw.line(surface, color, (int(x+a[0]*scale), int(y+a[1]*scale)),
                         (int(x+b[0]*scale), int(y+b[1]*scale)), max(1, int(w*scale)))
    if kind in ("attack", "swords"):
        for sign in (-1, 1):
            line((-12*sign, 13), (13*sign, -14), 2)
            line((-12*sign, 5), (-4*sign, 13), 2)
            line((8*sign, -14), (13*sign, -14), 2)
            line((13*sign, -14), (13*sign, -9), 2)
    elif kind in ("shield", "host"):
        points = [(-12,-14),(12,-14),(11,5),(0,15),(-11,5),(-12,-14)]
        for a,b in zip(points,points[1:]): line(a,b)
        line((0,-9),(0,8)); line((-6,-1),(6,-1))
    elif kind in ("heal", "cleanse"):
        line((0,-13),(0,13),4); line((-13,0),(13,0),4)
        diamond(surface,(x,y),int(19*scale),color,1)
    elif kind in ("buff", "energy"):
        line((4,-15),(-8,2),3);line((-8,2),(5,0),3);line((5,0),(-4,15),3)
    elif kind == "debuff":
        diamond(surface,(x,y),int(15*scale),color,2);line((-5,-5),(5,5));line((5,-5),(-5,5))
    elif kind == "link":
        for offset in (-6,6):
            rect=pygame.Rect(x+offset*scale-9*scale,y-6*scale,18*scale,12*scale)
            pygame.draw.ellipse(surface,color,rect,max(1,int(2*scale)))
        line((-5,0),(5,0))
    else:
        diamond(surface,(x,y),int(13*scale),color,2)


class Art:
    def __init__(self):
        self.sprites = {}
        self.backgrounds = {}
        self.frames = {}

    def animation_frames(self, hero, animation, height, facing):
        key=(hero,animation,height,facing)
        if key not in self.frames:
            folder=Path(__file__).resolve().parent.parent/"assets"/"heroes"/hero/animation
            frames=[]
            for path in sorted(folder.glob("*.png")):
                try:
                    frame=pygame.image.load(str(path)).convert_alpha()
                    ratio=height/frame.get_height()
                    frame=pygame.transform.smoothscale(frame,(max(1,int(frame.get_width()*ratio)),height))
                    if facing<0:frame=pygame.transform.flip(frame,True,False)
                    frames.append(frame)
                except (pygame.error,ValueError):
                    continue
            self.frames[key]=frames
        return self.frames[key]

    def background(self, size=(1440, 900), scene="home"):
        key = (size, scene)
        if key in self.backgrounds:
            return self.backgrounds[key]
        w,h=size
        s=pygame.Surface(size)
        for y in range(h):
            t=y/h
            pygame.draw.line(s,mix((22,33,40),(10,16,21),t),(0,y),(w,y))
        # Subtle hand-placed architecture. A distant, ruined observatory.
        rng=random.Random(31)
        center=1030 if scene=="home" else 720
        horizon=520 if scene=="home" else 445
        moon=pygame.Surface(size,pygame.SRCALPHA)
        for r in range(190,45,-5):
            pygame.draw.circle(moon,(108,145,144,2),(center,190),r)
        pygame.draw.circle(moon,(114,140,137,100),(center,190),58)
        pygame.draw.circle(moon,(24,38,43,180),(center+24,172),53)
        s.blit(moon,(0,0))
        for i in range(80):
            x=rng.randrange(440,w) if scene=="home" else rng.randrange(w)
            y=rng.randrange(55,390)
            pygame.draw.circle(s,(74,89,91),(x,y),1)
        for layer,col in enumerate([(25,43,48),(21,36,41),(16,28,33)]):
            points=[(0,horizon+50)]
            for x in range(0,w+100,90):
                points.append((x,horizon-rng.randint(12,130)+layer*40))
            points.extend([(w,h),(0,h)])
            pygame.draw.polygon(s,col,points)
        # Gothic columns, carved archways and broken spires.
        for x in range(565 if scene=="home" else -100,w+100,230):
            pygame.draw.rect(s,(19,31,36),(x,165,46,410))
            pygame.draw.rect(s,(37,51,54),(x+4,165,4,400))
            pygame.draw.rect(s,(14,24,29),(x-10,550,65,20))
            pygame.draw.polygon(s,(19,31,36),[(x-12,165),(x+23,95),(x+58,165)])
            pygame.draw.arc(s,(32,46,48),(x+30,210,190,250),0,math.pi,8)
            pygame.draw.line(s,(28,43,46),(x+40,335),(x+40,550),6)
            pygame.draw.line(s,(28,43,46),(x+210,335),(x+210,550),6)
        pygame.draw.rect(s,(17,26,31),(0,horizon+70,w,h-horizon))
        for y in (horizon+78,horizon+112,horizon+155):
            pygame.draw.line(s,(37,47,48),(0,y),(w,y),1)
        for x in range(-w,w*2,200):
            pygame.draw.line(s,(27,38,40),(center,horizon+70),(x,h),1)
        for i in range(28):
            x,y=rng.randrange(w),rng.randrange(440,650)
            pygame.draw.line(s,(48,57,54),(x,y),(x+4,y+1))
        # Side fades keep the UI readable.
        fade=pygame.Surface(size,pygame.SRCALPHA)
        if scene=="home":
            for x in range(900):
                pygame.draw.line(fade,(10,16,21,int(235*max(0,1-x/900))),(x,0),(x,h))
        for y in range(540,h):
            pygame.draw.line(fade,(10,16,21,int(220*(y-540)/(h-540))),(0,y),(w,y))
        s.blit(fade,(0,0))
        self.backgrounds[key]=s
        return s

    def hero(self, hero, height=260, facing=1):
        key=(hero,height,facing)
        if key in self.sprites:
            return self.sprites[key]
        s=pygame.Surface((240,330),pygame.SRCALPHA)
        h=HEROES[hero]
        c=h["color"]
        dark=mix(c,(12,20,28),.72)
        mid=mix(c,(24,31,39),.42)
        light=mix(c,(239,225,190),.38)
        outline=(8,14,20)
        def poly(points,color,edge=True):
            pygame.draw.polygon(s,color,points)
            if edge: pygame.draw.polygon(s,outline,points,3)
        def line(a,b,color,width=3): pygame.draw.line(s,color,a,b,width)
        pygame.draw.ellipse(s,(0,0,0,80),(44,301,157,19))
        # Long cloak, with contrasting side folds.
        poly([(106,82),(158,92),(174,153),(198,289),(148,281),(130,301),(78,284),(43,297),(72,174),(77,111)],dark)
        poly([(80,121),(99,107),(99,221),(66,278),(53,286)],mid,False)
        line((160,130),(180,278),mix(c,outline,.78),3)
        # Boots and leg armor.
        for x in (100,140):
            poly([(x-15,216),(x+12,216),(x+10,286),(x+16,303),(x-20,303),(x-16,280)],(26,34,43))
            line((x-12,250),(x+6,253),mid,3)
        # Torso / tunic.
        poly([(94,100),(146,99),(163,132),(151,218),(91,218),(80,134)],mid)
        poly([(96,106),(143,106),(144,145),(122,165),(94,145)],light if hero in ("knight","warden") else dark)
        line((122,111),(122,164),GOLD,2)
        poly([(85,194),(155,194),(154,207),(87,208)],(32,30,30))
        pygame.draw.rect(s,GOLD,(117,194,13,12),2)
        # Head, neck and hood.
        poly([(108,79),(136,79),(137,106),(108,107)],(130,112,97))
        poly([(99,45),(124,33),(148,49),(145,85),(128,98),(105,84)],(167,143,118))
        poly([(95,49),(104,30),(132,23),(153,44),(151,72),(139,54),(108,55),(102,79)],dark)
        if hero in ("knight","warden"):
            poly([(97,48),(109,29),(137,32),(151,51),(145,87),(127,100),(106,84)],mid)
            poly([(104,55),(143,53),(141,67),(106,68)],(12,21,29))
            line((120,60),(140,60),light,2)
            line((127,69),(127,88),light,2)
            if hero=="knight": poly([(116,32),(105,8),(127,14),(136,32)],c)
            else:
                poly([(102,42),(88,19),(110,31)],c)
                poly([(140,39),(158,15),(148,47)],c)
        elif hero=="rogue":
            poly([(99,69),(147,65),(140,89),(123,99),(105,86)],dark)
            line((108,61),(118,59),light,2);line((130,59),(140,60),light,2)
        elif hero=="mage":
            poly([(96,52),(106,22),(135,10),(132,36),(156,56)],dark)
            line((107,54),(145,56),c,3)
        elif hero=="priest":
            pygame.draw.circle(s,c,(124,57),43,2)
            pygame.draw.circle(s,mix(c,outline,.5),(124,57),49,1)
            diamond(s,(124,11),6,GOLD)
            poly([(100,44),(110,31),(139,35),(151,56),(132,46),(111,49),(103,75)],(209,204,183))
        else:
            poly([(96,56),(108,28),(138,29),(153,53),(136,51),(117,48),(100,80)],dark)
        # Distinct silhouettes: shields, bow, floating flame, staff, twin blades, spear.
        if hero=="knight":
            poly([(87,111),(65,113),(55,174),(73,183),(99,139)],mid)
            poly([(41,147),(88,132),(106,151),(100,213),(77,246),(47,218)],dark)
            poly([(49,153),(85,141),(97,155),(92,208),(76,232),(55,212)],mid)
            line((76,154),(76,214),light,3);line((58,181),(92,174),light,3)
            poly([(149,111),(167,114),(184,156),(170,165),(145,137)],mid)
            poly([(175,169),(188,165),(201,68),(193,48),(185,67)],light)
            line((170,169),(201,171),GOLD,5);line((184,171),(182,190),dark,8)
        elif hero=="ranger":
            poly([(91,112),(76,119),(71,172),(91,172),(107,139)],mid)
            poly([(145,112),(158,119),(169,162),(190,172),(183,184),(149,169),(134,139)],mid)
            pygame.draw.arc(s,c,(143,72,72,184),-1.3,1.3,5)
            line((189,80),(189,249),light,1)
            line((106,157),(216,152),light,3)
            poly([(214,148),(229,151),(214,157)],GOLD)
            line((100,101),(77,52),dark,9)
            for xx in (73,82,91): line((xx,57),(xx-5,35),c,3)
        elif hero=="mage":
            poly([(94,113),(73,121),(60,171),(74,182),(110,135)],mid)
            poly([(149,116),(171,133),(190,113),(201,125),(174,156),(143,143)],mid)
            poly([(96,208),(151,208),(175,293),(132,281),(120,301),(79,289)],mid)
            glow=pygame.Surface((240,330),pygame.SRCALPHA)
            for r in range(47,9,-3): pygame.draw.circle(glow,(*c,6),(194,87),r)
            s.blit(glow,(0,0))
            poly([(176,100),(174,81),(185,88),(189,52),(203,71),(202,84),(213,71),(213,99),(196,111)],c,False)
            poly([(185,100),(194,76),(201,98),(196,107)],(245,204,120),False)
            line((63,179),(48,291),GOLD,5)
        elif hero=="priest":
            poly([(95,111),(74,117),(59,174),(85,184),(108,138)],mid)
            poly([(146,110),(163,122),(174,164),(161,177),(140,136)],mid)
            poly([(95,198),(151,198),(177,295),(143,282),(120,303),(78,291)],(48,63,82))
            poly([(113,110),(132,111),(140,277),(121,293),(105,276)],(173,174,161))
            line((171,127),(171,302),GOLD,6)
            diamond(s,(171,103),23,c,3)
            diamond(s,(171,103),12,(211,226,221))
            line((171,69),(171,82),GOLD,3)
        elif hero=="rogue":
            poly([(95,111),(74,121),(58,171),(78,181),(111,138)],mid)
            poly([(148,112),(165,124),(187,165),(169,179),(139,138)],mid)
            poly([(60,169),(36,222),(44,238),(77,180)],light)
            poly([(175,170),(211,211),(214,230),(186,210),(164,183)],light)
            line((56,176),(80,187),GOLD,4);line((163,178),(187,163),GOLD,4)
            line((96,127),(149,183),dark,9)
            for i in range(3): diamond(s,(119+i*8,153+i*10),4,GOLD)
        else:
            poly([(92,111),(71,115),(62,164),(86,179),(107,137)],mid)
            poly([(147,110),(169,117),(186,161),(169,180),(137,137)],mid)
            line((183,89),(183,308),GOLD,7)
            poly([(175,89),(181,14),(193,76),(186,98)],light)
            poly([(47,157),(87,146),(99,168),(91,218),(70,243),(45,213)],dark)
            diamond(s,(70,187),19,c,3)
        # Minimal engraved highlights keep the cast coherent.
        line((94,215),(109,218),c,2)
        scaled=pygame.transform.smoothscale(s,(int(height*240/330),height))
        if facing<0: scaled=pygame.transform.flip(scaled,True,False)
        self.sprites[key]=scaled
        return scaled

    def draw_hero(self, surface, hero, center_x, floor_y, height=260, facing=1, time=0, alpha=255, animation="idle"):
        frames=self.animation_frames(hero,animation,height,facing)
        if not frames and animation!="idle":frames=self.animation_frames(hero,"idle",height,facing)
        sprite=frames[int(time*10)%len(frames)] if frames else self.hero(hero,height,facing)
        bob=math.sin(time*1.6+list(HEROES).index(hero)) * (height/220)
        if alpha!=255:
            sprite=sprite.copy();sprite.set_alpha(alpha)
        surface.blit(sprite,(int(center_x-sprite.get_width()/2),int(floor_y-height+bob)))
