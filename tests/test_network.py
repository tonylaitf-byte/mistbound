import json
import socket
import time
import unittest
from game.data import default_team
from game.protocol import JsonLines, ProtocolError, encode, MAX_MESSAGE
from game.server import GameServer


class ProtocolTest(unittest.TestCase):
    def test_fragmented_unicode_and_coalesced_messages(self):
        values=[dict(type="LOGIN",username="測試旅者"),dict(type="PING",stamp=1)]
        wire=b"".join(encode(v) for v in values)
        for stride in (1,2,7,512):
            p=JsonLines();out=[]
            for i in range(0,len(wire),stride):out+=p.feed(wire[i:i+stride])
            self.assertEqual(out,values)

    def test_malformed_and_oversized(self):
        for wire in (b"[]\n",b'{"foo":1}\n',b"\xff\n",b"not json\n",b"x"*(MAX_MESSAGE+1)):
            with self.assertRaises(ProtocolError):JsonLines().feed(wire)


class Peer:
    def __init__(self,port):
        self.sock=socket.create_connection(("127.0.0.1",port),timeout=2)
        self.sock.settimeout(.1);self.parser=JsonLines();self.messages=[]

    def send(self,kind,**data):self.sock.sendall(encode(dict(type=kind,**data)))

    def receive(self,kind,timeout=3):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            for i,msg in enumerate(self.messages):
                if msg["type"]==kind:return self.messages.pop(i)
            try:data=self.sock.recv(8192)
            except socket.timeout:continue
            if not data:raise AssertionError("Unexpected EOF waiting for "+kind)
            self.messages.extend(self.parser.feed(data))
        raise AssertionError("Timed out waiting for "+kind+"; queued: "+str([m['type'] for m in self.messages]))

    def close(self):
        try:self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        self.sock.close()


