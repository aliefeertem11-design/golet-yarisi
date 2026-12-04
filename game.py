"""Gölet Yarışı – tek yetkili oyun durumu (sunucu tarafı).

Bütün kurallar burada. İstemci sadece istek gönderir (zar at, rota seç,
oy ver); zar, konum, kalkan ve sıra yalnızca bu sınıfta değişir.
Süreler sunucunun saatine göre (milisaniye) işler. Testler için saat
(`clock`) ve rastgelelik (`rng`) dışarıdan verilebilir.
"""

import random
import secrets
import time

from board import BOARD, START, FINISH
from questions import QUESTIONS

# --- Süreler (ms) ---
DICE_SPIN_MS = 900
STEP_MS = 240
BRIDGE_STEP_MS = 700
MOVE_BUFFER_MS = 350
ROLL_TIMEOUT_MS = 30_000
CHOICE_TIMEOUT_MS = 15_000
QUESTION_TIMEOUT_MS = 25_000
REVEAL_MS = 2_800
CARD_REVEAL_MS = 3_400
QUESTION_REVEAL_MS = 7_500
DRAW_DELAY_MS = 600
DRAW_INTRO_MS = 1_600
DRAW_STEP_MIN = 220
DRAW_STEP_MAX = 450
DRAW_OUTRO_MS = 2_600
CAPTAIN_VOTE_MS = 30_000
CAPTAIN_REVEAL_MS = 6_000

MAX_PLAYERS = 60
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

TEAM_STYLES = [
    ("Turkuaz", "#19b5a5"), ("Mercan", "#ef5a4c"), ("Sarı", "#f2b51f"),
    ("Yeşil", "#4caf50"), ("Mor", "#8e63d2"), ("Turuncu", "#f08a24"),
    ("Mavi", "#2f7fe0"), ("Pembe", "#e8579a"), ("Kahve", "#9a6a43"),
    ("Lacivert", "#3a4fa8"), ("Zeytin", "#7f9a2e"), ("Gri", "#6f7f8c"),
]

CARDS = {
    "fwd2": {"title": "2 İleri", "text": "Takım 2 kare ileri gider.", "icon": "fwd"},
    "back2": {"title": "2 Geri", "text": "Takım 2 kare geri gider.", "icon": "back"},
    "shield": {"title": "Kalkan", "text": "Takım bir kalkan kazanır.", "icon": "shield"},
}


class GameError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def now_ms():
    return int(time.time() * 1000)


def split_into(n, k):
    """n oyuncuyu k takıma böl: takımlar arasındaki fark en fazla 1 kişi."""
    if n <= 0 or k <= 0:
        return []
    k = min(k, n)
    base, extra = divmod(n, k)
    return [base + 1] * extra + [base] * (k - extra)


