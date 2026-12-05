"""Resizable Pygame desktop client, rendered on a 1440 × 900 logical canvas."""
import argparse
import math
import os
import queue
import random
import socket
import time
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from .art import Art, diamond, emblem, mix
from .data import HEROES, SKILLS, NEGATIVE, MAX_ENERGY, default_team, position_text, target_text
from .status import display_statuses, status_text
from .network import NetworkClient
from .server import GameServer

ROOT = Path(__file__).resolve().parent.parent
W, H = 1440, 900
BG = (12, 18, 24)
PANEL = (21, 29, 36)
PANEL2 = (27, 37, 44)
LINE = (51, 63, 67)
GOLD = (206, 171, 107)
TEXT = (230, 229, 218)
MUTED = (139, 155, 158)
TEAL = (113, 186, 164)
RED = (217, 120, 112)


class App:
    def __init__(self, width=1280, height=800):
        pygame.init()
        pygame.key.start_text_input()
        pygame.display.set_caption("霧境遠征 | MISTBOUND — TCP Tactics")
        self.display = pygame.display.set_mode((width, height), pygame.RESIZABLE)
        self.canvas = pygame.Surface((W, H))
        icon = pygame.Surface((48, 48), pygame.SRCALPHA)
        diamond(icon, (24, 24), 21, GOLD, 2)
        emblem(icon, "swords", (24, 24), GOLD, .8)
        pygame.display.set_icon(icon)
        self.clock = pygame.time.Clock()
        self.art = Art()
        self.fonts = {}
        self.text_cache = {}
        self.running = True
        self.screen = "home"
        self.modal = None
        self.buttons = []
        self.mouse = (-1, -1)
        self.size = 3
        self.team = default_team()
        self.slot = 0
        self.inspect_hero = "knight"
        self.net = None
        self.local_server = None
        self.practice = False
        self.username = "遠征者" + str(random.randrange(100, 999))
        self.online = 0
        self.waiting = False
        self.ready = False
        self.room = None
        self.state = None
        self.state_received = 0
        self.selected_skill = None
        self.pending = False
        self.pending_since = 0
        self.reconnecting = None
        self.notices = []
        self.particles = []
        self.effect_time = 0
        self.effect = None
        self.tooltip = None
        self.hovered_unit = None
        self.hovered_preview = None
        self.focus = "host"
        self.fields = {"host": "127.0.0.1", "port": "8765", "username": self.username, "password": ""}
        self.auth = "guest"
        self.connecting = False
        self.previous_screen = "home"
        self.audio = False
        self.sounds = {}
        self._init_audio()

    def _init_audio(self):
        try:
            from array import array
            if not pygame.mixer.get_init():
                pygame.mixer.init(22050, -16, 1, 512)
            freq, _, channels = pygame.mixer.get_init()
            for name, pitch in (("click", 570), ("cast", 330), ("turn", 740)):
                values = array("h")
                for i in range(int(freq*.09)):
                    envelope = (1-i/(freq*.09))**2
                    value = int(1600*envelope*math.sin(2*math.pi*pitch*i/freq))
                    values.extend([value]*channels)
                self.sounds[name] = pygame.mixer.Sound(buffer=values)
            self.audio = True
        except (pygame.error, ImportError):
            pass

    def sound(self, name):
        if self.audio and name in self.sounds:
            self.sounds[name].play()

    def font(self, size, bold=False, serif=False):
        key = (size, bold, serif)
        if key not in self.fonts:
            if serif:
                path = pygame.font.match_font("georgia")
            else:
                candidates = [Path("C:/Windows/Fonts/msjhbd.ttc" if bold else "C:/Windows/Fonts/msjh.ttc"),
                              Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
                              Path("/System/Library/Fonts/PingFang.ttc")]
                path = next((str(p) for p in candidates if p.exists()), None)
                path = path or pygame.font.match_font("notosanscjktc,microsoftjhenghei,pingfangtc,arial")
            self.fonts[key] = pygame.font.Font(path, size)
        return self.fonts[key]

    def text(self, text, x, y, size=18, color=TEXT, bold=False, center=False, serif=False, right=False):
        text = str(text)
        key = (text, size, color, bold, serif)
        if key not in self.text_cache:
            if len(self.text_cache) > 2500:
                self.text_cache.clear()
            self.text_cache[key] = self.font(size, bold, serif).render(text, True, color)
        surf = self.text_cache[key]
        if center: x -= surf.get_width()/2
        if right: x -= surf.get_width()
        self.canvas.blit(surf, (int(x), int(y)))
        return surf.get_width()

    def wrap(self, text, x, y, width, size=16, color=MUTED, leading=None, max_lines=5):
        leading = leading or size+9
        lines, line = [], ""
        f = self.font(size)
        for char in text:
            if char == "\n" or (line and f.size(line+char)[0] > width):
                lines.append(line)
                line = "" if char == "\n" else char
            else:
                line += char
        if line: lines.append(line)
        for i, line in enumerate(lines[:max_lines]):
            if i == max_lines-1 and len(lines)>max_lines:
                line = line[:-1]+"…"
            self.text(line, x, y+i*leading, size, color)
        return len(lines[:max_lines])*leading

    def panel(self, rect, color=PANEL, border=LINE, radius=10):
        pygame.draw.rect(self.canvas, color, rect, border_radius=radius)
        if border:
            pygame.draw.rect(self.canvas, border, rect, 1, border_radius=radius)

    def button(self, rect, label, callback, style="normal", enabled=True, size=18):
        rect = pygame.Rect(rect)
        hover = rect.collidepoint(self.mouse) and (not self.modal or self.drawing_modal)
        fill = (GOLD if style=="gold" else PANEL2) if enabled else (24, 30, 34)
        col = BG if style=="gold" and enabled else TEXT if enabled else (91, 104, 108)
        border = GOLD if style=="gold" else LINE
        if style=="quiet": fill = BG; border = None; col = MUTED
        if hover and enabled: fill = mix(fill, TEXT, .11); border = GOLD
        self.panel(rect, fill, border, 6)
        self.text(label, rect.centerx, rect.y+(rect.h-size)//2-2, size, col, True, center=True)
        if enabled: self.buttons.append((rect, callback))

    def pill(self, label, x, y, color=TEAL, size=13):
        width = self.font(size).size(label)[0]+22
        self.panel((x,y,width,size+16),mix(color,BG,.88),mix(color,BG,.65),5)
        self.text(label,x+11,y+5,size,color)
        return width

    def notice(self, message, color=GOLD):
        self.notices.append((str(message),time.monotonic()+5,color))

    def set_size(self, size):
        self.size = size
        self.team = default_team(size)
        self.slot = 0

    def header(self):
        diamond(self.canvas,(52,42),19,GOLD,1)
        emblem(self.canvas,"swords",(52,42),GOLD,.7)
        self.text("霧境遠征",84,20,24,TEXT,True)
        self.text("M I S T B O U N D",85,51,10,GOLD)
        for x,label,page in ((360,"遠征大廳","home"),(485,"旅者圖鑑","codex"),(610,"玩法指南","guide")):
            active = self.screen==page
            self.text(label,x,31,17,TEXT if active else MUTED,active)
            if active: pygame.draw.line(self.canvas,GOLD,(x,76),(x+70,76),2)
            if self.screen in ("home","codex","guide"):
                self.buttons.append((pygame.Rect(x-8,18,105,48),lambda p=page:self.navigate(p)))
        connected = self.net is not None and self.net.token and self.net.running
        label = f"TCP 已連線  ·  {self.net.latency or 0} ms" if connected else "TCP / IP  ·  回合制策略對戰"
        self.text(label,1378,33,14,TEAL if connected else MUTED,right=True)
        pygame.draw.circle(self.canvas,TEAL if connected else GOLD,(1395,43),3)
        pygame.draw.line(self.canvas,LINE,(32,83),(1408,83))

    def navigate(self, screen):
        self.screen = screen
        self.sound("click")

    def home(self):
        self.canvas.blit(self.art.background(),(0,0))
        now = time.monotonic()
        # The party's original vector illustration is also used in combat.
        for hero,x,floor,height in (("ranger",880,594,300),("priest",1225,591,300),("knight",1050,615,389)):
            self.art.draw_hero(self.canvas,hero,x,floor,height,time=now)
        self.text("A   T A C T I C A L   E X P E D I T I O N",70,142,13,GOLD)
        self.text("霧起之處",65,180,62,TEXT,True)
        self.text("由你決定戰局",65,256,62,TEXT,True)
        pygame.draw.line(self.canvas,GOLD,(70,354),(125,354),2)
        self.wrap("集結旅者，走進霧中的古老競技場。\n站位、技能與每一次選擇，都將改寫結局。",70,377,535,19,MUTED,31)
        self.pill("雙人連線",70,468,GOLD)
        self.pill("速度回合",177,468,MUTED)
        self.pill("前後排戰術",284,468,MUTED)
        self.text("選擇遠征規模",70,539,14,MUTED)
        self.button((205,528,93,39),"2 V 2",lambda:self.set_size(2),"gold" if self.size==2 else "normal",size=15)
        self.button((308,528,93,39),"3 V 3",lambda:self.set_size(3),"gold" if self.size==3 else "normal",size=15)
        self.text("每位玩家控制一支隊伍",420,539,14,MUTED)
        cards = [
            ("01","swords","單人試煉","與暮影教官切磋，熟悉站位與技能。","開始練習",self.start_practice),
            ("02","host","建立遠征","在此電腦開啟伺服器，邀請朋友加入。","建立區網對戰",lambda:self.open_connect("host")),
            ("03","link","加入對戰","輸入主機位址，與另一位旅者相遇。","連線至伺服器",lambda:self.open_connect("join")),
        ]
        for i,(num,icon,title,desc,label,callback) in enumerate(cards):
            x=64+i*440
            hover = pygame.Rect(x,617,426,201).collidepoint(self.mouse)
            self.panel((x,617,426,201),mix(PANEL,PANEL2,.7 if hover else .2),GOLD if hover else LINE,10)
            self.text(num,x+377,636,13,MUTED)
            emblem(self.canvas,icon,(x+39,653),GOLD,.75)
            self.text(title,x+69,638,23,TEXT,True)
            self.text(desc,x+26,686,16,MUTED)
            self.button((x+24,738,378,53),label+"   →",callback,"gold" if i==0 else "normal")
        self.text("原創角色  /  60 項技能  /  伺服器權威同步",66,853,13,MUTED)
        self.text("PYTHON  ×  PYGAME  ×  TCP SOCKET",1374,853,12,GOLD,right=True)

    def open_connect(self, mode):
        self.modal = mode
        self.auth = "guest"
        self.fields["username"] = self.username
        self.focus = "username" if mode=="host" else "host"
        self.connecting = False

    def disconnect(self):
        if self.net: self.net.close()
        self.net = None
        if self.local_server: self.local_server.stop()
        self.local_server = None
        self.room = self.state = None
        self.reconnecting = None
        self.waiting = self.ready = self.pending = False
        self.selected_skill = None

    def start_practice(self):
        self.disconnect()
        self.practice = True
        try:
            self.local_server = GameServer("127.0.0.1",0).start()
            self.connect("127.0.0.1",self.local_server.port,
                         dict(type="LOGIN",username=self.username,guest=True))
            self.modal = None
            self.screen = "connecting"
        except OSError as exc:
            self.notice("無法啟動練習伺服器："+str(exc),RED)

    def connect(self, host, port, login):
        self.net = NetworkClient()
        self.net.connect(host,port,login)
        self.connecting = True

    def submit_connect(self):
        if self.connecting: return
        try:
            port = int(self.fields["port"])
            if not 1<=port<=65535: raise ValueError
        except ValueError:
            self.notice("連接埠須為 1 至 65535",RED); return
        name=self.fields["username"].strip()
        if not 2<=len(name)<=16:
            self.notice("暱稱須為 2 至 16 字",RED); return
        self.practice = False
        self.username = name
        if self.net: self.net.close()
        if self.modal=="host":
            try:
                if not self.local_server:
                    (ROOT/"data").mkdir(exist_ok=True)
                    self.local_server = GameServer("0.0.0.0",port,ROOT/"data/accounts.sqlite3").start()
                host,port = "127.0.0.1",self.local_server.port
            except OSError:
                self.notice("此連接埠無法開啟，請改用其他埠或加入既有伺服器",RED);return
        else:
            host=self.fields["host"].strip()
            if not host:
                self.notice("請輸入伺服器 IP 或主機名稱",RED);return
        self.connect(host,port,dict(type="LOGIN",username=name,guest=self.auth=="guest",
                                  password=self.fields["password"],register=self.auth=="register"))

    def events(self):
        if not self.net: return
        client=self.net
        while True:
            try: msg=client.events.get_nowait()
            except queue.Empty: break
            kind=msg["type"]
            if kind=="LOGIN_OK":
                self.connecting=False
                self.username=msg["username"]
                self.reconnecting=None
                self.modal=None
                self.online=msg["online"]
                if not msg.get("resumed"):
                    self.net.send("MATCH",size=self.size,practice=self.practice)
                    self.screen="lobby"
                    self.waiting=True
            elif kind=="LOBBY": self.online=msg["online"]
            elif kind=="MATCH_WAIT": self.waiting=True
            elif kind=="MATCH_CANCELLED": self.waiting=False
            elif kind=="MATCH_FOUND":
                self.room=msg;self.ready=False;self.waiting=False
                self.size=msg["size"];self.team=default_team(self.size);self.slot=0
                self.screen="setup";self.sound("turn")
            elif kind in ("TEAM_STATUS","PEER_STATUS","RESUMED","BATTLE_START","TURN_RESULT","GAME_OVER"):
                self.room=msg
                self.reconnecting=None
                if "state" in msg:
                    old_revision=self.state["revision"] if self.state else -1
                    self.state=msg["state"];self.state_received=time.monotonic()
                    self.screen="battle";self.pending=False
                    if self.state["revision"]!=old_revision:
                        self.selected_skill=None
                        self.effect=self.state.get("last_action")
                        self.effect_time=time.monotonic()
                        if kind=="TURN_RESULT": self.sound("cast")
                    if self.state["finished"]: self.modal="result"
                else:
                    self.ready=msg["ready"][msg["you"]]
                    self.screen="setup"
            elif kind in ("ERROR","CONNECTION_FAILED","RESUME_FAILED"):
                self.notice(msg.get("message","發生錯誤"),RED)
                self.connecting=False;self.pending=False
                if kind!="ERROR":
                    self.reconnecting=None
                    self.modal=None
                    self.disconnect();self.screen="home"
                elif self.net and not self.net.token:
                    self.net.close()
            elif kind=="RECONNECTING":
                self.reconnecting=msg
            elif kind=="ROOM_CLOSED":
                self.notice(msg["message"]);self.room=None;self.screen="lobby";self.waiting=False
            elif kind=="ROOM_LEFT":
                self.modal=None
                if self.practice:
                    self.disconnect();self.screen="home"
                else:
                    self.room=self.state=None;self.screen="lobby";self.waiting=False
                    self.ready=False
            if self.net is not client:return

    def lobby(self):
        self.canvas.blit(self.art.background(scene="battle"),(0,0))
        self.text("遠征者集結處",720,159,40,TEXT,True,center=True)
        self.text(f"歡迎，{self.username}。等待同樣選擇 {self.size}V{self.size} 的另一位玩家。",720,223,18,MUTED,center=True)
        self.panel((385,294,670,358),PANEL,LINE,12)
        emblem(self.canvas,"link",(720,369),GOLD,1.8)
        self.text("正在尋找對手…" if self.waiting else "準備好再次遠征？",720,417,26,TEXT,True,center=True)
        self.text(f"伺服器在線人數  {self.online}    ·    {self.net.host}:{self.net.port}",720,468,16,TEAL,center=True)
        if self.local_server:
            try:
                addresses=socket.gethostbyname_ex(socket.gethostname())[2]
                address=next((ip for ip in addresses if not ip.startswith("127.")),"本機的區網 IPv4")
            except OSError: address="本機的區網 IPv4"
            self.text(f"朋友請連線至  {address}:{self.local_server.port}",720,506,16,GOLD,center=True)
        self.button((508,567,424,50),"取消配對" if self.waiting else "開始配對",
                    lambda:self.net.send("CANCEL_MATCH") if self.waiting else self.net.send("MATCH",size=self.size))
        self.button((585,688,270,47),"離開伺服器",self.go_home,"quiet",size=16)

    def choose_hero(self, hero):
        if self.ready: return
        existing=next((i for i,h in enumerate(self.team) if h["hero"]==hero),None)
        if existing is not None:
            self.team[self.slot],self.team[existing]=self.team[existing],self.team[self.slot]
        else:
            self.team[self.slot]=dict(hero=hero,skills=list(HEROES[hero]["default"]))
        self.sound("click")

    def swap(self, delta):
        if self.ready:return
        index=self.slot+delta
        if 0<=index<self.size:
            self.team[self.slot],self.team[index]=self.team[index],self.team[self.slot]
            self.slot=index

    def toggle_skill(self, sid):
        if self.ready:return
        skills=self.team[self.slot]["skills"]
        if sid in skills:
            if len(skills)==1:self.notice("每名角色至少需要一項技能");return
            skills.remove(sid)
        elif len(skills)<4: skills.append(sid)
        else:self.notice("最多攜帶 4 項技能，請先取消一項")
        self.sound("click")

    def submit_team(self):
        if not self.ready and self.net:
            self.net.send("TEAM_SELECT",team=self.team)
            self.ready=True

    def setup(self):
        self.canvas.fill(BG)
        self.text("組建你的遠征隊",40,112,33,TEXT,True)
        self.text("先選擇左側站位，再挑選旅者與最多 4 項技能。",42,161,16,MUTED)
        if self.room:
            peer=self.room["players"][1-self.room["you"]]
            self.pill(f"對手  {peer}",1020,120,TEAL)
        self.panel((40,213,282,577),PANEL,LINE)
        self.text("你的陣容",61,233,20,TEXT,True)
        self.text(f"{self.size} / {self.size} 旅者",299,240,13,GOLD,right=True)
        for i,item in enumerate(self.team):
            y=285+i*126
            active=i==self.slot
            self.panel((54,y,254,114),PANEL2 if active else PANEL,GOLD if active else LINE,6)
            self.art.draw_hero(self.canvas,item["hero"],94,y+108,99)
            self.text(f"0{i+1}",130,y+12,12,GOLD)
            self.text("前排" if i==0 else "後排" if i==self.size-1 else "中排",161,y+9,13,MUTED)
            self.text(HEROES[item["hero"]]["name"],130,y+35,20,TEXT,True)
            self.text(f"已裝備 {len(item['skills'])} / 4 技能",130,y+73,13,MUTED)
            self.buttons.append((pygame.Rect(54,y,254,114),lambda n=i:setattr(self,"slot",n)))
        self.text("01 號位最靠近敵方",61,699,14,MUTED)
        self.button((59,733,116,36),"← 向前",lambda:self.swap(-1),enabled=not self.ready and self.slot>0,size=14)
        self.button((185,733,116,36),"向後 →",lambda:self.swap(1),enabled=not self.ready and self.slot<self.size-1,size=14)
        self.text("選擇旅者",346,213,15,GOLD)
        for i,(key,hero) in enumerate(HEROES.items()):
            x=346+i*177
            selected=self.team[self.slot]["hero"]==key
            taken=any(h["hero"]==key for h in self.team)
            self.panel((x,246,164,211),PANEL2 if selected else PANEL,GOLD if selected else LINE,7)
            self.art.draw_hero(self.canvas,key,x+82,400,143)
            self.text(hero["name"],x+82,401,18,TEXT,True,center=True)
            self.text(hero["role"],x+82,431,12,hero["color"],center=True)
            if taken: diamond(self.canvas,(x+145,264),4,GOLD)
            if not self.ready:self.buttons.append((pygame.Rect(x,246,164,211),lambda k=key:self.choose_hero(k)))
        hero_id=self.team[self.slot]["hero"]
        hero=HEROES[hero_id]
        self.text(hero["name"]+"  /  技能配置",346,486,24,TEXT,True)
        self.text(f"HP {hero['hp']}     ATK {hero['atk']}     DEF {hero['defense']}     SPD {hero['spd']}",758,495,15,MUTED)
        self.text(f"已攜帶 {len(self.team[self.slot]['skills'])} / 4",1388,494,15,GOLD,right=True)
        for i,s in enumerate(hero["skills"]):
            x=346+(i%5)*212;y=535+(i//5)*126
            selected=s["id"] in self.team[self.slot]["skills"]
            self.panel((x,y,200,114),PANEL2 if selected else PANEL,GOLD if selected else LINE,6)
            diamond(self.canvas,(x+16,y+20),4,GOLD if selected else LINE,0 if selected else 1)
            self.text(s["name"],x+29,y+8,17,TEXT if selected else MUTED,selected)
            self.text(f"{s['cost']} ◆",x+186,y+11,13,GOLD,right=True)
            self.wrap(s["description"],x+13,y+38,175,12,MUTED,18,3)
            self.text(position_text(s["positions"]),x+13,y+91,11,TEAL if selected else MUTED)
            if not self.ready:self.buttons.append((pygame.Rect(x,y,200,114),lambda sid=s["id"]:self.toggle_skill(sid)))
            if pygame.Rect(x,y,200,114).collidepoint(self.mouse):self.tooltip=(s["description"]+"  目標："+target_text(s["target"]))
        pygame.draw.line(self.canvas,LINE,(40,814),(1400,814))
        self.button((40,837,170,42),"離開房間",self.ask_leave,"quiet",size=16)
        msg="技能限制依角色當前位置判定；倒下後，其餘隊員會向前補位。"
        if self.ready:msg="隊伍已鎖定，正在等待對手完成選擇…"
        self.text(msg,235,847,14,TEAL if self.ready else MUTED)
        self.button((1088,833,312,51),"等待對手準備…" if self.ready else "鎖定隊伍 · 進入戰鬥  →",self.submit_team,"gold",not self.ready,size=17)
        self.peer_overlay()

    def unit_rect(self, unit):
        own=unit["owner"]==self.state["you"]
        pos=unit["pos"]
        if self.state["size"]==2:
            x=[510,285][pos] if own else [930,1155][pos]
        else:
            x=[534,350,166][min(pos,2)] if own else [906,1090,1274][min(pos,2)]
        return pygame.Rect(x-79,244,158,359)

    def select_skill(self, sid):
        self.selected_skill=sid
        self.sound("click")

    def use_skill(self, sid, target=None):
        if self.pending or not self.state or self.state["finished"]:return
        if self.reconnecting or (self.room and not all(self.room["connected"])):return
        self.net.send("USE_SKILL",skill=sid,target=target,actor=self.state["active"],revision=self.state["revision"])
        self.pending=True;self.pending_since=time.monotonic()

    def battle(self):
        if not self.state:return
        self.hovered_unit = self.hovered_preview = None
        self.canvas.blit(self.art.background(scene="battle"),(0,0))
        state=self.state
        active=next((u for u in state["units"] if u["id"]==state["active"]),None)
        mine=bool(active and active["owner"]==state["you"])
        self.text(f"第 {state['round']:02d} 回合",40,108,30,TEXT,True)
        self.text(f"遠征 {self.room['room']}   /   {state['size']} V {state['size']}",42,154,12,MUTED)
        self.pill("你的回合" if mine else "對手行動中" if active else "遠征結束",258,115,GOLD if mine else TEAL)
        if active:
            self.text(HEROES[active["hero"]]["name"],382,120,20,TEXT,True)
        self.text("行動順序",896,115,12,MUTED)
        sequence=([state["active"]] if active else [])+state["queue"]
        for i,uid in enumerate(sequence[:6]):
            u=next(u for u in state["units"] if u["id"]==uid)
            if u["hp"]<=0:continue
            x=895+i*84
            col=GOLD if i==0 else HEROES[u["hero"]]["color"]
            self.panel((x,143,74,32),PANEL,col if i==0 else LINE,4)
            self.text(HEROES[u["hero"]]["name"][:2],x+37,149,13,col,center=True)
        pygame.draw.line(self.canvas,LINE,(40,192),(1400,192))
        self.text("我方  /  "+self.room["players"][state["you"]],52,211,14,TEAL)
        self.text(self.room["players"][1-state["you"]]+"  /  敵方",1387,211,14,RED,right=True)
        diamond(self.canvas,(720,372),28,mix(GOLD,BG,.35),1)
        self.text("VS",720,358,18,GOLD,center=True,serif=True)
        option=next((o for o in state["options"] if o["skill"]==self.selected_skill),None)
        targets=option["targets"] if option and not option["reason"] and mine and not self.pending else []
        previews=option.get("previews",{}) if targets else {}
        now=time.monotonic()
        # Fallen heroes remain as unobtrusive markers, outside active slot placement.
        for owner in (state["you"],1-state["you"]):
            fallen=[u for u in state["units"] if u["owner"]==owner and u["hp"]<=0]
            for i,u in enumerate(fallen):
                x=60+i*155 if owner==state["you"] else 1380-i*155
                self.text(HEROES[u["hero"]]["name"]+" · 倒下",x,575,12,MUTED,right=owner!=state["you"])
        for u in state["units"]:
            if u["hp"]<=0:continue
            rect=self.unit_rect(u);x=rect.centerx
            own=u["owner"]==state["you"]
            is_active=u["id"]==state["active"]
            valid=u["id"] in targets
            hover=rect.collidepoint(self.mouse)
            preview=previews.get(u["id"])
            if is_active or valid:
                pygame.draw.ellipse(self.canvas,mix(GOLD if is_active else TEAL,BG,.6),(x-67,429,134,28))
                pygame.draw.ellipse(self.canvas,GOLD if is_active else TEAL,(x-67,429,134,28),2)
            move_x=0
            if self.effect and self.effect["actor"]==u["id"] and now-self.effect_time<.45:
                move_x=math.sin((now-self.effect_time)/.45*math.pi)*17*(1 if own else -1)
            anim="attack" if self.effect and self.effect["actor"]==u["id"] and now-self.effect_time<.45 else "idle"
            self.art.draw_hero(self.canvas,u["hero"],x+move_x,451,212 if self.size==3 else 230,1 if own else -1,time=now,animation=anim)
            if valid:
                diamond(self.canvas,(x,248+math.sin(now*4)*3),8,TEAL)
            elif is_active:
                self.text("▼",x,250,16,GOLD,center=True)
            if preview:
                self.panel((rect.x,393,158,51),(44,31,30),GOLD if hover else RED,6)
                self.text(f"扣血 {preview['damage']} HP",x,399,19,TEXT,True,center=True)
                self.text(f"傷害 {preview['total']} · 吸收 {preview['absorbed']}",x,426,11,GOLD,center=True)
            self.panel((rect.x,451,158,150),PANEL2 if is_active else PANEL,
                       TEAL if valid and hover else GOLD if is_active else LINE,6)
            self.text(HEROES[u["hero"]]["name"],x,459,17,TEXT,True,center=True)
            hp_rect=pygame.Rect(rect.x+12,490,134,7)
            pygame.draw.rect(self.canvas,(44,45,46),hp_rect,border_radius=3)
            hp_width=max(1,int(hp_rect.w*u["hp"]/u["max_hp"]))
            pygame.draw.rect(self.canvas,TEAL if own else RED,(hp_rect.x,hp_rect.y,hp_width,7),border_radius=3)
            if preview and preview["damage"]:
                remaining=int(hp_rect.w*preview["remaining_hp"]/u["max_hp"])
                pygame.draw.rect(self.canvas,GOLD,(hp_rect.x+remaining,hp_rect.y,hp_width-remaining,7))
            self.text(f"{u['hp']} / {u['max_hp']}",rect.x+12,505,11,MUTED)
            if u["shield"]:self.text(f"盾 {u['shield']}",rect.right-12,505,11,GOLD,right=True)
            else:self.text(f"◆ {u['energy']}",rect.right-12,505,11,TEAL,right=True)
            statuses=display_statuses(u["statuses"])
            if statuses:
                pygame.draw.line(self.canvas,LINE,(rect.x+10,526),(rect.right-10,526))
                for j,status in enumerate(statuses[:3]):
                    col=RED if status["name"] in NEGATIVE else TEAL
                    self.text(status_text(status),rect.x+10,534+j*17,11,col)
                if len(statuses)>3:self.text(f"另有 {len(statuses)-3} 種狀態 · 移入查看",rect.x+10,584,10,MUTED)
            else:
                self.text("無狀態效果",x,547,11,MUTED,center=True)
            if valid:self.buttons.append((rect,lambda tid=u["id"]:self.use_skill(self.selected_skill,tid)))
            if hover:
                self.hovered_unit=u
                self.hovered_preview=preview
        # Floating combat numbers from authoritative TURN_RESULT.
        if self.effect and now-self.effect_time<1.25:
            t=now-self.effect_time
            for imp in self.effect["impacts"]:
                u=next(u for u in state["units"] if u["id"]==imp["target"])
                r=self.unit_rect(u)
                label=f"-{imp['damage']}" if imp["damage"] else f"+{imp['heal']}" if imp["heal"] else f"盾 +{imp['shield']}" if imp["shield"] else ""
                if label:self.text(label,r.centerx,325-t*50,31,RED if imp["damage"] else TEAL,True,center=True)
                if t<.5:
                    col=RED if imp["damage"] else TEAL
                    radius=int(20+t*95)
                    pygame.draw.circle(self.canvas,mix(col,BG,min(1,t*1.5)),(r.centerx,392),radius,2)
                    for ray in range(6):
                        angle=ray*math.pi/3+t
                        p1=(r.centerx+math.cos(angle)*radius,392+math.sin(angle)*radius)
                        p2=(r.centerx+math.cos(angle)*(radius+12),392+math.sin(angle)*(radius+12))
                        pygame.draw.line(self.canvas,col,p1,p2,2)
        self.combat_controls(active,mine)
        self.peer_overlay()

    def battle_inspector(self):
        """Use the existing log column for readable target and status details."""
        u=self.hovered_unit
        if not u:
            self.text("戰鬥紀錄",1110,633,16,GOLD,True)
            for i,line in enumerate(self.state["log"][-6:]):
                self.wrap(line,1110,671+i*28,270,12,MUTED,15,1)
            return
        self.text(HEROES[u["hero"]]["name"]+" · 狀態",1110,633,16,GOLD,True)
        self.text(f"HP {u['hp']}/{u['max_hp']} · 護盾 {u['shield']} · 能量 {u['energy']}/{MAX_ENERGY}",1110,662,12,MUTED)
        preview=self.hovered_preview
        if preview:
            self.text(f"本次扣血 {preview['damage']} HP",1110,688,21,TEXT,True)
            self.text(f"傷害 {preview['total']} · 護盾吸收 {preview['absorbed']}",1110,721,12,GOLD)
            self.text(f"已計防禦 {preview['defense']:g} · 易傷 +{preview['vulnerability']*100:g}%",1110,744,11,MUTED)
            y=769
        else:
            self.text(f"ATK {u['atk']} · DEF {u['defense']} · SPD {u['spd']}",1110,690,12,MUTED)
            y=723
        statuses=display_statuses(u["statuses"])
        # Three priority effects remain on the character card at all times.
        # This column expands the complete list, including all other buffs.
        if not statuses:
            self.text("目前沒有狀態效果",1110,y,12,MUTED)
            return
        leading=min(19,(855-y)//len(statuses))
        if leading<13:
            y=737
            leading=13
            # The compact header leaves room for every possible status type.
            pygame.draw.rect(self.canvas,PANEL,(1108,739,278,119))
        for i,status in enumerate(statuses):
            self.text(status_text(status),1110,y+i*leading,11,RED if status["name"] in NEGATIVE else TEAL)

    def combat_controls(self, active, mine):
        state=self.state
        self.panel((32,611,1376,257),PANEL,LINE,10)
        pygame.draw.line(self.canvas,LINE,(1086,630),(1086,849))
        self.battle_inspector()
        if not active:
            self.text("遠征已結束",75,654,28,TEXT,True)
            self.button((75,724,262,55),"查看戰果",lambda:setattr(self,"modal","result"),"gold")
            return
        h=HEROES[active["hero"]]
        self.text(h["name"],56,630,23,TEXT,True)
        attack_selected=any(o["skill"]==self.selected_skill and o.get("previews") for o in state["options"])
        hint="目標上方顯示實際扣血；已計入易傷與護盾" if mine and attack_selected else "選擇技能，再點擊亮起的角色施放" if mine else "觀察戰況，準備你的下一步"
        self.text(hint,258,637,14,MUTED)
        for i in range(MAX_ENERGY):
            diamond(self.canvas,(790+i*17,646),5,GOLD if i<active["energy"] else LINE)
        remaining=max(0,self.room["turn_remaining"]-(time.monotonic()-self.state_received))
        self.text(f"{math.ceil(remaining):02d}s",1048,632,20,GOLD if mine else MUTED,right=True)
        if mine:
            for i,sid in enumerate(active["skills"]):
                spec=SKILLS[active["hero"]][sid]
                opt=next(o for o in state["options"] if o["skill"]==sid)
                reason=opt["reason"]
                x=56+i*251
                selected=self.selected_skill==sid
                rect=pygame.Rect(x,680,237,112)
                col=GOLD if selected else LINE
                self.panel(rect,PANEL2 if selected else (18,26,33),col,6)
                emblem(self.canvas,spec["kind"],(x+25,708),GOLD if not reason else MUTED,.55)
                self.text(spec["name"],x+48,693,18,TEXT if not reason else MUTED,True)
                self.text(str(spec["cost"])+" ◆",x+222,697,13,GOLD,right=True)
                self.wrap(spec["description"],x+14,730,209,12,MUTED,18,2)
                self.text(reason or ("點擊選擇目標" if selected else "按 "+str(i+1)+" 選擇"),x+14,772,11,RED if reason else TEAL if selected else MUTED)
                if not reason and not self.pending:self.buttons.append((rect,lambda s=sid:self.select_skill(s)))
                if rect.collidepoint(self.mouse):self.tooltip=spec["description"]+"  |  "+position_text(spec["positions"])+"  |  "+target_text(spec["target"])
            self.button((56,810,183,35),"凝神休整  +3 ◆",lambda:self.use_skill("__rest"),enabled=not self.pending,size=13)
            self.button((249,810,152,35),"向前移位  +8 盾",lambda:self.use_skill("__forward"),enabled=not self.pending and active["pos"]>0,size=13)
            alive=sum(u["hp"]>0 and u["owner"]==state["you"] for u in state["units"])
            self.button((411,810,152,35),"向後移位  +8 盾",lambda:self.use_skill("__back"),enabled=not self.pending and active["pos"]<alive-1,size=13)
            self.text("每次輪到角色，回復 2 點能量",1053,820,12,MUTED,right=True)
        else:
            emblem(self.canvas,"swords",(111,735),GOLD,1.4)
            self.text("對手正在思考…" if not self.practice else "暮影教官正在行動…",169,707,25,TEXT,True)
            self.text("點擊角色可查看狀態。下個回合開始時會重新依速度排序。",169,755,15,MUTED)
        self.button((1291,104,110,32),"離開對戰",self.ask_leave,"quiet",size=12)

    def peer_overlay(self):
        if not self.room or all(self.room.get("connected",[True,True])):return
        self.panel((457,197,526,45),(43,35,28),GOLD,6)
        left=max(self.room.get("reconnect_left",[30,30]))
        self.text(f"對手暫時離線 · 戰鬥暫停，保留約 {math.ceil(left)} 秒重連機會",720,209,14,GOLD,center=True)

    def codex(self):
        self.canvas.fill(BG)
        self.text("霧中的旅者",45,121,36,TEXT,True)
        self.text("六種職業，六十種選擇。每一次搭配，都是不同的遠征。",47,176,17,MUTED)
        for i,(key,h) in enumerate(HEROES.items()):
            x=45+(i%3)*465;y=238+(i//3)*294
            self.panel((x,y,444,274),PANEL,LINE)
            self.art.draw_hero(self.canvas,key,x+85,y+258,235)
            self.text(h["title"],x+166,y+26,12,h["color"],serif=True)
            self.text(h["name"],x+163,y+53,28,TEXT,True)
            self.text(h["role"],x+165,y+96,15,h["color"])
            self.wrap(h["lore"],x+165,y+135,248,15,MUTED,25,3)
            self.text(f"HP {h['hp']}   ATK {h['atk']}",x+165,y+218,14,TEXT)
            self.text(f"DEF {h['defense']}   SPD {h['spd']}   /   10 技能",x+165,y+243,12,MUTED)

    def guide(self):
        self.canvas.fill(BG)
        self.text("出發前的一點指引",45,121,36,TEXT,True)
        self.text("從站位開始思考，用每一步改變戰局。",47,178,17,MUTED)
        guides=[("01","集結與配技","兩位玩家各控制 2 或 3 名不同角色。點擊左側站位，再從六種職業選角。每名角色可從十項技能中裝備一至四項；向前、向後按鈕可調整陣容。"),
                ("02","站位與目標","1 號位最接近敵人，2、3 號位在後。技能卡顯示可用站位與目標；攻擊前排或後排的技能只會亮起合法目標。移位能打亂陣容，倒下後隊友會自動補位。"),
                ("03","速度與能量","每回合按 SPD 排序，同速隨機。加速與緩速會影響下個回合。能量上限為 6，每次行動開始回復 2 點。凝神休整再回復 3 點，也可用一回合調整站位並獲得 8 護盾。"),
                ("04","狀態與勝負","選擇攻擊後，目標上方會顯示計入易傷、護盾的實際扣血。中毒與燃燒穿透護盾，狀態欄顯示每次傷害與剩餘回合。同名狀態保留最大效果與最長回合。全滅敵方即獲勝。"),
                ("05","與朋友連線","一台電腦點「建立遠征」，朋友點「加入對戰」，輸入主機的區網 IPv4 與相同連接埠（預設 8765）。雙方選相同的 2V2 或 3V3，伺服器即會自動配對。"),
                ("06","行動與重連","按 1–4 選技能，再點亮起的角色施放。每次行動限時 45 秒，逾時自動休整；網路中斷會自動重試，戰鬥暫停最多 30 秒，逾時判棄權。Esc 可返回或開啟離開確認。")]
        for i,(number,title,body) in enumerate(guides):
            x=45+(i%3)*465;y=244+(i//3)*285
            self.panel((x,y,444,260),PANEL,LINE)
            self.text(number,x+23,y+23,15,GOLD,serif=True)
            self.text(title,x+67,y+21,24,TEXT,True)
            self.wrap(body,x+25,y+78,391,17,MUTED,29,6)

    def go_home(self):
        self.disconnect();self.screen="home";self.modal=None

    def ask_leave(self):
        self.modal="leave"

    def leave_room(self):
        if self.net:self.net.send("LEAVE")
        self.modal=None

    def field(self,key,label,x,y,width,password=False):
        self.text(label,x,y,14,MUTED)
        rect=pygame.Rect(x,y+27,width,48)
        self.panel(rect,(14,21,27),GOLD if self.focus==key else LINE,5)
        value=self.fields[key]
        shown="●"*len(value) if password else value
        f=self.font(18)
        while shown and f.size(shown)[0]>width-34:shown=shown[1:]
        self.text(shown or ("至少 6 字元" if password else ""),x+14,y+39,18,TEXT if value else MUTED)
        if self.focus==key and int(time.monotonic()*2)%2==0:
            caret=x+15+f.size(shown)[0]
            pygame.draw.line(self.canvas,GOLD,(caret,y+39),(caret,y+61))
        self.buttons.append((rect,lambda:setattr(self,"focus",key)))

    def modal_view(self):
        shade=pygame.Surface((W,H),pygame.SRCALPHA);shade.fill((3,8,13,210));self.canvas.blit(shade,(0,0))
        self.buttons=[]
        self.drawing_modal=True
        if self.modal in ("host","join"):
            host=self.modal=="host"
            self.panel((424,159,592,589),PANEL,LINE,12)
            self.text("建立區網遠征" if host else "與另一位旅者相遇",460,192,29,TEXT,True)
            self.text("主機會同時作為玩家與 TCP 伺服器。" if host else "輸入伺服器的 IP 位址與連接埠。",461,240,16,MUTED)
            self.button((949,184,38,38),"×",lambda:setattr(self,"modal",None),"quiet",size=24)
            for i,(key,title) in enumerate((("guest","快速暱稱"),("login","帳號登入"),("register","註冊帳號"))):
                self.button((459+i*177,284,165,37),title,lambda k=key:setattr(self,"auth",k),"gold" if self.auth==key else "normal",not self.connecting,size=14)
            if host:
                self.text("監聽所有區網介面  ·  0.0.0.0",461,350,15,TEAL)
            else:self.field("host","伺服器位址",460,342,344)
            self.field("port","連接埠",823,342,157)
            self.field("username","玩家暱稱 / 帳號",460,440,520)
            if self.auth!="guest":self.field("password","密碼",460,535,520,True)
            else:
                self.wrap("快速暱稱不需註冊。雙方登入後，選擇相同規模即可自動配對。",462,548,510,15,MUTED,25,2)
            self.button((460,651,520,56),"連線中…" if self.connecting else "開啟伺服器並配對  →" if host else "連線並配對  →",self.submit_connect,"gold",not self.connecting)
        elif self.modal=="leave":
            self.panel((474,295,492,290),PANEL,LINE,12)
            self.text("離開這次遠征？",720,334,28,TEXT,True,center=True)
            self.text("戰鬥中離開將視為棄權。",720,393,17,MUTED,center=True)
            if self.local_server and not self.practice:
                self.text("離開房間後，主機仍可繼續配對。",720,426,14,GOLD,center=True)
            self.button((508,490,201,52),"繼續遠征",lambda:setattr(self,"modal",None))
            self.button((729,490,201,52),"確認離開",self.leave_room,"gold")
        elif self.modal=="result" and self.state:
            won=self.state["winner"]==self.state["you"]
            draw=self.state["winner"] is None
            col=GOLD if won else MUTED
            self.panel((432,222,576,456),PANEL,col,12)
            emblem(self.canvas,"shield" if won else "swords",(720,292),col,1.8)
            self.text("E X P E D I T I O N   C O M P L E T E",720,351,12,col,center=True)
            self.text("榮耀歸來" if won else "勢均力敵" if draw else "此行未竟",720,392,46,TEXT,True,center=True)
            self.text("你們守住了霧中的微光。" if won else "整裝之後，再次出發。",720,469,18,MUTED,center=True)
            self.text(f"歷經 {self.state['round']} 回合   ·   {self.state['size']} V {self.state['size']}",720,516,15,GOLD,center=True)
            self.button((466,574,248,56),"再戰一場",self.rematch,"gold")
            self.button((730,574,244,56),"返回大廳",self.leave_room)
        self.drawing_modal=False

    def rematch(self):
        if self.net:
            self.net.send("MATCH",size=self.size,practice=self.practice)
            self.modal=None;self.state=None;self.room=None;self.screen="lobby";self.waiting=True

    def key(self,event):
        if event.key==pygame.K_F12:
            (ROOT/"screenshots").mkdir(exist_ok=True)
            path=ROOT/"screenshots"/(time.strftime("%Y%m%d-%H%M%S")+".png")
            pygame.image.save(self.canvas,str(path));self.notice("截圖已儲存至 screenshots 資料夾")
            return
        if self.modal in ("host","join"):
            keys=["username","port"] if self.modal=="host" else ["host","port","username"]
            if self.auth!="guest":keys.append("password")
            if event.key==pygame.K_TAB:
                self.focus=keys[(keys.index(self.focus)+1)%len(keys)] if self.focus in keys else keys[0]
            elif event.key==pygame.K_BACKSPACE:
                self.fields[self.focus]=self.fields[self.focus][:-1]
            elif event.key==pygame.K_RETURN:self.submit_connect()
            elif event.key==pygame.K_ESCAPE:self.modal=None
            elif event.key==pygame.K_a and event.mod&pygame.KMOD_CTRL:self.fields[self.focus]=""
            return
        if event.key==pygame.K_ESCAPE:
            if self.modal:self.modal=None
            elif self.screen in ("setup","battle"):self.ask_leave()
            elif self.screen=="lobby":self.go_home()
            else:self.screen="home"
        elif self.screen=="battle" and not self.modal and not self.pending:
            index=event.key-pygame.K_1
            if 0<=index<len(self.state.get("options",[])):
                option=self.state["options"][index]
                if not option["reason"]:self.select_skill(option["skill"])

    def render(self):
        self.buttons=[];self.tooltip=None;self.drawing_modal=False
        if self.screen=="home":self.home()
        elif self.screen=="setup":self.setup()
        elif self.screen=="battle":self.battle()
        elif self.screen=="lobby":self.lobby()
        elif self.screen=="codex":self.codex()
        elif self.screen=="guide":self.guide()
        else:
            self.canvas.blit(self.art.background(),(0,0))
            self.text("正在開啟遠征…",720,420,30,TEXT,True,center=True)
        self.header()
        if self.tooltip and not self.modal:
            if self.screen=="setup":
                self.panel((346,783,1050,28),(14,23,29),LINE,4)
                self.text(self.tooltip,871,789,12,TEXT,center=True)
            else:
                self.panel((220,874,1000,25),(14,23,29),LINE,4)
                self.text(self.tooltip,720,879,11,TEXT,center=True)
        if self.modal:self.modal_view()
        if self.reconnecting:
            self.panel((435,90,570,62),(43,35,28),GOLD,8)
            self.text(f"正在重新連線… 剩餘 {self.reconnecting['remaining']} 秒",720,109,20,GOLD,True,center=True)
        now=time.monotonic()
        self.notices=[n for n in self.notices if n[1]>now]
        for i,(msg,_,col) in enumerate(self.notices[-2:]):
            width=min(1250,self.font(16).size(msg)[0]+52)
            self.panel(((W-width)//2,92+i*51,width,42),(34,35,33),col,6)
            self.text(msg,W//2,103+i*51,16,col,center=True)

    def run(self, screenshot=None):
        if screenshot:
            self.render();pygame.image.save(self.canvas,str(screenshot));return
        while self.running:
            self.events()
            dw,dh=self.display.get_size()
            scale=min(dw/W,dh/H)
            ox,oy=(dw-W*scale)/2,(dh-H*scale)/2
            px,py=pygame.mouse.get_pos()
            self.mouse=((px-ox)/scale,(py-oy)/scale)
            for event in pygame.event.get():
                if event.type==pygame.QUIT:self.running=False
                elif event.type==pygame.KEYDOWN:self.key(event)
                elif event.type==pygame.TEXTINPUT and self.modal in ("host","join"):
                    key=self.focus
                    text="".join(c for c in event.text if ord(c)>=32)
                    if key=="port":text="".join(c for c in text if c.isascii() and c.isdigit())
                    limit={"port":5,"username":16,"host":253,"password":128}[key]
                    self.fields[key]=(self.fields[key]+text)[:limit]
                elif event.type==pygame.MOUSEBUTTONDOWN and event.button==1:
                    mx,my=(event.pos[0]-ox)/scale,(event.pos[1]-oy)/scale
                    for rect,callback in reversed(self.buttons):
                        if rect.collidepoint(mx,my):
                            callback();break
            if self.pending and time.monotonic()-self.pending_since>5:self.pending=False
            self.render()
            self.display.fill((5,9,13))
            frame=pygame.transform.smoothscale(self.canvas,(max(1,int(W*scale)),max(1,int(H*scale))))
            self.display.blit(frame,(int(ox),int(oy)))
            pygame.display.flip()
            self.clock.tick(60)
        self.disconnect()
        pygame.quit()


def main():
    parser=argparse.ArgumentParser(description="霧境遠征 Pygame 客戶端")
    parser.add_argument("--width",type=int,default=1280)
    parser.add_argument("--height",type=int,default=800)
    parser.add_argument("--screenshot",type=Path)
    args=parser.parse_args()
    app=App(args.width,args.height)
    app.run(args.screenshot)


if __name__=="__main__":main()
