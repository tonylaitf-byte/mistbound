"""Combat feedback must match the server's damage and status resolution."""
import copy
import unittest

from game.data import SKILLS, default_team
from game.engine import Battle
from game.status import display_statuses, dot_damage, merge_statuses, status_text


class DamagePreviewTest(unittest.TestCase):
    def battle(self, hero="ranger", sid=None, seed=7):
        team=default_team(3,["knight","ranger","mage"])
        if sid:
            next(item for item in team if item["hero"]==hero)["skills"]=[sid]
        b=Battle([team,default_team()],seed=seed)
        b.active_id="0:"+hero
        b.active["energy"]=6
        b.queue=[uid for uid in b.queue if uid!=b.active_id]
        return b

    def option(self,b,sid):
        return next(o for o in b.snapshot(0)["options"] if o["skill"]==sid)

    def assert_impacts_match(self,b,previews):
        for impact in b.last_action["impacts"]:
            expected=previews[impact["target"]]
            self.assertEqual(impact["damage"],expected["damage"])
            self.assertEqual(impact["absorbed"],expected["absorbed"])

    def test_preview_accounts_for_attack_weak_defense_vulnerability_and_shield(self):
        b=self.battle();actor=b.active;target=b.unit("1:knight")
        b._status(actor,"attack",.3,3);b._status(actor,"weak",.2,2)
        b._status(target,"defense",.5,2);b._status(target,"vulnerable",.4,3)
        target["shield"]=6;target["shield_turns"]=3
        previews=self.option(b,"arrow")["previews"];p=previews[target["id"]]
        self.assertAlmostEqual(p["attack"],26*1.3*.8)
        self.assertEqual(p["defense"],9*1.5)
        expected=round(max(3,(26*1.3*.8*1.05*p["variance"]-9*1.5)*1.4))
        self.assertEqual(p["total"],expected)
        self.assertEqual(p["damage"],expected-6)
        b.act(0,"arrow",target["id"])
        self.assert_impacts_match(b,previews)

    def test_single_target_preview_matches_any_selected_enemy(self):
        for seed in range(8):
            for tid in ("1:knight","1:ranger","1:priest"):
                with self.subTest(seed=seed,target=tid):
                    b=self.battle(seed=seed);target=b.unit(tid)
                    b._status(target,"vulnerable",.25,3)
                    previews=self.option(b,"arrow")["previews"]
                    b.act(0,"arrow",tid)
                    self.assert_impacts_match(b,previews)

    def test_area_damage_uses_each_targets_actual_roll_and_modifiers(self):
        b=self.battle("mage");targets=b.living(1)
        b._status(targets[0],"vulnerable",.25,3)
        targets[1]["shield"]=20;targets[1]["shield_turns"]=3
        b._status(targets[2],"defense",.5,2)
        previews=self.option(b,"fireball")["previews"]
        self.assertEqual(len({p["variance"] for p in previews.values()}),3)
        b.act(0,"fireball",targets[-1]["id"])
        self.assertEqual(len(b.last_action["impacts"]),3)
        self.assert_impacts_match(b,previews)

    def test_previews_do_not_advance_rng_or_mutate_battle(self):
        b=self.battle()
        before=copy.deepcopy((b.units,b.queue,b.log,b.round,b.revision))
        rng_state=b.rng.getstate()
        expected=b.snapshot(0)
        for _ in range(12):
            self.assertEqual(b.snapshot(0),expected)
            b.snapshot(1)
        self.assertEqual(b.rng.getstate(),rng_state)
        self.assertEqual((b.units,b.queue,b.log,b.round,b.revision),before)

    def test_preview_recomputes_from_current_statuses(self):
        b=self.battle();target=b.unit("1:knight")
        before=self.option(b,"arrow")["previews"][target["id"]]
        b._status(target,"vulnerable",.5,3)
        after=self.option(b,"arrow")["previews"][target["id"]]
        self.assertEqual(after["variance"],before["variance"])
        self.assertEqual(after["vulnerability"],.5)
        self.assertGreater(after["damage"],before["damage"])

    def test_shields_can_reduce_hp_loss_to_zero(self):
        b=self.battle();target=b.unit("1:knight");target["shield"]=60
        previews=self.option(b,"arrow")["previews"]
        self.assertEqual(previews[target["id"]]["damage"],0)
        b.act(0,"arrow",target["id"])
        self.assert_impacts_match(b,previews)

    def test_low_hp_preview_caps_actual_hp_loss(self):
        b=self.battle();target=b.unit("1:knight");target["hp"]=2
        previews=self.option(b,"arrow")["previews"]
        self.assertEqual(previews[target["id"]]["damage"],2)
        self.assertEqual(previews[target["id"]]["remaining_hp"],0)
        b.act(0,"arrow",target["id"])
        self.assert_impacts_match(b,previews)

    def test_piercing_preview_ignores_defense(self):
        b=self.battle(sid="pierce");target=b.unit("1:knight");target["defense"]=999
        previews=self.option(b,"pierce")["previews"]
        self.assertEqual(previews[target["id"]]["defense"],0)
        self.assertGreater(previews[target["id"]]["damage"],3)
        b.act(0,"pierce",target["id"])
        self.assert_impacts_match(b,previews)

    def test_damage_floor_is_the_same_in_preview_and_resolution(self):
        b=self.battle();target=b.unit("1:knight");target["defense"]=999
        previews=self.option(b,"arrow")["previews"]
        self.assertEqual(previews[target["id"]]["total"],3)
        b.act(0,"arrow",target["id"])
        self.assert_impacts_match(b,previews)

    def test_new_vulnerability_applies_after_the_hit(self):
        b=self.battle("knight","smite");target=b.unit("1:knight")
        previews=self.option(b,"smite")["previews"]
        self.assertEqual(previews[target["id"]]["vulnerability"],0)
        b.act(0,"smite",target["id"])
        self.assert_impacts_match(b,previews)
        self.assertTrue(any(s["name"]=="vulnerable" for s in target["statuses"]))

    def test_unusable_and_non_attack_skills_have_no_damage_preview(self):
        b=self.battle();b.active["energy"]=0
        self.assertEqual(self.option(b,"arrow")["previews"],{})
        b.active["energy"]=6
        self.assertEqual(self.option(b,"wind")["previews"],{})
        b._move(b.active,-1)
        self.assertEqual(self.option(b,"arrow")["previews"],{})
        self.assertEqual(b.options(1),[])

    def test_poison_skill_stores_its_dot_damage(self):
        b=self.battle();target=b.unit("1:knight")
        b.act(0,"poison",target["id"])
        status=next(s for s in target["statuses"] if s["name"]=="poison")
        self.assertEqual(status["damage"],SKILLS["ranger"]["poison"]["dot_damage"])
        self.assertEqual(status_text(status),"中毒 8 傷害 (3 回合)")


