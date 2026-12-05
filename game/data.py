"""Shared, serializable hero and skill definitions. All numbers live here."""

MAX_ENERGY = 6
TURN_SECONDS = 45
RECONNECT_SECONDS = 30
DOT_DAMAGE = {"poison": 8, "burn": 9}


def skill(key, name, kind, power, cost=2, positions=(0, 1, 2), target="enemy_any",
          effect=None, duration=2, move=0, description="", dot_damage=None):
    return dict(id=key, name=name, kind=kind, power=power, cost=cost,
                positions=list(positions), target=target, effect=effect,
                duration=duration, move=move, description=description,
                dot_damage=DOT_DAMAGE.get(effect) if dot_damage is None else dot_damage)


HEROES = {
    "knight": dict(name="誓約騎士", title="THE VANGUARD", role="守護 · 前排", color=(206, 168, 98),
                   hp=128, atk=23, defense=9, spd=8, default=["slash", "bulwark", "rally", "bash"],
                   lore="以鋼鐵立下誓約，為身後的人守住最後一道光。", skills=[
        skill("slash", "誓約斬擊", "attack", 1.15, 1, (0, 1), "enemy_front", description="攻擊敵方前排，造成 115% 攻擊傷害。"),
        skill("bulwark", "不破壁壘", "shield", 28, 2, target="ally_any", description="為一名友軍賦予 28 點護盾，持續 2 次行動。"),
        skill("rally", "戰旗高揚", "buff", .30, 2, target="ally_all", effect="attack", description="全隊攻擊提升 30%，持續 2 次行動。"),
        skill("bash", "盾牌衝撞", "attack", .8, 2, (0, 1), "enemy_front", effect="slow", move=1, description="造成 80% 傷害、緩速 2 次行動，並擊退一個位置。"),
        skill("smite", "破甲重擊", "attack", 1.45, 3, (0, 1), "enemy_any", effect="vulnerable", description="造成 145% 傷害並使目標易傷 2 次行動。"),
        skill("mend", "堅毅復甦", "heal", 30, 2, target="self", description="恢復自身 30 點生命。"),
        skill("fortify", "鋼鐵意志", "buff", .5, 2, target="self", effect="defense", description="自身防禦提升 50%，持續 2 次行動。"),
        skill("sweep", "橫掃千軍", "attack", .65, 3, (0,), "enemy_all", description="對所有敵人造成 65% 攻擊傷害。"),
        skill("advance", "重整陣線", "shield", 15, 1, target="self", move=-1, description="自身獲得 15 點護盾，並向前移動一位。"),
        skill("purify", "誓言淨化", "cleanse", 12, 2, target="ally_any", description="移除友軍所有負面狀態，恢復 12 點生命。"),
    ]),
    "ranger": dict(name="逐影遊俠", title="THE WAYFARER", role="狙擊 · 後排", color=(104, 179, 160),
                   hp=88, atk=26, defense=4, spd=15, default=["arrow", "poison", "snipe", "wind"],
                   lore="林間沒有無聲的風，只有尚未離弦的箭。", skills=[
        skill("arrow", "穿林之箭", "attack", 1.05, 1, (1, 2), description="從後排射擊，造成 105% 攻擊傷害。"),
        skill("poison", "淬毒箭矢", "attack", .65, 2, (1, 2), effect="poison", duration=3, description="造成 65% 傷害，附加中毒：每次行動損失 8 HP，共 3 次。"),
        skill("snipe", "獵鷹狙擊", "attack", 1.7, 4, (1, 2), "enemy_rear", description="精準狙擊敵方最後排，造成 170% 傷害。"),
        skill("wind", "疾風步伐", "buff", .4, 1, target="self", effect="haste", move=1, description="自身加速 2 次行動，並向後移動一位。"),
        skill("volley", "箭雨", "attack", .65, 3, (1, 2), "enemy_all", description="對所有敵人造成 65% 攻擊傷害。"),
        skill("mark", "獵物印記", "debuff", .25, 1, effect="vulnerable", duration=3, description="標記敵人，受到的傷害增加 25%，持續 3 次行動。"),
        skill("bandage", "野外急救", "heal", 26, 2, target="ally_any", description="恢復一名友軍 26 點生命。"),
        skill("kick", "近身踢擊", "attack", .9, 1, (0,), "enemy_front", move=1, description="前排使用，造成 90% 傷害，將目標擊退一位。"),
        skill("focus", "凝神屏息", "energy", 3, 0, target="self", description="恢復自身 3 點能量（上限 6）。"),
        skill("pierce", "破風矢", "attack", 1.3, 3, (1, 2), effect="pierce", description="無視防禦，造成 130% 攻擊傷害。"),
    ]),
    "mage": dict(name="燼火術士", title="THE EMBER", role="法術 · 後排", color=(216, 113, 88),
                 hp=78, atk=30, defense=3, spd=11, default=["spark", "fireball", "burn", "barrier"],
                 lore="她將舊世界的灰燼，點成照亮深淵的火。", skills=[
        skill("spark", "燼火飛彈", "attack", 1.0, 1, (1, 2), description="從後排施法，造成 100% 攻擊傷害。"),
        skill("fireball", "隕火降臨", "attack", .85, 4, (1, 2), "enemy_all", description="對所有敵人造成 85% 攻擊傷害。"),
        skill("burn", "餘燼烙印", "attack", .7, 2, effect="burn", duration=3, description="造成 70% 傷害並灼燒：每次行動損失 9 HP，共 3 次。"),
        skill("barrier", "熾焰結界", "shield", 25, 2, target="ally_any", description="為一名友軍賦予 25 點護盾，持續 2 次行動。"),
        skill("nova", "焚星", "attack", 1.9, 5, (1, 2), description="凝聚火焰，造成 190% 攻擊傷害。"),
        skill("weaken", "灰燼詛咒", "debuff", .3, 2, effect="weak", duration=3, description="降低敵人 30% 攻擊，持續 3 次行動。"),
        skill("flare", "閃燃", "attack", 1.2, 2, (0, 1, 2), "enemy_front", description="在任意站位，對敵方前排造成 120% 傷害。"),
        skill("mana", "汲取火種", "energy", 3, 0, target="self", description="恢復自身 3 點能量。"),
        skill("blink", "焰影轉移", "shield", 12, 1, target="self", move=1, description="獲得 12 點護盾並向後移動一位。"),
        skill("dispel", "淨焰", "cleanse", 15, 2, target="ally_any", description="清除一名友軍所有負面狀態，恢復 15 點生命。"),
    ]),
    "priest": dict(name="曦光祭司", title="THE DAWNLIGHT", role="支援 · 後排", color=(139, 170, 213),
                   hp=92, atk=19, defense=5, spd=10, default=["light", "heal", "prayer", "cleanse"],
                   lore="即使黎明尚遠，也總有人願意守護微光。", skills=[
        skill("light", "曦光裁決", "attack", 1.1, 1, description="對一名敵人造成 110% 攻擊傷害。"),
        skill("heal", "療癒之光", "heal", 37, 2, (1, 2), "ally_any", description="從後排治療一名友軍，恢復 37 點生命。"),
        skill("prayer", "晨曦禱言", "heal", 21, 4, (1, 2), "ally_all", description="恢復全隊各 21 點生命。"),
        skill("cleanse", "驅散陰霾", "cleanse", 18, 2, target="ally_any", description="清除一名友軍所有負面狀態，恢復 18 點生命。"),
        skill("ward", "聖光庇護", "shield", 32, 2, target="ally_any", description="賦予一名友軍 32 點護盾，持續 2 次行動。"),
        skill("blessing", "勇氣祝福", "buff", .35, 2, target="ally_any", effect="attack", duration=3, description="友軍攻擊提升 35%，持續 3 次行動。"),
        skill("frailty", "懺悔", "debuff", .3, 2, effect="weak", description="使敵人攻擊降低 30%，持續 2 次行動。"),
        skill("radiance", "聖光新星", "attack", .65, 3, (1, 2), "enemy_all", description="對所有敵人造成 65% 攻擊傷害。"),
        skill("meditate", "靜心冥想", "energy", 3, 0, target="self", description="恢復自身 3 點能量。"),
        skill("renew", "復甦之歌", "buff", 10, 2, target="ally_any", effect="regen", duration=3, description="友軍每次行動恢復 10 點生命，共 3 次。"),
    ]),
    "rogue": dict(name="夜刃刺客", title="THE NIGHTBLADE", role="突襲 · 前排", color=(173, 136, 194),
                  hp=84, atk=28, defense=4, spd=18, default=["stab", "venom", "lunge", "veil"],
                  lore="在鐘聲落下以前，她的影子早已越過你的防線。", skills=[
        skill("stab", "暗影突刺", "attack", 1.15, 1, (0, 1), description="造成 115% 攻擊傷害。"),
        skill("venom", "蝕骨雙刃", "attack", .7, 2, (0, 1), effect="poison", duration=3, description="造成 70% 傷害，附加 3 次中毒。"),
        skill("lunge", "掠影突襲", "attack", 1.5, 3, (1, 2), "enemy_rear", move=-1, description="襲擊敵方後排，造成 150% 傷害並將目標拉前一位。"),
        skill("veil", "夜幕掩護", "shield", 22, 1, target="self", description="自身獲得 22 點護盾，持續 2 次行動。"),
        skill("execute", "終幕", "attack", 1.85, 4, (0, 1), description="造成 185% 攻擊傷害。"),
        skill("expose", "破綻洞悉", "debuff", .25, 1, effect="vulnerable", duration=3, description="使敵人受到的傷害增加 25%，持續 3 次行動。"),
        skill("haste", "幻影疾行", "buff", .4, 1, target="self", effect="haste", duration=3, description="自身速度提升 40%，持續 3 次行動。"),
        skill("drain", "汲血刃", "attack", 1.0, 2, (0, 1), effect="lifesteal", description="造成 100% 傷害，回復傷害一半的生命。"),
        skill("fan", "飛刃散華", "attack", .65, 3, target="enemy_all", description="對所有敵人造成 65% 攻擊傷害。"),
        skill("retreat", "遁入夜色", "cleanse", 12, 2, target="self", move=1, description="清除自身負面狀態、恢復 12 HP，並後退一位。"),
    ]),
    "warden": dict(name="霜原守衛", title="THE SENTINEL", role="控制 · 前排", color=(117, 170, 192),
                   hp=116, atk=22, defense=8, spd=7, default=["spear", "frost", "wall", "pull"],
                   lore="北境的寒風教會他等待，長槍則教會敵人止步。", skills=[
        skill("spear", "霜鋒穿刺", "attack", 1.2, 1, (0, 1), "enemy_front", description="對敵方前排造成 120% 攻擊傷害。"),
        skill("frost", "凜冬之觸", "attack", .9, 2, effect="slow", duration=3, description="造成 90% 傷害並降低敵人 35% 速度，持續 3 次行動。"),
        skill("wall", "冰晶壁壘", "shield", 19, 3, target="ally_all", description="全隊獲得各 19 點護盾，持續 2 次行動。"),
        skill("pull", "寒鐵鉤索", "attack", .75, 2, target="enemy_rear", move=-1, description="攻擊最後排，造成 75% 傷害並拉前一位。"),
        skill("shatter", "碎冰重擊", "attack", 1.55, 3, (0, 1), effect="vulnerable", description="造成 155% 傷害並附加易傷 2 次行動。"),
        skill("resolve", "北境之心", "heal", 31, 2, target="self", description="恢復自身 31 點生命。"),
        skill("armor", "霜鎧", "buff", .5, 1, target="self", effect="defense", duration=3, description="自身防禦提升 50%，持續 3 次行動。"),
        skill("storm", "暴風雪", "attack", .6, 3, target="enemy_all", effect="slow", description="對敵方全隊造成 60% 傷害並附加緩速 2 次行動。"),
        skill("march", "守衛進軍", "shield", 18, 1, target="self", move=-1, description="獲得 18 點護盾，向前移動一位。"),
        skill("oath", "不屈戰意", "energy", 3, 0, target="self", description="恢復自身 3 點能量。"),
    ]),
}

SKILLS = {hero: {s["id"]: s for s in data["skills"]} for hero, data in HEROES.items()}
NEGATIVE = {"poison", "burn", "slow", "weak", "vulnerable"}
STATUS_NAMES = {"poison": "中毒", "burn": "燃燒", "slow": "緩速", "weak": "虛弱",
                "vulnerable": "易傷", "attack": "強攻", "defense": "堅守",
                "haste": "加速", "regen": "再生"}
DEFAULT_TEAM = ["knight", "ranger", "priest"]


def default_team(size=3, heroes=None):
    return [{"hero": key, "skills": list(HEROES[key]["default"])}
            for key in (heroes or DEFAULT_TEAM)[:size]]


def position_text(positions):
    return "全站位" if len(positions) == 3 else " / ".join(str(p + 1) for p in positions) + " 號位"


def target_text(target):
    return {"enemy_any": "任一敵人", "enemy_front": "敵方最前排", "enemy_rear": "敵方最後排",
            "enemy_all": "敵方全體", "ally_any": "任一友軍", "ally_all": "友方全體", "self": "自身"}[target]
