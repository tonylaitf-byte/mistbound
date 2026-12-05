"""Exercise GUI button callbacks and real network events on an offscreen SDL display."""
import os
os.environ["SDL_VIDEODRIVER"]="dummy"
os.environ["SDL_AUDIODRIVER"]="dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"]="1"
import time
import unittest
from unittest.mock import patch
import pygame
from game.ui import App
from game.network import NetworkClient
from game.engine import Battle
from game.data import default_team


class InterfaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=App(960,600)

    @classmethod
    def tearDownClass(cls):
        cls.app.disconnect();pygame.quit()

    def setUp(self):
        a=self.app;a.disconnect();a.screen="home";a.modal=None
        a.size=3;a.team=default_team();a.slot=0;a.notices=[]
        a.connecting=False;a.ready=False;a.selected_skill=None

    def wait_for(self,predicate,timeout=4):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.app.events()
            if predicate():return
            time.sleep(.01)
        self.fail("UI workflow timed out")

    def click(self,x,y):
        self.app.render()
        for rect,callback in reversed(self.app.buttons):
            if rect.collidepoint(x,y):callback();return
        self.fail(f"No active button at {x},{y}")

    def test_full_practice_select_cast_and_leave_with_mouse_callbacks(self):
        a=self.app
        self.click(250,764)
        self.wait_for(lambda:a.screen=="setup")
        self.click(1080,584)  # remove equipped bash (fourth skill)
        self.assertEqual(len(a.team[0]["skills"]),3)
        self.click(1292,584)  # equip smite
        self.assertIn("smite",a.team[0]["skills"])
        self.click(1210,860)
        self.wait_for(lambda:a.screen=="battle")
        self.wait_for(lambda:bool(a.state["options"]))
        revision=a.state["revision"]
        self.click(420,732)  # ranger's second skill, poison
        self.assertEqual(a.selected_skill,"poison")
        opt=next(o for o in a.state["options"] if o["skill"]==a.selected_skill)
        target=next(u for u in a.state["units"] if u["id"]==opt["targets"][-1])
        self.click(*a.unit_rect(target).center)
        self.wait_for(lambda:a.state["revision"]>revision)
        self.assertTrue(any(s["name"]=="poison" for s in next(u for u in a.state["units"] if u["id"]==target["id"])["statuses"]))
        # This path previously crashed after disconnect cleared self.net.
        self.click(1340,120)
        self.assertEqual(a.modal,"leave")
        self.click(830,515)
        self.wait_for(lambda:a.screen=="home")
        self.assertIsNone(a.net)
        a.render()

    def test_connection_failure_clears_queue_without_crash(self):
        a=self.app;a.net=NetworkClient();a.screen="connecting"
        a.net.events.put(dict(type="CONNECTION_FAILED",message="test offline"))
        a.net.events.put(dict(type="LOBBY",online=0))
        a.events()
        self.assertIsNone(a.net);self.assertEqual(a.screen,"home")
        a.render()

    def test_esc_and_skill_hotkeys(self):
        a=self.app;b=Battle([default_team(),default_team()],seed=5)
        a.state=b.snapshot(b.active["owner"]);a.screen="battle"
        a.key(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_2,mod=0))
        self.assertEqual(a.selected_skill,"poison")
        a.key(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_ESCAPE,mod=0))
        self.assertEqual(a.modal,"leave")
        a.key(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_ESCAPE,mod=0))
        self.assertIsNone(a.modal)

    def test_roster_swapping_preserves_unique_heroes(self):
        a=self.app;a.slot=0;a.choose_hero("priest")
        self.assertEqual([h["hero"] for h in a.team],["priest","ranger","knight"])
        a.swap(1)
        self.assertEqual(a.slot,1)
        self.assertEqual([h["hero"] for h in a.team],["ranger","priest","knight"])

    def test_loadout_limit(self):
        a=self.app;a.toggle_skill("smite")
        self.assertNotIn("smite",a.team[0]["skills"])
        a.toggle_skill("bash");a.toggle_skill("smite")
        self.assertIn("smite",a.team[0]["skills"])
        self.assertEqual(len(a.team[0]["skills"]),4)

    def test_all_pages_and_connect_forms_render(self):
        a=self.app
        for page in ("home","guide","codex"):
            a.screen=page;a.render()
        for mode in ("host","join"):
            a.screen="home";a.open_connect(mode)
            for auth in ("guest","login","register"):
                a.auth=auth;a.render()
        a.modal=None

    def feedback_battle(self):
        a=self.app;b=Battle([default_team(),default_team()],seed=7)
        b.active_id="0:ranger";b.active["energy"]=6
        a.screen="battle";a.size=3
        a.room=dict(room="TEST01",players=["Alpha","Bravo"],you=0,size=3,
                    connected=[True,True],ready=[True,True],turn_remaining=45)
        a.state_received=time.monotonic();a.effect=None
        return a,b

    def test_selected_attack_shows_exact_hp_loss_for_all_legal_targets(self):
        a,b=self.feedback_battle();target=b.unit("1:knight")
        b._status(target,"vulnerable",.25,3);target["shield"]=5
        a.state=b.snapshot(0);a.selected_skill="arrow"
        option=next(o for o in a.state["options"] if o["skill"]=="arrow")
        with patch.object(a,"text",wraps=a.text) as draw:
            a.render()
        labels=[str(call.args[0]) for call in draw.call_args_list]
        for preview in option["previews"].values():
            self.assertIn(f"扣血 {preview['damage']} HP",labels)
            self.assertIn(f"傷害 {preview['total']} · 吸收 {preview['absorbed']}",labels)

    def test_character_status_cards_show_damage_duration_and_vulnerability(self):
        a,b=self.feedback_battle();target=b.unit("1:knight")
        target["statuses"]=[dict(name="poison",power=.25,damage=6,turns=1),
                            dict(name="poison",power=.25,damage=4,turns=3),
                            dict(name="burn",power=.25,damage=9,turns=2),
                            dict(name="vulnerable",power=.25,turns=3)]
        a.state=b.snapshot(0);a.mouse=(-1,-1)
        with patch.object(a,"text",wraps=a.text) as draw:
            a.render()
        labels=[str(call.args[0]) for call in draw.call_args_list]
        self.assertEqual(labels.count("中毒 6 傷害 (3 回合)"),1)
        self.assertIn("燃燒 9 傷害 (2 回合)",labels)
        self.assertIn("易傷 +25% (3 回合)",labels)

    def test_hover_inspector_expands_all_statuses_and_preview_details(self):
        a,b=self.feedback_battle();target=b.unit("1:knight")
        for name in ("poison","burn","vulnerable","attack","defense","weak","haste","slow","regen"):
            b._status(target,name,10 if name=="regen" else .25,3)
        a.state=b.snapshot(0);a.selected_skill="arrow";a.mouse=a.unit_rect(target).center
        with patch.object(a,"text",wraps=a.text) as draw:
            a.render()
        labels=[str(call.args[0]) for call in draw.call_args_list]
        self.assertIn("再生 回復 10 HP (3 回合)",labels)
        self.assertTrue(any(label.startswith("本次扣血") for label in labels))
        self.assertIs(a.hovered_unit,next(u for u in a.state["units"] if u["id"]==target["id"]))

    def test_non_attack_selection_does_not_show_damage_badges(self):
        a,b=self.feedback_battle();a.state=b.snapshot(0);a.selected_skill="wind"
        with patch.object(a,"text",wraps=a.text) as draw:
            a.render()
        self.assertFalse(any(str(call.args[0]).startswith("扣血 ") for call in draw.call_args_list))


if __name__=="__main__":unittest.main()