class NetworkTest(unittest.TestCase):
    def setUp(self):
        self.server=GameServer("127.0.0.1",0,reconnect_seconds=1.1,turn_seconds=2,bot_delay=.15).start()
        self.peers=[]

    def tearDown(self):
        for p in self.peers:p.close()
        self.server.stop()

    def peer(self,name=None):
        p=Peer(self.server.port);self.peers.append(p);p.receive("WELCOME")
        if name:
            p.send("LOGIN",username=name,guest=True)
            p.login=p.receive("LOGIN_OK")
        return p

    def battle(self,size=3):
        a,b=self.peer("Alpha"),self.peer("Bravo")
        a.send("MATCH",size=size);a.receive("MATCH_WAIT")
        b.send("MATCH",size=size)
        a.receive("MATCH_FOUND");b.receive("MATCH_FOUND")
        a.send("TEAM_SELECT",team=default_team(size));b.send("TEAM_SELECT",team=default_team(size))
        sa=a.receive("BATTLE_START");sb=b.receive("BATTLE_START")
        return a,b,sa,sb

    def test_full_match_and_authoritative_sync(self):
        a,b,sa,sb=self.battle()
        self.assertEqual(sa["state"]["units"],sb["state"]["units"])
        state=sa["state"]
        owner=int(state["active"][0]);actor=(a,b)[owner]
        opt=(sa,sb)[owner]["state"]["options"][0]
        preview=opt["previews"][opt["targets"][0]]
        actor.send("USE_SKILL",actor=state["active"],skill=opt["skill"],target=opt["targets"][0],revision=0)
        ua=a.receive("TURN_RESULT");ub=b.receive("TURN_RESULT")
        self.assertEqual(ua["state"]["units"],ub["state"]["units"])
        self.assertEqual(ua["state"]["revision"],1)
        impact=ua["state"]["last_action"]["impacts"][0]
        self.assertEqual(impact["damage"],preview["damage"])
        self.assertEqual(impact["absorbed"],preview["absorbed"])

    def test_modified_damage_preview_survives_tcp_round_trip(self):
        a,b,sa,sb=self.battle();room=self.server.rooms[0]
        owner=int(sa["state"]["active"][0]);actor=(a,b)[owner]
        with self.server.lock:
            combat=room.battle;target=combat.living(1-owner)[0]
            combat._status(combat.active,"attack",.3,3)
            combat._status(combat.active,"weak",.2,2)
            combat._status(target,"vulnerable",.5,3)
            target["shield"]=7;target["shield_turns"]=3
            self.server._broadcast_room(room,"TURN_RESULT")
        updates=[a.receive("TURN_RESULT"),b.receive("TURN_RESULT")]
        option=next(o for o in updates[owner]["state"]["options"] if o["skill"]=="arrow")
        preview=option["previews"][target["id"]]
        self.assertEqual(preview["vulnerability"],.5)
        actor.send("USE_SKILL",actor=combat.active_id,skill="arrow",target=target["id"],revision=0)
        result=a.receive("TURN_RESULT");peer=b.receive("TURN_RESULT")
        impact=result["state"]["last_action"]["impacts"][0]
        self.assertEqual((impact["damage"],impact["absorbed"]),(preview["damage"],preview["absorbed"]))
        self.assertEqual(result["state"]["units"],peer["state"]["units"])

    def test_illegal_turn_is_rejected(self):
        a,b,sa,sb=self.battle(2);owner=int(sa["state"]["active"][0])
        wrong=(a,b)[1-owner]
        wrong.send("USE_SKILL",skill="__rest")
        self.assertIn("輪到",wrong.receive("ERROR")["message"])
        self.assertEqual(self.server.rooms[0].battle.revision,0)

    def test_reconnect_restores_same_room(self):
        a,b,sa,sb=self.battle();token=a.login["token"]
        a.close();b.receive("PEER_STATUS")
        resumed=self.peer();resumed.send("RESUME",token=token)
        self.assertTrue(resumed.receive("LOGIN_OK")["resumed"])
        restored=resumed.receive("RESUMED")
        self.assertEqual(restored["room"],sa["room"])
        self.assertEqual(restored["state"]["units"],sa["state"]["units"])
        self.assertTrue(all(b.receive("RESUMED")["connected"]))

    def test_reconnect_expiry_forfeits(self):
        a,b,sa,sb=self.battle();a.close()
        result=b.receive("GAME_OVER",timeout=3)
        self.assertEqual(result["state"]["winner"],1)
        self.assertTrue(result["state"]["finished"])

    def test_registration_and_password_login(self):
        p=self.peer();p.send("REGISTER",username="Account1",password="course-test-only")
        p.receive("LOGIN_OK");p.close()
        q=self.peer();q.send("LOGIN",username="Account1",password="wrong-password")
        self.assertIn("密碼",q.receive("ERROR")["message"])
        q.send("LOGIN",username="Account1",password="course-test-only")
        self.assertEqual(q.receive("LOGIN_OK")["username"],"Account1")

    def test_practice_uses_real_tcp_and_bot(self):
        p=self.peer("Practice");p.send("MATCH",size=2,practice=True);p.receive("MATCH_FOUND")
        p.send("TEAM_SELECT",team=default_team(2));start=p.receive("BATTLE_START")
        self.assertEqual(start["you"],0)
        state=start["state"]
        if state["active"].startswith("0:"):
            p.send("USE_SKILL",skill="__rest",revision=0);p.receive("TURN_RESULT")
        update=p.receive("TURN_RESULT",timeout=3)
        self.assertGreater(update["state"]["revision"],0)

    def test_turn_timeout_rests(self):
        a,b,_,_=self.battle(2)
        update=a.receive("TURN_RESULT",timeout=3)
        self.assertEqual(update["state"]["last_action"]["skill"],"__rest")

    def test_modes_do_not_cross_match(self):
        a=self.peer("Alpha");b=self.peer("Bravo")
        a.send("MATCH",size=2);b.send("MATCH",size=3)
        a.receive("MATCH_WAIT");b.receive("MATCH_WAIT")
        self.assertEqual(len(self.server.rooms),0)
        a.send("CANCEL_MATCH");a.receive("MATCH_CANCELLED")
        self.assertEqual(self.server.sessions[a.login["token"]].queued_size,0)

    def test_unknown_and_bad_team_commands_are_rejected(self):
        p=self.peer("Alpha");p.send("HACK_DAMAGE",hp=0);p.receive("ERROR")
        p.send("MATCH",size=6);p.receive("ERROR")
        p.send("MATCH",size=3,practice=True);p.receive("MATCH_FOUND")
        p.send("TEAM_SELECT",team=[]);p.receive("ERROR")
        self.assertIsNone(self.server.rooms[0].battle)


if __name__=="__main__":unittest.main()
