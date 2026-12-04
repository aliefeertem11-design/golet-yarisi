"""Gölet haritası: düğüm tabanlı (id, koordinat, tür, sonraki kareler).

Harita 1600x1000'lik bir çizim alanına göre tanımlanır. Her düğümün
`next` listesi vardır; yol ayrımı olan düğümlerde ayrıca `branch`
sözlüğü sol/sağ kolun ilk karesini ve güvenli tarafı söyler.
"""

# Kare türleri ve görünen adları
TILE_TYPES = {
    "start": "Başlangıç",
    "normal": "Taş",
    "finish": "Bitiş",
    "question": "Su sorusu",
    "mud": "Çamur",
    "current": "Ters akıntı",
    "whirlpool": "Girdap",
    "broken_bridge": "Kırık köprü",
    "ice": "Kaygan buz",
    "pit": "Çukur",
    "treasure": "Hazine sandığı",
    "shortcut": "Kestirme köprü",
    "surprise": "Sürpriz kart",
}

# (id, x, y, tür)
_NODES = [
    # --- Başlangıç bölümü ---
    (0, 80, 880, "start"),
    (1, 215, 915, "normal"),
    (2, 320, 915, "question"),
    (3, 420, 895, "normal"),
    (4, 500, 830, "normal"),
    (5, 530, 740, "normal"),          # 1. yol ayrımı
    # --- 1. ayrım: SOL (uzun, güvenli) ---
    (6, 440, 690, "normal"),
    (7, 345, 660, "normal"),
    (8, 255, 610, "normal"),
    (9, 190, 530, "question"),
    (10, 170, 435, "normal"),
    (11, 200, 340, "normal"),
    (12, 260, 260, "question"),
    (13, 350, 210, "normal"),
    # --- 1. ayrım: SAĞ (kısa, riskli) ---
    (15, 610, 670, "normal"),
    (16, 640, 585, "ice"),
    (17, 630, 490, "normal"),
    (18, 585, 390, "whirlpool"),
    (19, 520, 290, "normal"),
    # --- Orta bölüm ---
    (20, 450, 175, "normal"),         # 1. birleşme
    (21, 555, 130, "normal"),
    (22, 665, 115, "mud"),
    (23, 775, 125, "normal"),
    (24, 875, 165, "surprise"),
    (25, 935, 250, "normal"),
    (26, 950, 350, "question"),
    (27, 935, 450, "current"),
    (28, 930, 550, "normal"),
    (29, 960, 645, "normal"),
    (30, 1030, 720, "pit"),
    (31, 1120, 765, "normal"),
    (32, 1210, 740, "normal"),        # 2. yol ayrımı
    # --- 2. ayrım: SOL (uzun, kalkan şansı) ---
    (33, 1145, 670, "normal"),
    (34, 1090, 585, "normal"),
    (35, 1060, 490, "treasure"),
    (36, 1065, 395, "question"),
    (37, 1105, 305, "normal"),
    (38, 1180, 250, "normal"),
    # --- 2. ayrım: SAĞ (kısa, kırık köprü riski) ---
    (39, 1300, 665, "normal"),
    (40, 1345, 575, "broken_bridge"),
    (41, 1355, 475, "normal"),
    (42, 1320, 375, "normal"),
    # --- Son bölüm ---
    (43, 1270, 275, "normal"),        # 2. birleşme
    (44, 1345, 190, "shortcut"),
    (45, 1445, 140, "current"),
    (46, 1535, 190, "surprise"),
    (47, 1560, 290, "pit"),
    (48, 1535, 390, "normal"),        # kestirme köprünün çıkışı
    (49, 1490, 480, "question"),
    (50, 1500, 580, "mud"),
    (51, 1490, 680, "surprise"),
    (52, 1450, 780, "normal"),
    (53, 1385, 895, "finish"),
]