class StatusFeedbackTest(unittest.TestCase):
    def test_duplicate_dots_keep_max_damage_and_max_duration_independently(self):
        statuses=[dict(name="poison",power=.25,damage=6,turns=1),
                  dict(name="poison",power=.1,damage=4,turns=3)]
        before=copy.deepcopy(statuses)
        displayed=display_statuses(statuses)
        self.assertEqual(len(displayed),1)
        self.assertEqual(status_text(displayed[0]),"中毒 6 傷害 (3 回合)")
        self.assertEqual(statuses,before)

    def test_reapplication_does_not_weaken_or_shorten_status(self):
        b=Battle([default_team(),default_team()],seed=7);target=b.unit("1:knight")
        b._status(target,"poison",.25,4,damage=6)
        b._status(target,"poison",.1,2,damage=4)
        b._status(target,"poison",.2,5,damage=5)
        self.assertEqual(target["statuses"],[dict(name="poison",power=.25,damage=6,turns=5)])

    def test_duplicate_vulnerability_uses_max_not_multiplication(self):
        b=Battle([default_team(),default_team()],seed=7);target=b.unit("1:knight")
        target["statuses"]=[dict(name="vulnerable",power=.25,turns=3),dict(name="vulnerable",power=.5,turns=1)]
        summary=display_statuses(target["statuses"])
        self.assertEqual(status_text(summary[0]),"易傷 +50% (3 回合)")
        actor=b.unit("0:ranger")
        hit=b.attack_amount(actor,target,SKILLS["ranger"]["arrow"],1.0)
        self.assertEqual(hit["total"],round((26*1.05-9)*1.5))

    def test_only_one_maximum_dot_tick_is_applied(self):
        b=Battle([default_team(),default_team()],seed=7);target=b.unit(b.queue[0])
        target["shield"]=30;target["shield_turns"]=3
        target["statuses"]=[dict(name="poison",power=.25,damage=6,turns=1),dict(name="poison",power=.25,damage=4,turns=3)]
        hp=target["hp"];b.act(b.active["owner"],"__rest")
        self.assertEqual(b.active_id,target["id"])
        self.assertEqual(target["hp"],hp-6)
        self.assertEqual(target["shield"],30)
        self.assertEqual(status_text(target["statuses"][0]),"中毒 6 傷害 (3 回合)")

    def test_poison_and_burn_are_distinct_and_keep_fixed_tick_damage(self):
        b=Battle([default_team(),default_team()],seed=7);target=b.unit(b.queue[0])
        b._status(target,"poison",.25,3,damage=6)
        b._status(target,"burn",.25,2,damage=9)
        b._status(target,"vulnerable",.5,3)
        hp=target["hp"];b.act(b.active["owner"],"__rest")
        self.assertEqual(target["hp"],hp-15)
        self.assertEqual(len(target["statuses"]),3)

    def test_legacy_statuses_use_existing_dot_values(self):
        self.assertEqual(dot_damage(dict(name="poison",power=.25,turns=3)),8)
        self.assertEqual(status_text(dict(name="burn",power=.25,turns=2)),"燃燒 9 傷害 (2 回合)")

    def test_expired_status_does_not_override_live_values(self):
        summary=merge_statuses([dict(name="poison",damage=99,power=1,turns=0),
                                dict(name="poison",damage=4,power=.1,turns=2)])
        self.assertEqual(status_text(summary[0]),"中毒 4 傷害 (2 回合)")

    def test_damage_effects_are_prioritized_in_character_cards(self):
        summary=display_statuses([dict(name=name,power=.25,turns=3)
                                  for name in ("attack","vulnerable","burn","defense","poison")])
        self.assertEqual([s["name"] for s in summary[:3]],["poison","burn","vulnerable"])


if __name__=="__main__":unittest.main()
