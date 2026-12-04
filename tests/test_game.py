"""Gölet Yarışı testleri:  python3 -m unittest discover -s tests -v"""

import json
import os
import random
import sys
import threading
import unittest
import urllib.request
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import game  # noqa: E402
from board import BOARD, START, FINISH, validate_board  # noqa: E402
from game import Room, GameError, split_sizes  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1_000_000

    def __call__(self):
        return self.t

    def advance(self, ms):
        self.t += ms


class FakeRng(random.Random):
    """Zar değerleri ve yazı-tura sırayla verilebilen rastgele üretici."""

    def __init__(self, seed=1):
        super().__init__(seed)
        self.dice = []
        self.coins = []
        self.cards = []

    def randint(self, a, b):
        if self.dice and (a, b) == (1, 6):
            return self.dice.pop(0)
        return super().randint(a, b)

    def random(self):
        if self.coins:
            return self.coins.pop(0)
        return super().random()

    def choice(self, seq):
        if self.cards and set(seq) == set(game.CARDS):
            return self.cards.pop(0)
        return super().choice(seq)


def make_room(n_players=4, seed=1):
    clock = Clock()
    rng = FakeRng(seed)
    room = Room("TEST1", rng=rng, clock=clock)
    players = [room.add_player(f"Öğrenci{i}") for i in range(n_players)]
    return room, clock, rng, players


def begin(room, clock, host_pid, k=None):
    """Oyunu başlat, kurayı ve kaptan oylamasını (süre dolarak) geç."""
    room.start(host_pid, k)
    run_until(room, clock, {"roll"}, limit=2000)


def run_until(room, clock, phases, limit=200):
    """Süreleri ilerleterek istenen aşamaya kadar oyunu yürüt."""
    for _ in range(limit):
        if room.phase in phases:
            return
        clock.advance(100)
        room.tick()
    raise AssertionError(f"{phases} aşamasına ulaşılamadı, şu an {room.phase}")


def settle(room, clock):
    """Hareket/göster aşamalarını bitirip bir sonraki karar aşamasına git."""
    run_until(room, clock, {"roll", "choice", "question", "finished"})


def place(room, team, history):
    team.history = list(history)
    team.pos = history[-1]


def give_turn(room, team):
    room.turn_ptr = room.turn_order.index(team.id)
    room._begin_turn()