_LINKS = {
    0: [1], 1: [2], 2: [3], 3: [4], 4: [5],
    5: [6, 15],
    6: [7], 7: [8], 8: [9], 9: [10], 10: [11], 11: [12], 12: [13], 13: [20],
    15: [16], 16: [17], 17: [18], 18: [19], 19: [20],
    20: [21], 21: [22], 22: [23], 23: [24], 24: [25], 25: [26], 26: [27],
    27: [28], 28: [29], 29: [30], 30: [31], 31: [32],
    32: [33, 39],
    33: [34], 34: [35], 35: [36], 36: [37], 37: [38], 38: [43],
    39: [40], 40: [41], 41: [42], 42: [43],
    43: [44], 44: [45], 45: [46], 46: [47], 47: [48], 48: [49], 49: [50],
    50: [51], 51: [52], 52: [53], 53: [],
}

_BRANCHES = {
    5: {"left": 6, "right": 15, "safe": "left",
        "left_risk": "Güvenli · 2 su sorusu karesi",
        "right_risk": "Riskli · kaygan buz ve girdap"},
    32: {"left": 33, "right": 39, "safe": "left",
         "left_risk": "Hazine sandığı · kalkan şansı",
         "right_risk": "Kısa · kırık köprü riski"},
}

# Kestirme köprü: giriş -> önceden belirlenmiş çıkış
SHORTCUTS = {44: 48}

START = 0
FINISH = 53


def build_board():
    nodes = {}
    for nid, x, y, typ in _NODES:
        nodes[nid] = {"id": nid, "x": x, "y": y, "type": typ,
                      "next": list(_LINKS[nid])}
    for nid, br in _BRANCHES.items():
        nodes[nid]["branch"] = dict(br)
    for a, b in SHORTCUTS.items():
        nodes[a]["jump_to"] = b
    # Kol bilgisi (çizimde renklendirme için) ve birleşme noktasına uzaklık
    for nid, br in _BRANCHES.items():
        merge = _merge_point(nodes, br["left"], br["right"])
        br_info = nodes[nid]["branch"]
        br_info["merge"] = merge
        for side in ("left", "right"):
            cur, length = br[side], 1
            while cur != merge:
                nodes[cur]["arm"] = side
                nodes[cur]["arm_of"] = nid
                cur = nodes[cur]["next"][0]
                length += 1
            br_info[side + "_len"] = length  # birleşme karesine kadar adım
    dist = _dist_to_finish(nodes)
    for nid in nodes:
        nodes[nid]["dist"] = dist[nid]
    return nodes


def _merge_point(nodes, a, b):
    seen = set()
    cur = a
    while True:
        seen.add(cur)
        if not nodes[cur]["next"]:
            break
        cur = nodes[cur]["next"][0]
    cur = b
    while cur not in seen:
        cur = nodes[cur]["next"][0]
    return cur


def _dist_to_finish(nodes):
    dist = {}

    def d(n):
        if n in dist:
            return dist[n]
        if nodes[n]["type"] == "finish":
            dist[n] = 0
        else:
            dist[n] = 1 + min(d(m) for m in nodes[n]["next"])
        return dist[n]

    for n in nodes:
        d(n)
    return dist


def validate_board(nodes):
    """Haritada boşa çıkan bağlantı, döngü veya bitişe ulaşmayan kol yok mu?"""
    errors = []
    for n in nodes.values():
        for m in n["next"]:
            if m not in nodes:
                errors.append(f"{n['id']} -> {m} yok")
        if n["type"] != "finish" and not n["next"]:
            errors.append(f"{n['id']} çıkmaz")
        if len(n["next"]) > 2:
            errors.append(f"{n['id']} 2'den fazla bağlantı")
        if len(n["next"]) == 2 and "branch" not in n:
            errors.append(f"{n['id']} ayrım bilgisi yok")
    # döngü kontrolü (DFS)
    state = {}

    def visit(n):
        state[n] = 1
        for m in nodes[n]["next"]:
            if state.get(m) == 1:
                errors.append(f"döngü {n}->{m}")
            elif m not in state:
                visit(m)
        state[n] = 2

    visit(START)
    unreachable = [n for n in nodes if n not in state]
    if unreachable:
        errors.append(f"ulaşılamayan kareler {unreachable}")
    return errors


BOARD = build_board()