def split_sizes(n):
    """n oyuncuyu en fazla 4 kişilik, olabildiğince dengeli takımlara böl."""
    if n <= 0:
        return []
    k = -(-n // 4)  # ceil(n/4)
    base, extra = divmod(n, k)
    return [base + 1] * extra + [base] * (k - extra)


class Player:
    def __init__(self, pid, name, token):
        self.pid = pid
        self.name = name
        self.token = token
        self.last_seen = 0


class Team:
    def __init__(self, tid, members, captain, name, color):
        self.id = tid
        self.num = tid + 1
        self.members = members          # pid listesi
        self.captain = captain          # pid
        self.name = name
        self.color = color
        self.pos = START
        self.history = [START]          # gerçekten geçilen güzergâh
        self.shield = False
        self.skip_next = False
        self.seen_questions = set()


class Room:
    def __init__(self, code, rng=None, clock=None, board=BOARD, questions=QUESTIONS):
        self.code = code
        self.rng = rng or random.Random()
        self.clock = clock or now_ms
        self.board = board
        self.questions = {q["id"]: q for q in questions}
        self.players = {}               # pid -> Player
        self.join_order = []
        self.host = None
        self.phase = "lobby"
        self.team_count = None
        self.version = 0
        self.created = self.clock()
        self.touched = self.created
        self._reset_game_state()

    def _reset_game_state(self):
        self.teams = []
        self.turn_order = []
        self.turn_ptr = 0
        self.dice = {"value": None, "seq": 0, "at": 0, "team": None}
        self.anim = None
        self.anim_seq = 0
        self.not_before = 0
        self.move = None
        self.choice = None
        self.question = None
        self.reveal = None
        self.last_card = None
        self.deadline = None
        self._on_deadline = None
        self.winner = None
        self.log = []
        self.round = 0
        self.last_route = None
        self.draw = None
        self.cvote = None

    # ------------------------------------------------------------ yardımcılar
    def now(self):
        return self.clock()

    def bump(self):
        self.version += 1
        self.touched = self.now()

    def _log(self, text, team=None):
        self.log.append({"t": self.now(), "text": text,
                         "team": team.id if team else None})
        self.log = self.log[-12:]

    def team_of(self, pid):
        for t in self.teams:
            if pid in t.members:
                return t
        return None

    def current_team(self):
        if not self.turn_order:
            return None
        return self.teams[self.turn_order[self.turn_ptr]]

    def player_by_token(self, token):
        for p in self.players.values():
            if secrets.compare_digest(p.token, token or ""):
                return p
        raise GameError("Oturum bulunamadı. Odaya yeniden katıl.", 401)

    def _set_deadline(self, ms, fn):
        self.deadline = ms
        self._on_deadline = fn

    def _clear_deadline(self):
        self.deadline = None
        self._on_deadline = None

    # ------------------------------------------------------------ oda / lobi
    def add_player(self, name):
        if self.phase != "lobby":
            raise GameError("Oyun başladı; yeni oyuncu katılamaz. "
                            "Daha önce katıldıysan aynı cihazdan sayfayı yenile.", 409)
        name = " ".join((name or "").split())[:20]
        if not name:
            raise GameError("Takma ad gerekli.")
        if len(self.players) >= MAX_PLAYERS:
            raise GameError("Oda dolu.")
        taken = {p.name.lower() for p in self.players.values()}
        base, i = name, 2
        while name.lower() in taken:
            name = f"{base} {i}"
            i += 1
        pid = "p" + secrets.token_hex(4)
        p = Player(pid, name, secrets.token_urlsafe(18))
        p.last_seen = self.now()
        self.players[pid] = p
        self.join_order.append(pid)
        if self.host is None:
            self.host = pid
        self._log(f"{name} odaya katıldı.")
        self.bump()
        return p

    # ------------------------------------------------------------ takım sayısı
    def default_team_count(self):
        return max(1, -(-len(self.players) // 4))

    def effective_team_count(self):
        n = len(self.players)
        k = self.team_count or self.default_team_count()
        return max(1, min(k, n, len(TEAM_STYLES))) if n else 0

    def set_team_count(self, pid, k):
        if pid != self.host:
            raise GameError("Takım sayısını yalnızca oda sahibi seçebilir.", 403)
        if self.phase != "lobby":
            raise GameError("Oyun başladıktan sonra takım sayısı değişmez.", 409)
        if not isinstance(k, int) or not 1 <= k <= len(TEAM_STYLES):
            raise GameError(f"Takım sayısı 1 ile {len(TEAM_STYLES)} arasında olmalı.")
        self.team_count = k
        self.bump()

    # ------------------------------------------------------------ başlangıç: kura
    def start(self, pid, team_count=None):
        if pid != self.host:
            raise GameError("Oyunu yalnızca oda sahibi başlatabilir.", 403)
        if self.phase != "lobby":
            raise GameError("Oyun zaten başladı.", 409)
        if not self.players:
            raise GameError("Oyuncu yok.")
        if team_count is not None:
            self.set_team_count(pid, team_count)
        k = self.effective_team_count()
        self._reset_game_state()
        pids = list(self.join_order)
        self.rng.shuffle(pids)                      # bir kez karıştır
        sizes = split_into(len(pids), k)
        i = 0
        assigned = []
        for tid, size in enumerate(sizes):
            members = pids[i:i + size]
            i += size
            cname, color = TEAM_STYLES[tid]
            self.teams.append(Team(tid, members, None, cname, color))
            assigned += [(m, tid) for m in members]
        # kura sırası: oyuncular rastgele sırayla açıklanır
        self.rng.shuffle(assigned)
        n = len(assigned)
        interval = max(DRAW_STEP_MIN, min(DRAW_STEP_MAX, 6500 // max(1, n)))
        begin = self.now() + DRAW_DELAY_MS
        self.draw = {"start_at": begin, "interval": interval,
                     "intro_ms": DRAW_INTRO_MS,
                     "order": [{"name": self.players[p].name, "team": t} for p, t in assigned],
                     "end_at": begin + DRAW_INTRO_MS + n * interval + DRAW_OUTRO_MS}
        self.phase = "draw"
        self._log(f"Kura çekildi: {n} oyuncu, {len(self.teams)} takım ({'-'.join(map(str, sizes))}).")
        self._set_deadline(self.draw["end_at"], self._begin_captain_vote)
        self.bump()

    # ------------------------------------------------------------ kaptan seçimi
    def _begin_captain_vote(self):
        for t in self.teams:
            if len(t.members) == 1:
                t.captain = t.members[0]
        if all(t.captain for t in self.teams):
            return self._finish_captain_vote()
        self.phase = "captain_vote"
        self.cvote = {"votes": {t.id: {} for t in self.teams},
                      "deadline": self.now() + CAPTAIN_VOTE_MS}
        self._set_deadline(self.cvote["deadline"], self._finish_captain_vote)

    def captain_vote(self, pid, index):
        if self.phase != "captain_vote":
            raise GameError("Şu anda kaptan oylaması yok.", 409)
        team = self.team_of(pid)
        if team is None or team.captain:
            raise GameError("Takımının kaptanı zaten belli.", 409)
        if not isinstance(index, int) or not 0 <= index < len(team.members):
            raise GameError("Geçersiz aday.")
        if team.members[index] == pid:
            raise GameError("Kendine oy veremezsin, bir takım arkadaşını seç.")
        votes = self.cvote["votes"][team.id]
        if pid in votes:
            raise GameError("Oyunu zaten verdin.", 409)
        votes[pid] = index
        if all(t.captain or len(self.cvote["votes"][t.id]) >= len(t.members) for t in self.teams):
            self._finish_captain_vote()
        self.bump()

    def _finish_captain_vote(self):
        results = []
        for t in self.teams:
            votes = self.cvote["votes"].get(t.id, {}) if self.cvote else {}
            counts = [0] * len(t.members)
            for idx in votes.values():
                counts[idx] += 1
            if t.captain and len(t.members) == 1:
                method = "tek"
            elif not votes:
                t.captain = self.rng.choice(t.members)
                method = "kura"
            else:
                best = max(counts)
                tied = [t.members[i] for i, c in enumerate(counts) if c == best]
                t.captain = self.rng.choice(tied)
                method = "oy" if len(tied) == 1 else "esitlik"
            cap_idx = t.members.index(t.captain)
            cap_votes = counts[cap_idx]
            t.members = [t.captain] + [m for m in t.members if m != t.captain]
            results.append({"team": t.id, "captain": self.players[t.captain].name,
                            "votes": cap_votes, "voters": len(votes), "method": method})
            self._log(f"Takım {t.num} kaptanı: {self.players[t.captain].name}.", t)
        self.cvote = None
        self.turn_order = list(range(len(self.teams)))
        self.rng.shuffle(self.turn_order)
        self.turn_ptr = 0
        self._show_reveal(None, "captains", "Kaptanlar belli oldu!",
                          "Takım sırası rastgele belirlendi. İlk zar birazdan!",
                          CAPTAIN_REVEAL_MS, self._begin_turn,
                          {"captains": results,
                           "order": [self.teams[i].num for i in self.turn_order]})

    def back_to_lobby(self, pid):
        if pid != self.host:
            raise GameError("Yalnızca oda sahibi yeni oyun açabilir.", 403)
        if self.phase != "finished":
            raise GameError("Oyun bitmeden yeni oyun açılamaz.", 409)
        self._reset_game_state()
        self.phase = "lobby"
        self.bump()

    # ------------------------------------------------------------ tur akışı
    def _begin_turn(self):
        team = self.current_team()
        self.phase = "roll"
        self.move = None
        self.choice = None
        self.question = None
        self.reveal = None
        self._set_deadline(self.now() + ROLL_TIMEOUT_MS, self._roll_timeout)

    def _end_turn(self):
        if self.phase == "finished":
            return
        self.turn_ptr = (self.turn_ptr + 1) % len(self.turn_order)
        if self.turn_ptr == 0:
            self.round += 1
        team = self.current_team()
        if team.skip_next:
            team.skip_next = False
            self._log(f"Takım {team.num} kırık köprü yüzünden turu atlıyor.", team)
            self._show_reveal(team, "skip", "Tur atlandı",
                              f"Takım {team.num} ({team.name}) kırık köprüde bekliyor. Sıra geçiyor.",
                              REVEAL_MS, self._end_turn)
            return
        self._begin_turn()

    def _roll_timeout(self):
        team = self.current_team()
        self._log(f"Takım {team.num} zamanında zar atmadı, sıra geçti.", team)
        self._show_reveal(team, "timeout", "Süre doldu",
                          f"Takım {team.num} kaptanı 30 saniyede zar atmadı. Sıra geçiyor.",
                          REVEAL_MS, self._end_turn)

    def _show_reveal(self, team, kind, title, text, duration, then, extra=None):
        self.phase = "reveal"
        self.question = None
        self.reveal = {"team": team.id if team else None, "kind": kind,
                       "title": title, "text": text,
                       "until": self.now() + duration}
        if extra:
            self.reveal.update(extra)
        self._set_deadline(self.now() + duration, then)

    # ------------------------------------------------------------ zar
    def roll(self, pid):
        team = self.current_team()
        if self.phase != "roll" or team is None:
            raise GameError("Şu anda zar atılamaz.", 409)
        if pid != team.captain:
            raise GameError("Zarı yalnızca sırası gelen takımın kaptanı atabilir.", 403)
        value = self.rng.randint(1, 6)
        now = self.now()
        self.dice = {"value": value, "seq": self.dice["seq"] + 1, "at": now,
                     "team": team.id}
        self.not_before = now + DICE_SPIN_MS
        self._log(f"Takım {team.num} kaptanı {value} attı.", team)
        self._start_move(team, value, "fwd", "dice", self._after_dice_move)
        self.bump()
        return value

    # ------------------------------------------------------------ hareket
    def _start_move(self, team, n, direction, source, on_done):
        self.move = {"team": team.id, "remaining": n, "dir": direction,
                     "source": source, "on_done": on_done, "total": n}
        self.question = None
        self.reveal = None
        self._continue_move(None)

    def _continue_move(self, side):
        m = self.move
        team = self.teams[m["team"]]
        start_node = team.pos
        steps = []
        if m["dir"] == "fwd":
            while m["remaining"] > 0:
                node = self.board[team.pos]
                if node["type"] == "finish":
                    m["remaining"] = 0
                    break
                if len(node["next"]) == 2:
                    if side is None:
                        break           # rota seçimi gerekli
                    nxt = node["branch"][side]
                    side = None
                else:
                    nxt = node["next"][0]
                team.pos = nxt
                team.history.append(nxt)
                steps.append(nxt)
                m["remaining"] -= 1
        else:
            while m["remaining"] > 0 and len(team.history) > 1:
                team.history.pop()
                team.pos = team.history[-1]
                steps.append(team.pos)
                m["remaining"] -= 1
            m["remaining"] = 0          # başlangıcın gerisine gidilmez
        if steps:
            self._animate(team, start_node, steps, m["dir"], STEP_MS,
                          remaining_after=m["remaining"])
            self._set_deadline(self._anim_end() + MOVE_BUFFER_MS, self._post_segment)
        else:
            self._post_segment()

    def _animate(self, team, start, steps, direction, step_ms, remaining_after=0, kind="walk"):
        begin = max(self.now(), self.not_before)
        self.anim_seq += 1
        self.anim = {"seq": self.anim_seq, "team": team.id, "from": start,
                     "path": steps, "dir": direction, "step_ms": step_ms,
                     "start_at": begin, "kind": kind,
                     "remaining_after": remaining_after}
        self.phase = "moving"
        self.reveal = None

    def _anim_end(self):
        a = self.anim
        return a["start_at"] + a["step_ms"] * len(a["path"])

    def _post_segment(self):
        m = self.move
        team = self.teams[m["team"]]
        node = self.board[team.pos]
        if m["dir"] == "fwd" and m["remaining"] > 0 and len(node["next"]) == 2:
            br = node["branch"]
            self.phase = "choice"
            self.reveal = None
            begin = max(self.now(), self.not_before)
            self.choice = {
                "team": team.id, "node": team.pos, "remaining": m["remaining"],
                "deadline": begin + CHOICE_TIMEOUT_MS,
                "options": {
                    "left": {"len": br["left_len"], "risk": br["left_risk"]},
                    "right": {"len": br["right_len"], "risk": br["right_risk"]},
                },
                "safe": br["safe"],
            }
            self._set_deadline(self.choice["deadline"], self._choice_timeout)
            return
        self.move = None
        m["on_done"](team)

    def choose(self, pid, side):
        if side not in ("left", "right"):
            raise GameError("Geçersiz yön.")
        if self.phase != "choice" or not self.choice:
            raise GameError("Şu anda rota seçilmiyor.", 409)
        team = self.teams[self.choice["team"]]
        if pid != team.captain:
            raise GameError("Rotayı yalnızca kaptan seçebilir.", 403)
        self._apply_choice(team, side, auto=False)
        self.bump()

    def _choice_timeout(self):
        team = self.teams[self.choice["team"]]
        self._apply_choice(team, self.choice["safe"], auto=True)

    def _apply_choice(self, team, side, auto):
        label = "sol" if side == "left" else "sağ"
        if auto:
            self._log(f"Takım {team.num} için süre doldu, güvenli {label} yol seçildi.", team)
        else:
            self._log(f"Takım {team.num} kaptanı {label} yolu seçti.", team)
        self.last_route = {"team": team.id, "side": side, "auto": auto}
        self.choice = None
        self.not_before = 0
        self._continue_move(side)

    def _after_dice_move(self, team):
        if self._check_finish(team):
            return
        self._resolve_tile(team)

    def _after_effect_move(self, team):
        if self._check_finish(team):
            return
        self._end_turn()

    def _check_finish(self, team):
        if team.pos == FINISH:
            self.phase = "finished"
            self.winner = team.id
            self._clear_deadline()
            self.move = None
            self.choice = None
            self.question = None
            self.reveal = None
            self._log(f"Takım {team.num} ({team.name}) bitişe ulaştı ve kazandı!", team)
            return True
        return False

    # ------------------------------------------------------------ kare etkileri
    def _resolve_tile(self, team):
        typ = self.board[team.pos]["type"]
        if typ == "question":
            self._start_question(team, pit=False)
        elif typ == "pit":
            self._start_question(team, pit=True)
        elif typ == "mud":
            self._negative(team, "mud", "Çamur", "Takım 3 kare geri gidiyor.",
                           lambda: self._start_move(team, 3, "back", "effect", self._after_effect_move))
        elif typ == "current":
            self._negative(team, "current", "Ters akıntı", "Takım 2 kare geri sürükleniyor.",
                           lambda: self._start_move(team, 2, "back", "effect", self._after_effect_move))
        elif typ == "whirlpool":
            k, found = self._whirlpool_distance(team)
            text = ("Girdap takımı en son geçtiği su sorusu karesine çekiyor."
                    if found else "Geride soru karesi yok: takım 2 kare geri gidiyor.")
            self._negative(team, "whirlpool", "Girdap", text,
                           lambda: self._start_move(team, k, "back", "effect", self._after_effect_move))
        elif typ == "broken_bridge":
            def skip():
                team.skip_next = True
                self._end_turn()
            self._negative(team, "broken_bridge", "Kırık köprü",
                           "Takım bir sonraki turunu atlayacak.", skip)
        elif typ == "ice":
            if self.rng.random() < 0.5:
                self._log(f"Takım {team.num} buzda 2 kare ileri kaydı.", team)
                self._show_reveal(team, "ice", "Kaygan buz: Yazı!",
                                  "Şanslısınız, takım 2 kare ileri kayıyor.", REVEAL_MS,
                                  lambda: self._start_move(team, 2, "fwd", "effect", self._after_effect_move),
                                  {"coin": "yazi"})
            else:
                self._negative(team, "ice", "Kaygan buz: Tura!",
                               "Ayak kaydı, takım 2 kare geri kayıyor.",
                               lambda: self._start_move(team, 2, "back", "effect", self._after_effect_move),
                               {"coin": "tura"})
        elif typ == "treasure":
            if team.shield:
                text = "Takımın zaten bir kalkanı var (en fazla 1 kalkan)."
            else:
                team.shield = True
                text = "Takım bir kalkan kazandı! Sonraki olumsuz etkiyi bir kez engeller."
            self._log(f"Takım {team.num} hazine sandığı buldu.", team)
            self._show_reveal(team, "treasure", "Hazine sandığı", text, REVEAL_MS, self._end_turn)
        elif typ == "shortcut":
            exit_node = self.board[team.pos]["jump_to"]

            def jump():
                start = team.pos
                team.pos = exit_node
                team.history.append(exit_node)
                self.move = {"team": team.id, "remaining": 0, "dir": "fwd",
                             "source": "effect", "on_done": self._after_effect_move, "total": 1}
                self._animate(team, start, [exit_node], "fwd", BRIDGE_STEP_MS, kind="bridge")
                self._set_deadline(self._anim_end() + MOVE_BUFFER_MS, self._post_segment)
            self._log(f"Takım {team.num} kestirme köprüden geçiyor.", team)
            self._show_reveal(team, "shortcut", "Kestirme köprü",
                              "Takım köprüden karşıya geçiyor!", REVEAL_MS, jump)
        elif typ == "surprise":
            self._draw_card(team)
        else:
            self._end_turn()

    def _negative(self, team, kind, title, text, action, extra=None):
        if team.shield:
            team.shield = False
            self._log(f"Takım {team.num} kalkanı {title.lower()} etkisini engelledi.", team)
            self._show_reveal(team, "shielded", f"{title} – kalkan korudu!",
                              "Kalkan bu olumsuz etkiyi engelledi ve kullanıldı.",
                              REVEAL_MS, self._end_turn, extra)
            return
        self._log(f"Takım {team.num}: {title}. {text}", team)
        self._show_reveal(team, kind, title, text, REVEAL_MS, action, extra)

    def _whirlpool_distance(self, team):
        h = team.history
        for i in range(len(h) - 2, -1, -1):
            if self.board[h[i]]["type"] == "question":
                return len(h) - 1 - i, True
        return 2, False

    def _draw_card(self, team):
        key = self.rng.choice(list(CARDS))
        card = CARDS[key]
        self.last_card = {"key": key, "title": card["title"], "text": card["text"],
                          "icon": card["icon"], "team": team.id, "at": self.now()}
        self._log(f"Takım {team.num} sürpriz kart çekti: {card['title']}.", team)
        extra = {"card": key}
        if key == "fwd2":
            self._show_reveal(team, "card", "Sürpriz kart: 2 İleri", card["text"], CARD_REVEAL_MS,
                              lambda: self._start_move(team, 2, "fwd", "effect", self._after_effect_move),
                              extra)
        elif key == "back2":
            self._negative(team, "card", "Sürpriz kart: 2 Geri", card["text"],
                           lambda: self._start_move(team, 2, "back", "effect", self._after_effect_move),
                           extra)
        else:
            text = card["text"] if not team.shield else "Takımın zaten kalkanı var (en fazla 1)."
            team.shield = True
            self._show_reveal(team, "card", "Sürpriz kart: Kalkan", text, CARD_REVEAL_MS,
                              self._end_turn, extra)

    # ------------------------------------------------------------ sorular
    def _pick_question(self, team):
        pool = [qid for qid in self.questions if qid not in team.seen_questions]
        if not pool:
            team.seen_questions.clear()
            pool = list(self.questions)
        qid = self.rng.choice(sorted(pool))
        team.seen_questions.add(qid)
        return qid

    def _start_question(self, team, pit):
        qid = self._pick_question(team)
        self.phase = "question"
        self.question = {"team": team.id, "qid": qid, "pit": pit, "votes": {},
                         "deadline": self.now() + QUESTION_TIMEOUT_MS}
        self._set_deadline(self.question["deadline"], self._finish_question)

    def vote(self, pid, option):
        if self.phase != "question" or not self.question:
            raise GameError("Şu anda oylama yok.", 409)
        team = self.teams[self.question["team"]]
        if pid not in team.members:
            raise GameError("Bu soruya yalnızca sırası gelen takım oy verebilir.", 403)
        q = self.questions[self.question["qid"]]
        if not isinstance(option, int) or not 0 <= option < len(q["options"]):
            raise GameError("Geçersiz seçenek.")
        if pid in self.question["votes"]:
            raise GameError("Oyunu zaten verdin.", 409)
        self.question["votes"][pid] = option
        if len(self.question["votes"]) >= len(team.members):
            self._finish_question()
        self.bump()

    @staticmethod
    def tally(votes, captain, n_options):
        counts = [0] * n_options
        for o in votes.values():
            counts[o] += 1
        best = max(counts) if votes else 0
        if best == 0:
            return None, counts
        tied = [i for i, c in enumerate(counts) if c == best]
        if len(tied) == 1:
            return tied[0], counts
        cv = votes.get(captain)
        if cv in tied:
            return cv, counts
        return None, counts

    def _finish_question(self):
        qs = self.question
        team = self.teams[qs["team"]]
        q = self.questions[qs["qid"]]
        answer, counts = self.tally(qs["votes"], team.captain, len(q["options"]))
        correct = answer == q["correct"]
        qs["result"] = {"answer": answer, "counts": counts, "correct": correct,
                        "correct_option": q["correct"],
                        "explanation": q["explanation"], "source": q.get("source")}
        if answer is None:
            verdict = "Takım cevabı oluşmadı."
        elif correct:
            verdict = "Doğru cevap!"
        else:
            verdict = "Yanlış cevap."
        if qs["pit"]:
            if correct:
                consequence, then = "Çukurdan kurtuldunuz, takım yerinde kalıyor.", self._end_turn
            elif team.shield:
                team.shield = False
                consequence, then = "Kalkan çukur cezasını engelledi ve kullanıldı.", self._end_turn
            else:
                consequence = "Takım çukura düştü: 3 kare geri."
                then = lambda: self._start_move(team, 3, "back", "effect", self._after_effect_move)
        else:
            if correct:
                consequence = "Ödül: takım 2 kare ileri gidiyor."
                then = lambda: self._start_move(team, 2, "fwd", "effect", self._after_effect_move)
            else:
                consequence, then = "Takım yerinde kalıyor.", self._end_turn
        qs["result"]["verdict"] = verdict
        qs["result"]["consequence"] = consequence
        self._log(f"Takım {team.num}: {verdict} {consequence}", team)
        self.phase = "reveal"
        self.reveal = {"team": team.id, "kind": "question", "title": verdict,
                       "text": consequence, "until": self.now() + QUESTION_REVEAL_MS}
        self._set_deadline(self.now() + QUESTION_REVEAL_MS, then)

    # ------------------------------------------------------------ zamanlayıcı
    def tick(self):
        """Süresi dolan aşamaları ilerletir. Değişiklik olduysa True döner."""
        changed = False
        guard = 0
        while self.deadline is not None and self.now() >= self.deadline and guard < 20:
            fn = self._on_deadline
            self._clear_deadline()
            if fn:
                fn()
            changed = True
            guard += 1
        if changed:
            self.bump()
        return changed

    # ------------------------------------------------------------ istemci görünümü
    def ranking(self):
        return sorted(self.teams, key=lambda t: (0 if t.id == self.winner else 1,
                                                 self.board[t.pos]["dist"], t.num))

    def view(self, pid):
        me = self.players.get(pid)
        my_team = self.team_of(pid)
        cur = self.current_team()
        names = {p.pid: p.name for p in self.players.values()}
        rank = {t.id: i + 1 for i, t in enumerate(self.ranking())}
        out = {
            "code": self.code,
            "version": self.version,
            "server_now": self.now(),
            "phase": self.phase,
            "host": names.get(self.host),
            "me": {
                "pid": pid, "name": me.name if me else None,
                "is_host": pid == self.host,
                "team": my_team.id if my_team else None,
                "is_captain": bool(my_team and my_team.captain == pid),
            },
            "players": [names[p] for p in self.join_order],
            "team_count": self.effective_team_count() if self.phase == "lobby" else len(self.teams),
            "team_count_auto": self.team_count is None,
            "max_teams": min(len(TEAM_STYLES), max(1, len(self.players))),
            "player_count": len(self.players),
            "teams": [{
                "id": t.id, "num": t.num, "name": t.name, "color": t.color,
                "members": [names[m] for m in t.members],
                "size": len(t.members),
                "captain": names.get(t.captain),
                "pos": t.pos, "shield": t.shield, "skip_next": t.skip_next,
                "rank": rank[t.id], "dist": self.board[t.pos]["dist"],
            } for t in self.teams],
            "turn": {"team": cur.id if cur else None, "order": self.turn_order,
                     "round": self.round + 1},
            "dice": self.dice,
            "anim": self.anim,
            "deadline": self.deadline,
            "choice": self.choice,
            "reveal": self.reveal,
            "last_card": self.last_card,
            "winner": self.winner,
            "log": self.log[-8:],
            "move_remaining": self.move["remaining"] if self.move else 0,
            "last_route": self.last_route,
        }
        out["draw"] = self.draw if self.phase in ("draw", "captain_vote") else None
        if self.phase == "captain_vote" and self.cvote:
            cv = {"deadline": self.cvote["deadline"],
                  "teams": [{"team": t.id, "voted": len(self.cvote["votes"][t.id]),
                             "total": len(t.members), "done": bool(t.captain)} for t in self.teams]}
            if my_team and not my_team.captain:
                mv = self.cvote["votes"][my_team.id].get(pid)
                cv["mine"] = {"candidates": [{"index": i, "name": names[m], "me": m == pid}
                                             for i, m in enumerate(my_team.members)],
                              "my_vote": mv, "can_vote": mv is None}
            out["captain_vote"] = cv
        else:
            out["captain_vote"] = None
        if self.question:
            qs = self.question
            q = self.questions[qs["qid"]]
            team = self.teams[qs["team"]]
            qv = {"team": qs["team"], "topic": q["topic"], "text": q["text"],
                  "options": q["options"], "pit": qs["pit"],
                  "deadline": qs["deadline"],
                  "voted": len(qs["votes"]), "total": len(team.members),
                  "my_vote": qs["votes"].get(pid),
                  "can_vote": pid in team.members and pid not in qs["votes"]
                  and self.phase == "question"}
            if "result" in qs:            # doğru cevap ancak oylama bitince
                qv["result"] = qs["result"]
            out["question"] = qv
        else:
            out["question"] = None
        return out


def new_code(existing, rng=random.SystemRandom()):
    while True:
        code = "".join(rng.choice(CODE_ALPHABET) for _ in range(5))
        if code not in existing:
            return code