class BoardTests(unittest.TestCase):
    def test_board_valid(self):
        self.assertEqual(validate_board(BOARD), [])
        self.assertGreaterEqual(len(BOARD), 48)

    def test_two_real_branches_rejoin(self):
        branches = [n for n in BOARD.values() if len(n["next"]) == 2]
        self.assertEqual(len(branches), 2)
        for b in branches:
            br = b["branch"]
            self.assertIn(br["merge"], BOARD)
            self.assertNotEqual(br["left_len"], br["right_len"])

    def test_branch1_left_long_safe_with_question(self):
        br = BOARD[5]["branch"]
        self.assertGreater(br["left_len"], br["right_len"])
        left = [n for n in BOARD.values() if n.get("arm_of") == 5 and n["arm"] == "left"]
        right = [n for n in BOARD.values() if n.get("arm_of") == 5 and n["arm"] == "right"]
        self.assertTrue(any(n["type"] == "question" for n in left))
        self.assertTrue(any(n["type"] in ("ice", "whirlpool") for n in right))
        bad = {"mud", "current", "whirlpool", "broken_bridge", "ice", "pit"}
        self.assertFalse(any(n["type"] in bad for n in left))

    def test_branch2_options(self):
        left = [n["type"] for n in BOARD.values() if n.get("arm_of") == 32 and n["arm"] == "left"]
        right = [n["type"] for n in BOARD.values() if n.get("arm_of") == 32 and n["arm"] == "right"]
        self.assertIn("treasure", left)
        self.assertIn("broken_bridge", right)
        self.assertGreater(BOARD[32]["branch"]["left_len"], BOARD[32]["branch"]["right_len"])

    def test_tiles_do_not_overlap(self):
        nodes = list(BOARD.values())
        for i, a in enumerate(nodes):
            for b in nodes[i + 1:]:
                d = ((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5
                self.assertGreater(d, 80, f"{a['id']} ve {b['id']} çok yakın")


class TeamTests(unittest.TestCase):
    def test_split_sizes(self):
        self.assertEqual(split_sizes(16), [4, 4, 4, 4])
        self.assertEqual(sorted(split_sizes(17), reverse=True), [4, 4, 3, 3, 3])
        for n in range(1, 61):
            s = split_sizes(n)
            self.assertEqual(sum(s), n)
            self.assertLessEqual(max(s) - min(s), 1)
            self.assertLessEqual(max(s), 4)

    def test_16_players(self):
        room, clock, rng, players = make_room(16)
        begin(room, clock, players[0].pid)
        self.assertEqual([len(t.members) for t in room.teams], [4, 4, 4, 4])
        all_members = [m for t in room.teams for m in t.members]
        self.assertEqual(sorted(all_members), sorted(p.pid for p in players))
        for t in room.teams:
            self.assertIn(t.captain, t.members)
        self.assertEqual(sorted(room.turn_order), [0, 1, 2, 3])

    def test_17_players_balanced_host_included(self):
        room, clock, rng, players = make_room(17)
        begin(room, clock, players[0].pid)
        self.assertEqual(sorted((len(t.members) for t in room.teams), reverse=True), [4, 4, 3, 3, 3])
        self.assertIsNotNone(room.team_of(players[0].pid))  # oda sahibi de takımda

    def test_only_host_starts(self):
        room, clock, rng, players = make_room(3)
        with self.assertRaises(GameError) as cm:
            room.start(players[1].pid)
        self.assertEqual(cm.exception.status, 403)

    def test_no_join_after_start(self):
        room, clock, rng, players = make_room(3)
        room.start(players[0].pid)
        with self.assertRaises(GameError):
            room.add_player("Geç kalan")


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.room, self.clock, self.rng, self.players = make_room(8)
        begin(self.room, self.clock, self.players[0].pid)
        self.team = self.room.current_team()
        self.other = [t for t in self.room.teams if t is not self.team][0]

    def test_unauthorized_roll_rejected(self):
        not_captain = [m for m in self.team.members if m != self.team.captain][0]
        with self.assertRaises(GameError) as cm:
            self.room.roll(not_captain)
        self.assertEqual(cm.exception.status, 403)
        with self.assertRaises(GameError):
            self.room.roll(self.other.captain)
        self.assertEqual(self.room.dice["seq"], 0)

    def test_double_roll_rejected(self):
        self.rng.dice = [1]
        self.room.roll(self.team.captain)
        with self.assertRaises(GameError):
            self.room.roll(self.team.captain)
        self.assertEqual(self.room.dice["seq"], 1)

    def test_step_by_step_animation(self):
        self.rng.dice = [3]
        self.room.roll(self.team.captain)
        a = self.room.anim
        self.assertEqual(a["from"], 0)
        self.assertEqual(a["path"], [1, 2, 3])   # her kare ayrı adım
        self.assertEqual(self.room.phase, "moving")

    def test_dice5_two_steps_then_branch_three_left_right(self):
        place(self.room, self.team, [0, 1, 2, 3])
        self.rng.dice = [5]
        self.room.roll(self.team.captain)
        self.assertEqual(self.room.anim["path"], [4, 5])
        settle(self.room, self.clock)
        self.assertEqual(self.room.phase, "choice")
        self.assertEqual(self.room.choice["remaining"], 3)
        self.assertEqual(self.room.choice["node"], 5)
        with self.assertRaises(GameError):       # başka biri seçemez
            self.room.choose(self.other.captain, "right")
        self.room.choose(self.team.captain, "right")
        self.assertEqual(self.room.anim["path"], [15, 16, 17])
        self.assertEqual(self.team.pos, 17)
        self.assertEqual(self.room.dice["seq"], 1)    # tekrar zar atılmadı

    def test_dice_ends_on_branch_choice_next_move(self):
        place(self.room, self.team, [0, 1, 2, 3])
        self.rng.dice = [2]
        self.room.roll(self.team.captain)
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 5)
        self.assertEqual(self.room.phase, "roll")     # seçim şimdi değil
        give_turn(self.room, self.team)
        self.rng.dice = [4]
        self.room.roll(self.team.captain)
        self.assertEqual(self.room.phase, "choice")
        self.assertEqual(self.room.choice["remaining"], 4)
        self.room.choose(self.team.captain, "left")
        self.assertEqual(self.room.anim["path"], [6, 7, 8, 9])

    def test_choice_timeout_takes_safe_side(self):
        place(self.room, self.team, [0, 1, 2, 3, 4])
        self.rng.dice = [3]
        self.room.roll(self.team.captain)
        settle(self.room, self.clock)
        self.assertEqual(self.room.phase, "choice")
        self.clock.advance(game.CHOICE_TIMEOUT_MS + game.DICE_SPIN_MS)
        self.room.tick()
        self.assertEqual(self.room.anim["path"], [6, 7])
        self.assertEqual(self.room.last_route["auto"], True)

    def test_multiple_branches_in_one_move(self):
        # 2. ayrımdan önce, sağ koldan bitişe yakın: tek zarda yalnızca bir ayrım var;
        # bu yüzden etkiyle çift ayrımı test etmek yerine ayrıma tam varıp devam ediyoruz.
        place(self.room, self.team, [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
                                     25, 26, 27, 28, 29, 30, 31])
        self.rng.dice = [4]
        self.room.roll(self.team.captain)
        settle(self.room, self.clock)
        self.assertEqual(self.room.phase, "choice")
        self.assertEqual(self.room.choice["remaining"], 3)
        self.room.choose(self.team.captain, "right")
        self.assertEqual(self.team.pos, 41)

    def test_roll_timeout_passes_turn(self):
        first = self.room.current_team()
        self.clock.advance(game.ROLL_TIMEOUT_MS + 10)
        self.room.tick()
        self.assertEqual(self.room.phase, "reveal")
        settle(self.room, self.clock)
        self.assertIsNot(self.room.current_team(), first)


class BackwardTests(unittest.TestCase):
    def setUp(self):
        self.room, self.clock, self.rng, self.players = make_room(4)
        begin(self.room, self.clock, self.players[0].pid)
        self.team = self.room.teams[0]

    def back(self, n):
        self.room._start_move(self.team, n, "back", "effect", lambda t: None)

    def test_back_on_right_arm(self):
        place(self.room, self.team, [0, 1, 2, 3, 4, 5, 15, 16, 17, 18])
        self.back(2)
        self.assertEqual(self.room.anim["path"], [17, 16])
        self.assertEqual(self.team.pos, 16)

    def test_back_from_right_arm_through_branch(self):
        place(self.room, self.team, [0, 1, 2, 3, 4, 5, 15])
        self.back(2)
        self.assertEqual(self.team.pos, 4)     # sol kola ışınlanmaz

    def test_back_on_left_arm(self):
        place(self.room, self.team, [0, 1, 2, 3, 4, 5, 6, 7, 8])
        self.back(3)
        self.assertEqual(self.room.anim["path"], [7, 6, 5])

    def test_back_after_merge_follows_taken_arm(self):
        place(self.room, self.team, [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21])
        self.back(2)
        self.assertEqual(self.team.pos, 19)    # sağ koldan gelmişti
        place(self.room, self.team, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 20, 21])
        self.back(2)
        self.assertEqual(self.team.pos, 13)    # sol koldan gelmişti

    def test_not_behind_start(self):
        place(self.room, self.team, [0, 1])
        self.back(3)
        self.assertEqual(self.team.pos, START)
        self.assertEqual(self.team.history, [START])


