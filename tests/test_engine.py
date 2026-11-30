import copy
import unittest
from game.data import HEROES, SKILLS, default_team
from game.engine import Battle, RuleError, validate_team


class RulesTest(unittest.TestCase):
    def battle(self, size=3):
        return Battle([default_team(size), default_team(size)],seed=7)

    def test_sixty_skills(self):
        self.assertEqual(len(HEROES),6)
        self.assertTrue(all(len(h["skills"])==10 for h in HEROES.values()))
        self.assertEqual(sum(len(s) for s in SKILLS.values()),60)

    def test_team_validation(self):
        for team in ([],default_team(2),[default_team()[0]]*3):
            with self.assertRaises(RuleError):validate_team(team,3)
        for skills in ([],["not-a-skill"],["slash"]*2,list(SKILLS["knight"])[:5]):
            team=default_team();team[0]["skills"]=skills
            with self.assertRaises(RuleError):validate_team(team,3)

    def test_team_is_copied(self):
        team=default_team();validated=validate_team(team,3)
        team[0]["skills"].clear()
        self.assertEqual(len(validated[0]["skills"]),4)

    def test_speed_and_initial_energy(self):
        b=self.battle()
        self.assertEqual(b.active["hero"],"ranger")
        self.assertEqual(b.active["energy"],5)
        self.assertEqual(b.round,1)

    def test_invalid_actions_do_not_mutate(self):
        b=self.battle();actor=b.active;owner=actor["owner"]
        actions=[lambda:b.act(1-owner,"arrow","0:knight"),
                 lambda:b.act(owner,"not-equipped","0:knight"),
                 lambda:b.act(owner,"arrow",actor["id"]),
                 lambda:b.act(owner,"arrow","missing"),
                 lambda:b.act(owner,"arrow",actor_id="wrong"),
                 lambda:b.act(owner,"arrow",revision=900),
                 lambda:b.act(owner,[],None)]
        before=b.snapshot(owner)
        for act in actions:
            with self.assertRaises(RuleError):act()
            self.assertEqual(before,b.snapshot(owner))

    def test_insufficient_energy(self):
        b=self.battle();b.active["energy"]=0
        with self.assertRaisesRegex(RuleError,"能量"):b.act(b.active["owner"],"arrow",b.living(1-b.active["owner"])[0]["id"])

    def test_position_restriction(self):
        b=self.battle();b._move(b.active,-1)
        self.assertEqual(b.active["pos"],0)
        with self.assertRaisesRegex(RuleError,"站位"):b.act(b.active["owner"],"arrow",b.living(1-b.active["owner"])[0]["id"])
        self.assertTrue(any(o["reason"]=="站位不符" for o in b.options(b.active["owner"])))

    def test_target_front_and_rear(self):
        b=self.battle();a=b.active
        self.assertEqual(b.targets(a,SKILLS["knight"]["slash"]),[b.living(1-a["owner"])[0]["id"]])
        self.assertEqual(b.targets(a,SKILLS["ranger"]["snipe"]),[b.living(1-a["owner"])[-1]["id"]])

    def test_damage_and_broadcast_snapshot(self):
        b=self.battle();a=b.active;target=b.living(1-a["owner"])[0]
        before=target["hp"]
        b.act(a["owner"],"arrow",target["id"],a["id"],0)
        self.assertLess(target["hp"],before)
        self.assertEqual(b.revision,1)
        a,bstate=b.snapshot(0),b.snapshot(1)
        self.assertEqual(a["units"],bstate["units"])
        a["units"][0]["hp"]=0
        self.assertNotEqual(b.units[0]["hp"],0)

    def test_shield_absorbs(self):
        b=self.battle();target=b.living(1-b.active["owner"])[0]
        target["shield"]=60;target["shield_turns"]=4
        hp=target["hp"];b.act(b.active["owner"],"arrow",target["id"])
        self.assertEqual(target["hp"],hp)
        self.assertLess(target["shield"],60)

    def test_dot_bypasses_shield(self):
        b=self.battle();target=b.unit(b.queue[0]);target["shield"]=40
        b._status(target,"poison",.25,3)
        hp=target["hp"];b.act(b.active["owner"],"__rest")
        self.assertEqual(b.active,target)
        self.assertEqual(target["hp"],hp-8)
        self.assertEqual(target["shield"],40)

    def test_dot_can_kill_before_turn(self):
        b=self.battle();target=b.unit(b.queue[0]);target["hp"]=1
        b._status(target,"burn",.25,3)
        b.act(b.active["owner"],"__rest")
        self.assertEqual(target["hp"],0)
        self.assertNotEqual(b.active_id,target["id"])

    def test_movement_and_compaction(self):
        b=self.battle();team=b.living(0);front=team[0];last=team[-1]
        b._move(last,-1)
        self.assertEqual(last["pos"],1)
        front["hp"]=0;b._compact()
        self.assertEqual([u["pos"] for u in b.living(0)],[0,1])

    def test_rest_and_move_basic_actions(self):
        b=self.battle();actor=b.active;actor["energy"]=0
        b.act(actor["owner"],"__rest")
        self.assertEqual(actor["energy"],3)
        actor=b.active;old=actor["pos"]
        b.act(actor["owner"],"__forward")
        self.assertEqual(actor["pos"],max(0,old-1));self.assertEqual(actor["shield"],8)

    def test_buff_full_duration(self):
        b=self.battle();actor=b.active
        b.act(actor["owner"],"wind",actor["id"])
        self.assertEqual(actor["statuses"][0]["turns"],2)

    def test_heal_and_cleanse(self):
        b=self.battle();actor=b.unit("0:priest");b.active_id=actor["id"];actor["energy"]=6
        target=b.unit("0:knight");target["hp"]=60;b._status(target,"poison",.25,3)
        b.act(0,"cleanse",target["id"])
        self.assertEqual(target["hp"],78);self.assertEqual(target["statuses"],[])

    def test_aoe_hits_all_enemies_only(self):
        b=Battle([default_team(3,["knight","ranger","mage"]),default_team()],seed=4)
        actor=b.unit("0:mage");b.active_id=actor["id"];actor["energy"]=6
        before=[u["hp"] for u in b.living(1)]
        b.act(0,"fireball",b.living(1)[0]["id"])
        self.assertTrue(all(u["hp"]<hp for u,hp in zip(b.living(1),before)))
        self.assertTrue(all(u["hp"]==u["max_hp"] for u in b.living(0)))

    def test_forfeit(self):
        b=self.battle();b.forfeit(0)
        self.assertTrue(b.finished);self.assertEqual(b.winner,1)
        with self.assertRaises(RuleError):b.act(1,"__rest")

    def test_round_cap(self):
        b=self.battle(2)
        for _ in range(260):
            if b.finished:break
            b.act(b.active["owner"],"__rest")
        self.assertTrue(b.finished);self.assertIsNone(b.winner)

    def test_ai_matches_terminate_and_preserve_invariants(self):
        for size in (2,3):
            for seed in range(16):
                roster=list(HEROES)
                import random
                r=random.Random(seed);r.shuffle(roster)
                b=Battle([default_team(size,roster[:size]),default_team(size,roster[-size:])],seed=seed)
                for _ in range(365):
                    if b.finished:break
                    b.bot_action()
                    for u in b.units:
                        self.assertTrue(0<=u["hp"]<=u["max_hp"])
                        self.assertTrue(0<=u["energy"]<=6)
                        self.assertTrue(0<=u["shield"]<=60)
                    for owner in (0,1):
                        self.assertEqual([u["pos"] for u in b.living(owner)],list(range(len(b.living(owner)))))
                self.assertTrue(b.finished)


if __name__=="__main__":unittest.main()
