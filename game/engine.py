"""Pure server-side combat rules; the client never decides damage or turns."""
import copy
import random
from .data import HEROES, SKILLS, MAX_ENERGY, NEGATIVE, STATUS_NAMES
from .status import dot_damage, merge_statuses


class RuleError(ValueError):
    pass


def validate_team(team, size):
    if not isinstance(team, list) or len(team) != size:
        raise RuleError(f"請選擇 {size} 名角色")
    seen = set()
    for item in team:
        if not isinstance(item, dict) or item.get("hero") not in HEROES:
            raise RuleError("角色不存在")
        hero = item["hero"]
        if hero in seen:
            raise RuleError("隊伍內不能有重複角色")
        seen.add(hero)
        skills = item.get("skills")
        if not isinstance(skills, list) or not 1 <= len(skills) <= 4:
            raise RuleError("每名角色須裝備 1 至 4 項技能")
        if any(not isinstance(s, str) or s not in SKILLS[hero] for s in skills):
            raise RuleError("技能不屬於該角色")
        if len(set(skills)) != len(skills):
            raise RuleError("技能不能重複")
    return copy.deepcopy(team)


class Battle:
    def __init__(self, teams, seed=None):
        if len(teams) != 2 or len(teams[0]) not in (2, 3):
            raise RuleError("僅支援雙方各 2 或 3 名角色")
        self.size = len(teams[0])
        self.units = []
        for owner, team in enumerate(teams):
            for pos, item in enumerate(validate_team(team, self.size)):
                h = HEROES[item["hero"]]
                self.units.append(dict(id=f"{owner}:{item['hero']}", hero=item["hero"], owner=owner,
                                       pos=pos, hp=h["hp"], max_hp=h["hp"], atk=h["atk"],
                                       defense=h["defense"], spd=h["spd"], energy=3, shield=0,
                                       shield_turns=0, statuses=[], skills=item["skills"]))
        self.rng = random.Random(seed)
        self.round = 0
        self.queue = []
        self.active_id = None
        self.winner = None
        self.finished = False
        self.log = ["霧門開啟，遠征開始。"]
        self.last_action = None
        self.revision = 0
        self._advance()

    def unit(self, uid):
        return next((u for u in self.units if u["id"] == uid), None)

    def living(self, owner):
        return sorted((u for u in self.units if u["owner"] == owner and u["hp"] > 0), key=lambda u: u["pos"])

    @property
    def active(self):
        return self.unit(self.active_id)

    def stat(self, unit, stat):
        value = unit[stat]
        for status in merge_statuses(unit["statuses"]):
            name = status["name"]
            if stat == "atk" and name in ("attack", "weak"):
                value *= 1 + status["power"] * (-1 if name == "weak" else 1)
            elif stat == "defense" and name == "defense":
                value *= 1 + status["power"]
            elif stat == "spd" and name in ("haste", "slow"):
                value *= 1.4 if name == "haste" else .65
        return value

    def _write(self, text):
        self.log.append(text)
        self.log = self.log[-80:]

    def _label(self, unit):
        return ("曦光" if unit["owner"] == 0 else "暮影") + "·" + HEROES[unit["hero"]]["name"]

    def _victory(self):
        alive = [bool(self.living(i)) for i in (0, 1)]
        if not all(alive):
            self.finished = True
            self.winner = 0 if alive[0] else 1 if alive[1] else None
            self.active_id = None
            self._write("戰鬥結束。" + (f"{'曦光' if self.winner == 0 else '暮影'}隊獲勝。" if self.winner is not None else "雙方平手。"))
        return self.finished

    def _compact(self):
        for owner in (0, 1):
            for i, u in enumerate(self.living(owner)):
                u["pos"] = i

    def _damage(self, target, amount, bypass_shield=False):
        amount = max(1, int(round(amount)))
        absorbed = 0 if bypass_shield else min(target["shield"], amount)
        target["shield"] -= absorbed
        loss = min(target["hp"], amount - absorbed)
        target["hp"] -= loss
        if target["hp"] == 0:
            target["shield"] = 0
            target["statuses"] = []
            self._write(f"{self._label(target)} 倒下了。")
        return loss, absorbed

    def _advance(self):
        while not self.finished:
            if self._victory():
                return
            if not self.queue:
                self.round += 1
                # A hard cap prevents an endless heal loop.
                if self.round > 60:
                    totals = [sum(u["hp"] / u["max_hp"] for u in self.living(i)) for i in (0, 1)]
                    self.finished = True
                    self.winner = None if abs(totals[0] - totals[1]) < .0001 else (0 if totals[0] > totals[1] else 1)
                    self.active_id = None
                    self._write("已達 60 回合上限，以剩餘生命比例總和判定勝負。")
                    return
                units = [u for u in self.units if u["hp"] > 0]
                self.rng.shuffle(units)
                units.sort(key=lambda u: -self.stat(u, "spd"))
                self.queue = [u["id"] for u in units]
                self._write(f"── 第 {self.round} 回合 ──")
            uid = self.queue.pop(0)
            unit = self.unit(uid)
            if not unit or unit["hp"] <= 0:
                continue
            unit["energy"] = min(MAX_ENERGY, unit["energy"] + 2)
            unit["statuses"] = merge_statuses(unit["statuses"])
            for status in list(unit["statuses"]):
                if status["name"] in ("poison", "burn"):
                    amount = dot_damage(status)
                    loss, _ = self._damage(unit, amount, bypass_shield=True) if amount else (0, 0)
                    self._write(f"{self._label(unit)} 受到{STATUS_NAMES[status['name']]} {loss} 點傷害。")
                elif status["name"] == "regen":
                    unit["hp"] = min(unit["max_hp"], unit["hp"] + int(status["power"]))
                if unit["hp"] <= 0:
                    break
            self._compact()
            if self._victory():
                return
            if unit["hp"] > 0:
                self.active_id = uid
                return

    def targets(self, actor, skill):
        if actor["hp"] <= 0:
            return []
        target = skill["target"]
        if target == "self":
            return [actor["id"]]
        group = self.living(actor["owner"] if target.startswith("ally") else 1 - actor["owner"])
        if target.endswith("front"):
            group = group[:1]
        elif target.endswith("rear"):
            group = group[-1:]
        return [u["id"] for u in group]

    def available(self, actor, skill):
        if actor["pos"] not in skill["positions"]:
            return "站位不符"
        if actor["energy"] < skill["cost"]:
            return "能量不足"
        return ""

    def options(self, owner):
        if self.finished or not self.active or self.active["owner"] != owner:
            return []
        u = self.active
        options = []
        for sid in u["skills"]:
            spec = SKILLS[u["hero"]][sid]
            targets = self.targets(u, spec)
            reason = self.available(u, spec)
            previews = self.attack_previews(u, spec, targets) if not reason and spec["kind"] == "attack" else {}
            options.append(dict(skill=sid, targets=targets, reason=reason, previews=previews))
        return options

    def attack_amount(self, actor, target, spec, variance):
        """One formula for both authoritative previews and actual direct hits."""
        attack = self.stat(actor, "atk")
        defense = 0 if spec["effect"] == "pierce" else self.stat(target, "defense")
        vulnerability = max((s["power"] for s in merge_statuses(target["statuses"])
                             if s["name"] == "vulnerable"), default=0)
        amount = int(round(max(3, (attack * spec["power"] * variance - defense) * (1 + vulnerability))))
        return dict(total=amount, attack=attack, defense=defense, multiplier=spec["power"],
                    variance=variance, vulnerability=vulnerability)

    def attack_previews(self, actor, spec, targets):
        # Reading a preview must never advance combat RNG. A single-target cast
        # uses the first draw for whichever enemy is chosen; an AoE uses one draw
        # per enemy in exactly the same order as act(). Repeated snapshots and
        # reconnects therefore keep the same values until the state changes.
        preview_rng = random.Random()
        preview_rng.setstate(self.rng.getstate())
        first_roll = preview_rng.uniform(.95, 1.05)
        previews = {}
        for index, tid in enumerate(targets):
            roll = preview_rng.uniform(.95, 1.05) if index and spec["target"].endswith("all") else first_roll
            target = self.unit(tid)
            preview = self.attack_amount(actor, target, spec, roll)
            absorbed = min(target["shield"], preview["total"])
            damage = min(target["hp"], preview["total"] - absorbed)
            preview.update(absorbed=absorbed, damage=damage, remaining_hp=target["hp"] - damage)
            previews[tid] = preview
        return previews

    def _status(self, target, name, power, duration, damage=None):
        status = dict(name=name, power=power, turns=duration)
        if damage is not None:
            status["damage"] = damage
        target["statuses"] = merge_statuses([*target["statuses"], status])

    def _move(self, target, delta):
        group = self.living(target["owner"])
        index = group.index(target)
        to = max(0, min(len(group) - 1, index + delta))
        group.insert(to, group.pop(index))
        for pos, u in enumerate(group):
            u["pos"] = pos

    def act(self, owner, skill_id, target_id=None, actor_id=None, revision=None):
        if self.finished:
            raise RuleError("戰鬥已結束")
        actor = self.active
        if actor["owner"] != owner:
            raise RuleError("尚未輪到你的隊伍")
        if actor_id is not None and actor_id != actor["id"]:
            raise RuleError("行動角色不符")
        if revision is not None and revision != self.revision:
            raise RuleError("戰況已更新，請重新選擇行動")
        if not isinstance(skill_id, str):
            raise RuleError("技能格式錯誤")
        basic = skill_id in ("__rest", "__forward", "__back")
        if not basic and skill_id not in actor["skills"]:
            raise RuleError("未裝備此技能")
        spec = None if basic else SKILLS[actor["hero"]][skill_id]
        if spec:
            reason = self.available(actor, spec)
            if reason:
                raise RuleError(reason)
            targets = self.targets(actor, spec)
            if spec["target"].endswith("all"):
                if target_id is not None and target_id not in targets:
                    raise RuleError("無效的全體技能目標")
            elif spec["target"] == "self":
                if target_id is not None and target_id != actor["id"]:
                    raise RuleError("技能只能對自身使用")
                targets = [actor["id"]]
            elif not isinstance(target_id, str) or target_id not in targets:
                raise RuleError("目標不合法或已倒下")
            else:
                targets = [target_id]
        # Validation is complete; mutations start here.
        action = dict(actor=actor["id"], skill=skill_id, name="", impacts=[])
        if basic:
            if skill_id == "__rest":
                actor["energy"] = min(MAX_ENERGY, actor["energy"] + 3)
                action["name"] = "凝神休整"
                self._write(f"{self._label(actor)} 凝神休整，恢復 3 點能量。")
            else:
                self._move(actor, -1 if skill_id == "__forward" else 1)
                actor["shield"] = min(60, actor["shield"] + 8)
                actor["shield_turns"] = max(2, actor["shield_turns"])
                action["name"] = "調整站位"
                self._write(f"{self._label(actor)} 調整站位並獲得 8 點護盾。")
        else:
            actor["energy"] -= spec["cost"]
            action["name"] = spec["name"]
            self._write(f"{self._label(actor)} 使用【{spec['name']}】。")
            for tid in targets:
                target = self.unit(tid)
                impact = dict(target=tid, damage=0, heal=0, shield=0, absorbed=0)
                kind, power = spec["kind"], spec["power"]
                if kind == "attack":
                    hit = self.attack_amount(actor, target, spec, self.rng.uniform(.95, 1.05))
                    loss, absorbed = self._damage(target, hit["total"])
                    impact.update(damage=loss, absorbed=absorbed)
                    self._write(f"{self._label(target)} 受到 {loss} 傷害" + (f"（護盾吸收 {absorbed}）" if absorbed else "") + "。")
                    if spec["effect"] == "lifesteal":
                        actor["hp"] = min(actor["max_hp"], actor["hp"] + loss // 2)
                elif kind in ("heal", "cleanse"):
                    healed = min(target["max_hp"] - target["hp"], int(power))
                    target["hp"] += healed
                    impact["heal"] = healed
                    if kind == "cleanse":
                        target["statuses"] = [s for s in target["statuses"] if s["name"] not in NEGATIVE]
                    self._write(f"{self._label(target)} 恢復 {healed} 生命。")
                elif kind == "shield":
                    target["shield"] = min(60, target["shield"] + int(power))
                    target["shield_turns"] = spec["duration"] + (1 if target is actor else 0)
                    impact["shield"] = int(power)
                elif kind == "energy":
                    target["energy"] = min(MAX_ENERGY, target["energy"] + int(power))
                if target["hp"] > 0:
                    effect = spec["effect"]
                    if effect and effect not in ("pierce", "lifesteal"):
                        effect_power = power if kind in ("buff", "debuff") else .25
                        duration = spec["duration"] + (1 if target is actor else 0)
                        self._status(target, effect, effect_power, duration, damage=spec.get("dot_damage"))
                    if spec["move"]:
                        self._move(target, spec["move"])
                action["impacts"].append(impact)
        # Existing effects tick after this action; newly self-applied effects keep their full duration.
        for status in actor["statuses"]:
            status["turns"] -= 1
        actor["statuses"] = [s for s in actor["statuses"] if s["turns"] > 0]
        if actor["shield_turns"] > 0:
            actor["shield_turns"] -= 1
            if actor["shield_turns"] == 0:
                actor["shield"] = 0
        self.last_action = action
        self.revision += 1
        self._compact()
        self._advance()
        return self.snapshot(owner)

    def forfeit(self, owner, reason="玩家離開"):
        if not self.finished:
            self.finished = True
            self.winner = 1 - owner
            self.active_id = None
            self.revision += 1
            self._write(reason + "，判定棄權。")

    def snapshot(self, owner):
        return copy.deepcopy(dict(units=self.units, round=self.round, queue=self.queue,
                                  active=self.active_id, winner=self.winner, finished=self.finished,
                                  log=self.log, last_action=self.last_action, revision=self.revision,
                                  you=owner, size=self.size, options=self.options(owner)))

    def bot_action(self):
        """A legal tactical AI, shared by practice and timeout testing."""
        actor = self.active
        if not actor or self.finished:
            return
        candidates = []
        for sid in actor["skills"]:
            spec = SKILLS[actor["hero"]][sid]
            if self.available(actor, spec):
                continue
            for tid in self.targets(actor, spec):
                target = self.unit(tid)
                if spec["kind"] in ("heal", "cleanse"):
                    score = min(target["max_hp"] - target["hp"], spec["power"]) * 1.4
                elif spec["kind"] == "attack":
                    damage = max(3, self.stat(actor, "atk") * spec["power"] - self.stat(target, "defense"))
                    score = damage + (20 if target["hp"] <= damage else 0)
                    if spec["target"].endswith("all"):
                        score *= len(self.living(1 - actor["owner"]))
                    if spec["effect"] in ("burn", "poison"):
                        score += 12
                elif spec["kind"] == "shield":
                    score = max(0, spec["power"] - target["shield"]) * .45
                elif spec["kind"] == "energy":
                    score = (MAX_ENERGY - actor["energy"]) * 4
                else:
                    score = 9 if not any(s["name"] == spec["effect"] for s in target["statuses"]) else 0
                candidates.append((score + self.rng.random(), sid, tid))
        if candidates:
            _, sid, tid = max(candidates)
            self.act(actor["owner"], sid, tid)
        else:
            # A displaced ranged hero can always move back.
            self.act(actor["owner"], "__back" if actor["pos"] == 0 else "__rest")