class EffectTests(unittest.TestCase):
    def setUp(self):
        self.room, self.clock, self.rng, self.players = make_room(4)
        begin(self.room, self.clock, self.players[0].pid)
        self.team = self.room.teams[0]
        give_turn(self.room, self.team)

    def land(self, history_before, dice):
        place(self.room, self.team, history_before)
        give_turn(self.room, self.team)
        self.rng.dice = [dice]
        self.room.roll(self.team.captain)
        run_until(self.room, self.clock, {"reveal", "question", "choice", "roll", "finished"})

    def test_passing_over_does_not_trigger(self):
        # 21'den 2 atınca çamur (22) üzerinden geçip 23'te durur
        self.land([0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21], 2)
        self.assertEqual(self.team.pos, 23)
        self.assertEqual(self.room.phase, "roll")

    def test_mud_back3_and_shield_once(self):
        h = [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21]
        self.team.shield = True
        self.land(h, 1)                       # 22 çamur
        self.assertEqual(self.room.reveal["kind"], "shielded")
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 22)
        self.assertFalse(self.team.shield)
        self.land(h, 1)                       # kalkan bitti, şimdi geri gider
        self.assertEqual(self.room.reveal["kind"], "mud")
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 19)

    def test_effect_destination_does_not_trigger(self):
        # 27 ters akıntı -> 2 geri -> 25 (normal) ; 26 soru üzerinden geri geçer
        h = [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26]
        self.land(h, 1)
        self.assertEqual(self.room.reveal["kind"], "current")
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 25)
        self.assertEqual(self.room.phase, "roll")

    def test_whirlpool_returns_to_last_question(self):
        h = [0, 1, 2, 3, 4, 5, 15, 16, 17]
        self.land(h, 1)                       # 18 girdap
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 2)    # en yakın geçilen soru karesi
        self.assertEqual(self.room.phase, "roll")   # soru tekrar tetiklenmez

    def test_whirlpool_without_question_goes_back2(self):
        h = [0, 1, 3, 4, 5, 15, 16, 17]       # yapay güzergâh: soru karesi yok
        self.land(h, 1)
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 16)

    def test_broken_bridge_skips_turn(self):
        self.room, self.clock, self.rng, self.players = make_room(12)
        begin(self.room, self.clock, self.players[0].pid)
        self.team = self.room.teams[0]
        room = self.room
        h = [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
             29, 30, 31, 32, 39]
        self.land(h, 1)                       # 40 kırık köprü
        self.assertEqual(room.reveal["kind"], "broken_bridge")
        settle(room, self.clock)
        self.assertTrue(self.team.skip_next)
        # bütün diğer takımların sırasını tükettikten sonra bu takım atlanmalı
        seen = []
        for _ in range(len(room.teams)):
            t = room.current_team()
            seen.append(t.id)
            if t is self.team:
                break
            self.rng.dice = [1]
            place(room, t, [0])
            room.roll(t.captain)
            settle(room, self.clock)
        self.assertNotEqual(room.current_team(), self.team)
        self.assertFalse(self.team.skip_next)

    def test_broken_bridge_skip_visible_and_single_team(self):
        # tek takımlı oyunda da kilitlenmeden atlanır
        room, clock, rng, players = make_room(2)
        begin(room, clock, players[0].pid)
        t = room.teams[0]
        place(room, t, [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
                        29, 30, 31, 32, 39])
        rng.dice = [1]
        room.roll(t.captain)
        run_until(room, clock, {"reveal"})
        run_until(room, clock, {"roll"})
        self.assertEqual(room.reveal["kind"] if room.reveal else None, None)
        self.assertFalse(t.skip_next)

    def test_ice_coin(self):
        h = [0, 1, 2, 3, 4, 5, 15]
        self.rng.coins = [0.1]                # yazı: 2 ileri
        self.land(h, 1)
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 18)   # varış karesi (girdap) tetiklenmez
        self.assertEqual(self.room.phase, "roll")
        self.rng.coins = [0.9]                # tura: 2 geri
        self.land(h, 1)
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 5)

    def test_treasure_max_one_shield(self):
        h = [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
             29, 30, 31, 32, 33, 34]
        self.land(h, 1)
        self.assertTrue(self.team.shield)
        settle(self.room, self.clock)
        self.land(h, 1)
        self.assertTrue(self.team.shield)
        self.assertIn("zaten", self.room.reveal["text"])

    def test_shortcut_and_back_through_bridge(self):
        h = [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
             29, 30, 31, 32, 39, 40, 41, 42, 43]
        self.land(h, 1)                       # 44 kestirme köprü
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 48)
        self.assertEqual(self.team.history[-2:], [44, 48])
        self.room._start_move(self.team, 2, "back", "effect", lambda t: None)
        self.assertEqual(self.room.anim["path"], [44, 43])

    def test_surprise_cards(self):
        h = [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23]
        self.rng.cards = ["back2"]
        self.land(h, 1)                       # 24 sürpriz
        self.assertEqual(self.room.last_card["key"], "back2")
        self.assertEqual(self.room.last_card["team"], self.team.id)
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 22)
        self.rng.cards = ["shield"]
        self.land(h, 1)
        settle(self.room, self.clock)
        self.assertTrue(self.team.shield)
        self.rng.cards = ["fwd2"]
        self.land(h, 1)
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 26)
        self.assertEqual(self.room.phase, "roll")   # varılan soru karesi tetiklenmez

    def test_finish(self):
        h = [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
             29, 30, 31, 32, 39, 40, 41, 42, 43, 44, 48, 49, 50, 51]
        self.land(h, 6)                       # fazla zar bitişte durur
        self.assertEqual(self.room.phase, "finished")
        self.assertEqual(self.room.winner, self.team.id)
        self.assertEqual(self.team.pos, FINISH)
        self.assertEqual(self.room.ranking()[0], self.team)
        with self.assertRaises(GameError):
            self.room.roll(self.team.captain)


class QuestionTests(unittest.TestCase):
    def setUp(self):
        self.room, self.clock, self.rng, self.players = make_room(4)   # tek 4 kişilik takım
        begin(self.room, self.clock, self.players[0].pid)
        self.team = self.room.teams[0]

    def to_question(self, pit=False):
        if pit:
            place(self.room, self.team, [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
                                         25, 26, 27, 28, 29])
        else:
            place(self.room, self.team, [0, 1])
        give_turn(self.room, self.team)
        self.rng.dice = [1]
        self.room.roll(self.team.captain)
        run_until(self.room, self.clock, {"question"})
        return self.room.questions[self.room.question["qid"]]

    def others(self):
        return [m for m in self.team.members if m != self.team.captain]

    def test_correct_answer_hidden_until_vote_ends(self):
        q = self.to_question()
        v = self.room.view(self.team.captain)
        self.assertNotIn("result", v["question"])
        self.assertNotIn(str(q["correct"]), json.dumps({"x": v["question"].get("result")}))
        self.assertNotIn("correct", json.dumps(v["question"]))

    def test_all_vote_correct_moves_forward2(self):
        q = self.to_question()
        for m in self.team.members:
            self.room.vote(m, q["correct"])
        self.assertEqual(self.room.phase, "reveal")
        self.assertTrue(self.room.question["result"]["correct"])
        self.assertIn("result", self.room.view(self.team.captain)["question"])
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 4)

    def test_single_vote_and_member_only(self):
        q = self.to_question()
        m = self.others()[0]
        self.room.vote(m, 0)
        with self.assertRaises(GameError):
            self.room.vote(m, 1)               # ikinci oy yok
        with self.assertRaises(GameError):
            self.room.vote("p-yabanci", 0)

    def test_tie_uses_captain_vote(self):
        q = self.to_question()
        wrong = (q["correct"] + 1) % 4
        o = self.others()
        self.room.vote(self.team.captain, q["correct"])
        self.room.vote(o[0], q["correct"])
        self.room.vote(o[1], wrong)
        self.room.vote(o[2], wrong)
        self.assertEqual(self.room.question["result"]["answer"], q["correct"])

    def test_tie_without_captain_no_answer(self):
        self.assertEqual(Room.tally({"a": 0, "b": 1, "c": 2}, "c", 4)[0], 2)
        self.assertIsNone(Room.tally({"a": 0, "b": 1, "c": 2, "d": 3}, "x", 4)[0])
        self.assertIsNone(Room.tally({"a": 0, "b": 1, "cap": 2, "d": 2, "e": 0, "f": 1}, "zz", 4)[0])
        self.assertIsNone(Room.tally({}, "cap", 4)[0])

    def test_timeout_ends_vote_wrong_stays(self):
        q = self.to_question()
        self.room.vote(self.others()[0], (q["correct"] + 1) % 4)
        self.clock.advance(game.QUESTION_TIMEOUT_MS + 1)
        self.room.tick()
        self.assertFalse(self.room.question["result"]["correct"])
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 2)

    def test_pit_wrong_back3_shield_consumed_only_on_penalty(self):
        q = self.to_question(pit=True)
        self.team.shield = True
        for m in self.team.members:
            self.room.vote(m, q["correct"])
        settle(self.room, self.clock)
        self.assertTrue(self.team.shield)          # doğruda kalkan harcanmaz
        self.assertEqual(self.team.pos, 30)
        q = self.to_question(pit=True)
        for m in self.team.members:
            self.room.vote(m, (q["correct"] + 1) % 4)
        settle(self.room, self.clock)
        self.assertFalse(self.team.shield)         # cezada harcandı
        self.assertEqual(self.team.pos, 30)
        q = self.to_question(pit=True)
        for m in self.team.members:
            self.room.vote(m, (q["correct"] + 1) % 4)
        settle(self.room, self.clock)
        self.assertEqual(self.team.pos, 27)

    def test_no_repeat_until_pool_exhausted(self):
        n = len(self.room.questions)
        seen = [self.room._pick_question(self.team) for _ in range(n)]
        self.assertEqual(len(set(seen)), n)
        self.room._pick_question(self.team)        # havuz bitince yeniden başlar
        self.assertEqual(len(self.team.seen_questions), 1)

    def test_question_bank(self):
        from questions import QUESTIONS, EPA_DO
        self.assertGreaterEqual(len(QUESTIONS), 14)
        topics = " ".join(q["topic"] for q in QUESTIONS).lower()
        for word in ("yüzey", "kohezyon", "bitki", "buz", "çözücü", "kapasite", "kuraklık", "yağış"):
            self.assertIn(word, topics)
        self.assertTrue(any(q.get("source") == EPA_DO for q in QUESTIONS))


class HttpTests(unittest.TestCase):
    """Gerçek HTTP sunucusu üzerinden: oda kodu, oturum, yenileme, yetki."""

    @classmethod
    def setUpClass(cls):
        import server
        cls.server_mod = server
        cls.saved = {k: getattr(game, k) for k in ("DRAW_DELAY_MS", "DRAW_INTRO_MS", "DRAW_OUTRO_MS",
                                                   "DRAW_STEP_MIN", "DRAW_STEP_MAX", "CAPTAIN_REVEAL_MS")}
        game.DRAW_DELAY_MS = game.DRAW_INTRO_MS = game.DRAW_OUTRO_MS = 20
        game.DRAW_STEP_MIN = game.DRAW_STEP_MAX = 5
        game.CAPTAIN_REVEAL_MS = 100
        cls.srv = server.make_server("127.0.0.1", 0)
        cls.port = cls.srv.server_address[1]
        cls.stop = threading.Event()
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        threading.Thread(target=server.HUB.ticker, args=(cls.stop,), daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.stop.set()
        cls.srv.shutdown()
        for k, v in cls.saved.items():
            setattr(game, k, v)

    def post(self, path, data):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                     data=json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=25) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def state(self, code, tok, v=-1):
        st, raw = self.get(f"/api/state?code={code}&token={tok}&v={v}")
        return json.loads(raw)

    def wait_phase(self, code, tok, phases, timeout=10):
        import time
        end = time.time() + timeout
        while time.time() < end:
            s = self.state(code, tok)
            if s["phase"] in phases:
                return s
            time.sleep(0.05)
        raise AssertionError(f"{phases} beklenirken zaman aşımı")

    def test_full_flow(self):
        st, host = self.post("/api/create", {"name": "Öğretmen"})
        self.assertEqual(st, 200)
        code = host["code"]
        self.assertEqual(len(code), 5)
        tokens = [host["token"]]
        for i in range(15):
            st, j = self.post("/api/join", {"code": code.lower(), "name": f"Öğr{i}"})
            self.assertEqual(st, 200)
            tokens.append(j["token"])
        # takım sayısını yalnızca oda sahibi seçer
        st, _ = self.post("/api/teams", {"code": code, "token": tokens[1], "team_count": 3})
        self.assertEqual(st, 403)
        st, s = self.post("/api/teams", {"code": code, "token": tokens[0], "team_count": 4})
        self.assertEqual(st, 200)
        self.assertEqual(s["state"]["team_count"], 4)
        st, s = self.post("/api/start", {"code": code, "token": tokens[1]})
        self.assertEqual(st, 403)                    # oda sahibi değil
        st, s = self.post("/api/start", {"code": code, "token": tokens[0]})
        self.assertEqual(st, 200)
        state = s["state"]
        self.assertEqual(state["phase"], "draw")
        self.assertEqual(sorted(t["size"] for t in state["teams"]), [4, 4, 4, 4])
        self.assertEqual(len(state["draw"]["order"]), 16)
        # kura bitince kaptan oylaması
        self.wait_phase(code, tokens[0], {"captain_vote"})
        for tok in tokens:
            s = self.state(code, tok)
            mine = s["captain_vote"]["mine"]
            me = [c for c in mine["candidates"] if c["me"]][0]
            st, err = self.post("/api/captain", {"code": code, "token": tok, "index": me["index"]})
            self.assertEqual(st, 400)                # kendine oy yok
            target = [c for c in mine["candidates"] if not c["me"]][0]
            st, r = self.post("/api/captain", {"code": code, "token": tok, "index": target["index"]})
            self.assertEqual(st, 200, r)
        s = self.state(code, tokens[0])
        self.assertEqual(s["phase"], "reveal")
        self.assertEqual(s["reveal"]["kind"], "captains")
        self.assertTrue(all(t["captain"] for t in s["teams"]))
        state = self.wait_phase(code, tokens[0], {"roll"})
        # sayfa yenileme: aynı token ile aynı oyuncu ve takım
        again = self.state(code, tokens[0])
        self.assertEqual(again["me"]["pid"], state["me"]["pid"])
        self.assertEqual(again["me"]["team"], state["me"]["team"])
        # yetkisiz zar
        cur = state["turn"]["team"]
        room = self.server_mod.HUB.rooms[code]
        captain_pid = room.teams[cur].captain
        bad = [t for t in tokens if room.player_by_token(t).pid != captain_pid][0]
        st, err = self.post("/api/roll", {"code": code, "token": bad})
        self.assertEqual(st, 403)
        st, err = self.post("/api/roll", {"code": code, "token": "sahte"})
        self.assertEqual(st, 401)
        good = [t for t in tokens if room.player_by_token(t).pid == captain_pid][0]
        st, ok = self.post("/api/roll", {"code": code, "token": good})
        self.assertEqual(st, 200)
        st, again = self.post("/api/roll", {"code": code, "token": good})
        self.assertEqual(st, 409)                    # çift tıklama ikinci zar üretmez
        self.assertEqual(ok["state"]["dice"]["seq"], 1)
        st, j = self.post("/api/join", {"code": code, "name": "Geç"})
        self.assertEqual(st, 409)
        st, html = self.get("/")
        self.assertEqual(st, 200)
        self.assertIn("Gölet".encode(), html)
        st, b = self.get("/api/board")
        self.assertEqual(len(json.loads(b)["nodes"]), len(BOARD))

    def test_long_poll_wakes_on_change(self):
        st, host = self.post("/api/create", {"name": "A"})
        code, tok = host["code"], host["token"]
        v = host["state"]["version"]
        result = {}

        def waiter():
            st, raw = self.get(f"/api/state?code={code}&token={tok}&v={v}")
            result["v"] = json.loads(raw)["version"]

        th = threading.Thread(target=waiter)
        th.start()
        import time
        time.sleep(0.3)
        self.post("/api/join", {"code": code, "name": "B"})
        th.join(5)
        self.assertGreater(result.get("v", -1), v)


class DrawAndCaptainTests(unittest.TestCase):
    def test_split_into_math(self):
        from game import split_into
        self.assertEqual(split_into(16, 4), [4, 4, 4, 4])
        self.assertEqual(split_into(17, 4), [5, 4, 4, 4])
        self.assertEqual(split_into(16, 5), [4, 3, 3, 3, 3])
        self.assertEqual(split_into(3, 5), [1, 1, 1])     # oyuncudan fazla takım olmaz
        for n in range(1, 61):
            for k in range(1, 13):
                s = split_into(n, k)
                self.assertEqual(sum(s), n)
                self.assertEqual(len(s), min(n, k))
                self.assertLessEqual(max(s) - min(s), 1)

    def test_host_chooses_team_count(self):
        room, clock, rng, players = make_room(16)
        self.assertEqual(room.effective_team_count(), 4)   # varsayılan: 4'er kişi
        with self.assertRaises(GameError):
            room.set_team_count(players[3].pid, 2)
        room.set_team_count(players[0].pid, 3)
        room.start(players[0].pid)
        self.assertEqual(sorted(len(t.members) for t in room.teams), [5, 5, 6])

    def test_team_count_clamped_to_players(self):
        room, clock, rng, players = make_room(3)
        room.set_team_count(players[0].pid, 8)
        room.start(players[0].pid)
        self.assertEqual(len(room.teams), 3)

    def test_draw_order_matches_teams(self):
        room, clock, rng, players = make_room(16)
        room.start(players[0].pid, 4)
        self.assertEqual(room.phase, "draw")
        order = room.draw["order"]
        self.assertEqual(sorted(o["name"] for o in order), sorted(p.name for p in players))
        for o in order:
            pid = [p.pid for p in players if p.name == o["name"]][0]
            self.assertIn(pid, room.teams[o["team"]].members)
        self.assertTrue(all(t.captain is None for t in room.teams))   # kaptanı takım seçer
        with self.assertRaises(GameError):
            room.roll(players[0].pid)

    def _to_vote(self, n=8, k=2):
        room, clock, rng, players = make_room(n)
        room.start(players[0].pid, k)
        run_until(room, clock, {"captain_vote"}, limit=2000)
        return room, clock, rng, players

    def test_majority_elects_captain_and_ends_early(self):
        room, clock, rng, players = self._to_vote()
        chosen = {}
        for t in room.teams:
            chosen[t.id] = t.members[1]
            first = t.members[0]
            for m in list(t.members):
                target = chosen[t.id] if m != chosen[t.id] else first
                room.captain_vote(m, t.members.index(target))
        for t in room.teams:
            self.assertEqual(t.captain, chosen[t.id])
            self.assertEqual(t.members[0], chosen[t.id])    # kaptan tahtada önde
        self.assertEqual(room.phase, "reveal")
        caps = room.reveal["captains"]
        self.assertTrue(all(c["method"] == "oy" for c in caps))
        run_until(room, clock, {"roll"})

    def test_vote_rules(self):
        room, clock, rng, players = self._to_vote()
        a, b = room.teams
        with self.assertRaises(GameError):
            room.captain_vote(a.members[0], 0)              # kendine oy yok
        room.captain_vote(a.members[0], 1)
        with self.assertRaises(GameError):
            room.captain_vote(a.members[0], 2)              # tek oy
        with self.assertRaises(GameError):
            room.captain_vote(a.members[0], 99)

    def test_tie_and_no_votes(self):
        room, clock, rng, players = self._to_vote()
        a, b = room.teams
        m = list(a.members)
        room.captain_vote(m[0], 1)
        room.captain_vote(m[1], 0)                          # 1-1 eşitlik
        clock.advance(game.CAPTAIN_VOTE_MS + 1)
        room.tick()
        self.assertIn(a.captain, (m[0], m[1]))
        caps = {c["team"]: c for c in room.reveal["captains"]}
        self.assertEqual(caps[a.id]["method"], "esitlik")
        self.assertEqual(caps[b.id]["method"], "kura")      # kimse oy vermedi
        self.assertIn(b.captain, b.members)

    def test_single_member_team_auto_captain(self):
        room, clock, rng, players = make_room(1)
        room.start(players[0].pid)
        run_until(room, clock, {"roll"}, limit=2000)
        self.assertEqual(room.teams[0].captain, players[0].pid)


if __name__ == "__main__":
    unittest.main()
