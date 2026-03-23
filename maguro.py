#!/usr/bin/env python3
"""マグロ育成ゲーム - Terminal Tuna Growing Game"""

import time
import random
import os
import sqlite3
from datetime import datetime

DB_PATH    = os.path.join(os.path.dirname(os.path.abspath(__file__)), "maguro.db")
TURNS_MAX  = 100

# ANSI
RESET   = '\033[0m'
BOLD    = '\033[1m'
GRAY    = '\033[90m'
CYAN    = '\033[96m'
BLUE    = '\033[94m'
GREEN   = '\033[92m'
YELLOW  = '\033[93m'
MAGENTA = '\033[95m'
RED     = '\033[91m'
WHITE   = '\033[97m'

def col(text, *codes):
    return ''.join(codes) + str(text) + RESET

def clear():
    print('\033[2J\033[H', end='', flush=True)

def terminal_width():
    try:
        return os.get_terminal_size().columns
    except Exception:
        return 80


# ─────────────────────────────────────────────
#  アクションの効果（バランス設計）
#
#  えさ    : 脂質+8         体力-8
#  運動    : 筋肉+12  脂質-8  体力-12
#  休む    : 体力+30
#  マッサージ: 霜降り+18       体力-2
#  泳ぐ    : 筋肉+6   脂質-3  体力+8
#
#  最低でも68回えさが必要（ステージ進行）
#  えさだけだと体力が尽き、筋肉・霜降りが伸びない
#  運動/マッサージも適切な休憩なしに続けられない
# ─────────────────────────────────────────────


# ─── DB ─────────────────────────────────────
def db_connect():
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS save (
            id         INTEGER PRIMARY KEY,
            name       TEXT,
            stage_idx  INTEGER,
            fed        INTEGER,
            total      INTEGER,
            turns_left INTEGER,
            fat        INTEGER,
            muscle     INTEGER,
            health     INTEGER,
            marbling   INTEGER
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS ranking (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            tuna_name    TEXT,
            species      TEXT,
            weight_kg    INTEGER,
            score        INTEGER,
            marbling     INTEGER,
            fat          INTEGER,
            muscle       INTEGER,
            health       INTEGER,
            finished     INTEGER,
            completed_at TEXT
        )
    """)
    con.commit()
    return con

def db_save(tuna):
    con = db_connect()
    con.execute("DELETE FROM save")
    con.execute(
        "INSERT INTO save VALUES (1,?,?,?,?,?,?,?,?,?)",
        (tuna.name, tuna.stage_idx, tuna.fed, tuna.total, tuna.turns_left,
         tuna.fat, tuna.muscle, tuna.health, tuna.marbling),
    )
    con.commit(); con.close()

def db_load():
    con = db_connect()
    try:
        row = con.execute(
            "SELECT name,stage_idx,fed,total,turns_left,fat,muscle,health,marbling FROM save WHERE id=1"
        ).fetchone()
    except sqlite3.OperationalError:
        row = None
    con.close()
    return row

def db_delete_save():
    con = db_connect()
    con.execute("DELETE FROM save")
    con.commit(); con.close()

def db_add_ranking(tuna, species_name, weight, score, finished):
    con = db_connect()
    con.execute(
        """INSERT INTO ranking
           (tuna_name,species,weight_kg,score,marbling,fat,muscle,health,finished,completed_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (tuna.name, species_name, weight, score,
         tuna.marbling, tuna.fat, tuna.muscle, tuna.health,
         int(finished), datetime.now().strftime("%Y-%m-%d %H:%M")),
    )
    con.commit(); con.close()

def db_get_ranking(limit=10):
    con = db_connect()
    rows = con.execute(
        """SELECT tuna_name,species,weight_kg,score,marbling,finished,completed_at
           FROM ranking ORDER BY score DESC LIMIT ?""",
        (limit,)
    ).fetchall()
    con.close()
    return rows


# ─── ステージ定義 ────────────────────────────
STAGES = [
    {"name":"骨マグロ",   "color":GRAY,    "need":5,
     "art":[r"   .- .- .- .- .- .-.", r"  >=|=|=|=|=|=|=|=°>", r"   '- '- '- '- '- '-'"],
     "fish_r":">=|=|=°>",    "fish_l":"<°=|=|=<",
     "msg":"ガリガリの骨だけマグロ。えさをあげて育てよう！"},
    {"name":"ちびマグロ", "color":CYAN,    "need":8,
     "art":[r"        .*.", r"     ><(°>   ", r"        `*'"],
     "fish_r":"><(°>",        "fish_l":"<°)><",
     "msg":"小さいけどかわいい！もっとえさをあげよう。"},
    {"name":"こマグロ",   "color":CYAN,    "need":12,
     "art":[r"       /^\   ", r"    ><((°>   ", r"       \v/   "],
     "fish_r":"><((°>",       "fish_l":"<°))><",
     "msg":"だいぶマグロっぽくなってきた！"},
    {"name":"マグロ",     "color":BLUE,    "need":18,
     "art":[r"      /^^^\  ", r"   ><(((|°>  ", r"      \vvv/  "],
     "fish_r":"><(((|°>",     "fish_l":"<°|(((><",
     "msg":"立派なマグロだ！まだまだ育てられるよ！"},
    {"name":"大マグロ",   "color":BLUE,    "need":25,
     "art":[r"     /~~~~~\ ", r"  ><((((( °>  ~", r"     \~~~~~/ ~~~"],
     "fish_r":"><((((( °>",   "fish_l":"<° ((((<",
     "msg":"でっか！完全体まであと少し！"},
    {"name":"完成マグロ", "color":MAGENTA, "need":None,
     "art":[r"     /=========\  ", r"  ><(((((((((( °>  ", r"     \=========/ ~~~"],
     "fish_r":"><((((((((((°>",  "fish_l":"<°((((((((((<",
     "msg":"完成！どんなマグロに育ったかな？"},
]

# ─── 種類定義 ────────────────────────────────
#
#  判定は上から順に最初にマッチしたもの
#
#  幻の本マグロ  : 筋肉↑↑ 霜降り↑↑ 体力↑   運動+マッサージ+休憩の最適解
#  大間の本マグロ: 脂質↑↑ 霜降り↑↑          えさ+マッサージ重視
#  ミナミマグロ  : 脂質↑  霜降り↑            えさ+マッサージ少し
#  メバチマグロ  : 筋肉↑  脂質↓  霜降り↑    運動+マッサージバランス
#  キハダマグロ  : 筋肉↑  脂質↓↓            運動重視
#  ビンナガマグロ: 筋肉↑  脂質極小           運動のみ
#  やせマグロ    : 脂質極小                   えさ不足
#  ふつうのマグロ: その他
#
SPECIES = [
    {"name":"幻の本マグロ",   "color":MAGENTA, "multiplier":3.0,
     "cond": lambda f,mu,h,ma: mu>=75 and ma>=80 and h>=60,
     "desc":"超レア！筋肉・霜降り・体力が完璧な伝説のマグロ！"},
    {"name":"大間の本マグロ", "color":RED,     "multiplier":2.5,
     "cond": lambda f,mu,h,ma: f>=80 and ma>=65,
     "desc":"最高級ブランド！脂と霜降りが絶品！"},
    {"name":"ミナミマグロ",   "color":MAGENTA, "multiplier":2.0,
     "cond": lambda f,mu,h,ma: f>=60 and ma>=45,
     "desc":"南の高級マグロ！豊かな脂と霜降りが自慢！"},
    {"name":"メバチマグロ",   "color":BLUE,    "multiplier":1.5,
     "cond": lambda f,mu,h,ma: mu>=50 and f<80 and ma>=30,
     "desc":"バランス抜群！運動と霜降りで差がつく実力派！"},
    {"name":"キハダマグロ",   "color":YELLOW,  "multiplier":1.3,
     "cond": lambda f,mu,h,ma: mu>=60 and f<50,
     "desc":"筋肉質でさっぱり！運動で鍛えたスポーツマン！"},
    {"name":"ビンナガマグロ", "color":CYAN,    "multiplier":1.0,
     "cond": lambda f,mu,h,ma: mu>=50 and f<30,
     "desc":"細身で筋肉質。シーチキンの原料にもなる！"},
    {"name":"やせマグロ",     "color":GRAY,    "multiplier":0.5,
     "cond": lambda f,mu,h,ma: f<20,
     "desc":"えさが足りなかった…次はもっと大切に育てよう。"},
    {"name":"ふつうのマグロ", "color":WHITE,   "multiplier":1.0,
     "cond": lambda f,mu,h,ma: True,
     "desc":"バランスよく育ったマグロ。悪くはない！"},
]

FOODS    = ["イワシ","アジ","サバ","エビ","イカ","サンマ","ニシン","カツオ","クリルえさ"]
EAT_MSGS = ["むしゃむしゃ…","もぐもぐ…","ぱくぱく…","がつがつ…","ごくごく…"]


def clamp(v, lo=0, hi=100):
    return max(lo, min(hi, v))

def stat_bar(val, width=14):
    filled = int(width * val / 100)
    return col("█" * filled, GREEN) + col("░" * (width - filled), GRAY)

def progress_bar(cur, total, width=14):
    filled = int(width * cur / total)
    return "[" + col("█" * filled, GREEN) + "░" * (width - filled) + "]"

def marbling_stars(m):
    n = int(m / 20)
    return col("★" * n, YELLOW) + col("☆" * (5-n), GRAY)

def turns_color(t):
    if t <= 10: return RED + BOLD
    if t <= 25: return YELLOW
    return GREEN

def calc_weight(tuna):
    return max(30, min(600, round(100 + tuna.fat * 2.0 + tuna.muscle * 1.0)))

def determine_species(tuna):
    for sp in SPECIES:
        if sp["cond"](tuna.fat, tuna.muscle, tuna.health, tuna.marbling):
            return sp
    return SPECIES[-1]


# ─── マグロクラス ────────────────────────────
class Tuna:
    def __init__(self, name="マグロ太郎"):
        self.name       = name
        self.stage_idx  = 0
        self.fed        = 0
        self.total      = 0
        self.turns_left = TURNS_MAX
        self.fat        = 20
        self.muscle     = 10
        self.health     = 80
        self.marbling   = 0
        self.messages   = [col("なにをする？", WHITE)]

    @property
    def stage(self): return STAGES[self.stage_idx]

    @property
    def is_complete(self): return self.stage_idx >= len(STAGES) - 1

    def msg(self, *lines): self.messages = list(lines)

    def _apply(self, fat=0, muscle=0, health=0, marbling=0):
        self.fat      = clamp(self.fat      + fat)
        self.muscle   = clamp(self.muscle   + muscle)
        self.health   = clamp(self.health   + health)
        self.marbling = clamp(self.marbling + marbling)

    def _spend_turn(self):
        self.turns_left -= 1

    # ── えさ (+脂質+8 / 体力-8) ──────────────
    def action_feed(self, food=""):
        if self.is_complete:
            self.msg(col("完成済み！", YELLOW)); return False
        if self.health <= 0:
            self.msg(col(f"{self.name}は疲弊して食欲がない！まず休ませよう。", RED)); return False

        food = food.strip() or random.choice(FOODS)
        self._apply(fat=+8, health=-8)
        self._spend_turn()
        self.fed   += 1
        self.total += 1
        db_save(self)
        need = self.stage["need"]
        eat  = random.choice(EAT_MSGS)
        if self.fed >= need:
            self.msg(col(f"{self.name}に{food}をあげた！", GREEN), col(eat, CYAN))
            return True  # 進化
        remaining = need - self.fed
        self.msg(
            col(f"{self.name}に{food}をあげた！  脂質↑ 体力↓", GREEN),
            col(eat, CYAN),
            f"成長: {progress_bar(self.fed,need)} ({self.fed}/{need})  あと{remaining}回",
        )
        return False

    # ── 運動 (+筋肉+12 / 脂質-8 / 体力-12) ──
    def action_exercise(self):
        if self.is_complete:
            self.msg(col("完成済み！", YELLOW)); return
        if self.health <= 15:
            self.msg(col(f"{self.name}は疲れすぎて動けない！まず休ませよう。", RED)); return
        self._apply(muscle=+12, fat=-8, health=-12)
        self._spend_turn()
        db_save(self)
        self.msg(
            col(f"{self.name}を運動させた！  筋肉↑ 脂質↓ 体力↓", GREEN),
            col(random.choice(["ぴちぴち！","すいすい！","びゅんびゅん！"]), CYAN),
            col("※体力が低いと運動できなくなるよ！", GRAY),
        )

    # ── 休む (+体力+30) ──────────────────────
    def action_rest(self):
        if self.health >= 100:
            self.msg(col(f"{self.name}の体力は満タンだ！もう休まなくていいよ。", YELLOW))
            return
        self._apply(health=+30)
        self._spend_turn()
        db_save(self)
        self.msg(
            col(f"{self.name}をゆっくり休ませた。  体力↑↑", GREEN),
            col(random.choice(["すやすや…zZZ","ぐっすり…","ぐーぐー…"]), CYAN),
        )

    # ── マッサージ (+霜降り+18 / 体力-2) ─────
    def action_massage(self):
        if self.is_complete:
            self.msg(col("完成済み！", YELLOW)); return
        self._apply(marbling=+18, health=-2)
        self._spend_turn()
        db_save(self)
        self.msg(
            col(f"{self.name}をマッサージした！  霜降り↑↑ 体力↓", GREEN),
            col(random.choice(["んー…きもちいい","ほぐれる…","さいこう…"]), CYAN),
        )

    def do_evolve(self):
        self.stage_idx += 1
        self.fed = 0
        db_save(self)


# ─── 画面描画 ────────────────────────────────
def draw_screen(tuna):
    clear()
    s  = tuna.stage
    cc = s['color']
    tc = turns_color(tuna.turns_left)

    print(col("  ╔══════════════════════════════════════╗", CYAN + BOLD))
    print(col("  ║      マ グ ロ 育 成 ゲ ー ム        ║", CYAN + BOLD))
    print(col("  ╚══════════════════════════════════════╝", CYAN + BOLD))
    print()

    # ステータスヘッダー
    turns_str = col(f"残り{tuna.turns_left}ターン", tc)
    print(col(f"  名前: {tuna.name}    {s['name']}  (Lv.{tuna.stage_idx}/{len(STAGES)-1})", cc + BOLD) +
          f"    {turns_str}")
    if not tuna.is_complete:
        need = s['need']
        print(f"  成長: {progress_bar(tuna.fed, need)} ({tuna.fed}/{need})   えさ累計: {tuna.total}回")
    else:
        print(col(f"  成長: 完成！    えさ累計: {tuna.total}回", MAGENTA + BOLD))

    # ステータスバー
    print()
    print(f"  脂質  [{stat_bar(tuna.fat)}] {tuna.fat:3d}")
    print(f"  筋肉  [{stat_bar(tuna.muscle)}] {tuna.muscle:3d}")
    print(f"  体力  [{stat_bar(tuna.health)}] {tuna.health:3d}" +
          (col("  ！疲弊中・休ませよう", RED + BOLD) if tuna.health <= 15 else ""))
    print(f"  霜降  [{stat_bar(tuna.marbling)}] {tuna.marbling:3d}  {marbling_stars(tuna.marbling)}")

    # アスキーアート
    print()
    for line in s['art']:
        print(col(f"      {line}", cc))
    print()
    print(col(f"  {s['msg']}", cc))

    # メッセージ欄
    print()
    print(col("  " + "─" * 42, GRAY))
    for m in tuna.messages:
        print(f"  {m}")
    print(col("  " + "─" * 42, GRAY))

    # コマンドメニュー
    print()
    print(col("  ┌─ コマンド（1ターン消費）─────────────────────┐", WHITE))
    print(col("  │  [f]    えさをあげる   脂質+8         体力-8  │", WHITE))
    print(col("  │  [e]    運動させる     筋肉+12  脂質-8 体力-12│", WHITE))
    print(col("  │  [r]    休ませる                      体力+30 │", WHITE))
    print(col("  │  [m]    マッサージ     霜降+18         体力-2 │", WHITE))
    print(col("  │  [sw]   泳がせる       筋肉+6   脂質-3 体力+8 │", WHITE))
    print(col("  │  [rank] ランキング     [n] 名前変更  [q] 終了 │", WHITE))
    print(col("  └──────────────────────────────────────────────┘", WHITE))
    print()
    print(col(f"  [{tuna.name}]> ", CYAN), end='', flush=True)


# ─── 進化アニメーション ──────────────────────
def evolve_animation(tuna):
    s  = tuna.stage
    cc = s['color']
    clear()
    print()
    print(col("  " + "=" * 42, YELLOW))
    print(col("          !!  進 化 し た  !!           ", YELLOW + BOLD))
    print(col("  " + "=" * 42, YELLOW))
    time.sleep(0.6)
    print()
    for line in s['art']:
        time.sleep(0.1)
        print(col(f"      {line}", cc))
    print()
    print(col(f"  >>> 【{s['name']}】に進化！", cc + BOLD))
    print(col(f"  {s['msg']}", cc))
    print()
    input(col("  [Enterキーで続ける] ", GRAY))


# ─── 完成発表 ────────────────────────────────
def completion_screen(tuna, finished=True):
    sp     = determine_species(tuna)
    weight = calc_weight(tuna)
    mult   = sp["multiplier"] * (1.0 if finished else 0.4)
    score  = int(weight * mult) + tuna.marbling * 3
    cc     = sp["color"]

    clear()
    time.sleep(0.2)
    print()
    for _ in range(4):
        print(col("  " + "* " * 21, YELLOW))
        time.sleep(0.12)

    if not finished:
        print()
        print(col("  !!  タイムアップ！  !!", RED + BOLD))
        print(col("  ステージが残っていたけど時間切れ…", RED))
        time.sleep(0.5)

    print()
    print(col("  ╔══════════════════════════════════════╗", cc + BOLD))
    title = "マ グ ロ 完 成 ！" if finished else "タ イ ム ア ッ プ"
    print(col(f"  ║       {title}              ║", cc + BOLD))
    print(col("  ╚══════════════════════════════════════╝", cc + BOLD))
    print()
    for line in tuna.stage["art"]:
        time.sleep(0.1)
        print(col(f"      {line}", cc))
    print()

    print(col(f"  ┌─ 鑑定結果 ─────────────────────────────┐", cc))
    print(col(f"  │  名前    : {tuna.name}", cc))
    print(col(f"  │  種類    : {sp['name']}", cc + BOLD))
    print(col(f"  │  体重    : {weight} kg", cc))
    print(col(f"  │  脂質    : {tuna.fat}   筋肉: {tuna.muscle}   体力: {tuna.health}", cc))
    print(col(f"  │  霜降り度: {marbling_stars(tuna.marbling)}  ({tuna.marbling}/100)", cc))
    mult_label = f"×{sp['multiplier']:.1f}" + ("×0.4(未完成)" if not finished else "")
    print(col(f"  │  スコア  : {score:,} 点  ({mult_label})", cc + BOLD))
    print(col(f"  └────────────────────────────────────────┘", cc))
    print()
    print(col(f"  {sp['desc']}", cc))
    print()

    db_add_ranking(tuna, sp["name"], weight, score, finished)
    db_delete_save()

    input(col("  [Enterキーでランキングへ] ", GRAY))
    show_ranking()
    print()
    input(col("  [Enterキーで終了] ", GRAY))


# ─── ランキング ──────────────────────────────
def show_ranking():
    rows = db_get_ranking()
    clear()
    print()
    print(col("  ╔══════════════════════════════════════╗", YELLOW + BOLD))
    print(col("  ║       マ グ ロ ラ ン キ ン グ        ║", YELLOW + BOLD))
    print(col("  ╚══════════════════════════════════════╝", YELLOW + BOLD))
    print()
    if not rows:
        print(col("  まだランキングデータがありません。", GRAY))
        return

    medals = {0: col("  1位 🥇", YELLOW + BOLD),
              1: col("  2位 🥈", GRAY   + BOLD),
              2: col("  3位 🥉", YELLOW)}
    for i, (name, species, weight, score, marbling, finished, date) in enumerate(rows):
        prefix  = medals.get(i, col(f"  {i+1}位   ", WHITE))
        dnf     = "" if finished else col(" [未完成]", RED)
        print(f"{prefix}  {col(name, WHITE + BOLD)}{dnf}")
        print(col(f"        {species}  {weight}kg  {score:,}点  霜降り:{marbling}  [{date}]", GRAY))
        print()


# ─── 泳がせる ────────────────────────────────
def swim_animation(tuna):
    s       = tuna.stage
    cc      = s['color']
    fish_r  = s['fish_r']
    fish_l  = s['fish_l']
    max_pos = max(0, terminal_width() - max(len(fish_r), len(fish_l)) - 4)

    clear()
    print(col("\n  〜 泳いでいるよ 〜\n", CYAN))

    for i in range(0, max_pos + 1, 2):
        print(f"\r  {' ' * i}{col(fish_r, cc)}", end='', flush=True)
        time.sleep(0.03)
    time.sleep(0.1)
    for i in range(max_pos, -1, -2):
        print(f"\r  {' ' * i}{col(fish_l, cc)}{' ' * (max_pos - i + len(fish_r) + 4)}", end='', flush=True)
        time.sleep(0.03)
    print(f"\r  {col(fish_r, cc)}{' ' * (max_pos + len(fish_r) + 4)}")

    tuna._apply(muscle=+6, fat=-3, health=+8)
    tuna._spend_turn()
    db_save(tuna)
    print(col("\n  きもちよさそう！  筋肉↑ 脂質↓ 体力↑", CYAN))
    time.sleep(1.0)


# ─── タイトル画面 ────────────────────────────
TITLE_ART = col("""
  ╔══════════════════════════════════════╗
  ║      マ グ ロ 育 成 ゲ ー ム        ║
  ╚══════════════════════════════════════╝
""", CYAN + BOLD)

def title_screen():
    clear()
    print(TITLE_ART)
    save = db_load()
    if save:
        name, stage_idx, fed, total, turns_left, fat, muscle, health, marbling = save
        s = STAGES[stage_idx]
        print(col("  ─── セーブデータあり ─────────────────────", YELLOW))
        print(col(f"  名前  : {name}    段階: {s['name']}  (Lv.{stage_idx}/{len(STAGES)-1})", YELLOW))
        print(col(f"  残りターン: {turns_left}   えさ累計: {total}回", YELLOW))
        print(col(f"  脂質:{fat}  筋肉:{muscle}  体力:{health}  霜降:{marbling}", YELLOW))
        print(col("  ──────────────────────────────────────────", YELLOW))
        print()
        print(col("  [c] コンティニュー", WHITE))
        print(col("  [n] 新しくはじめる", WHITE))
        print(col("  [r] ランキングを見る", WHITE))
        print(col("  [q] やめる", WHITE))
        print()
        print(col("  > ", CYAN), end='', flush=True)
        try:
            ch = input().strip().lower()
        except (EOFError, KeyboardInterrupt):
            return None
        if ch == 'q':
            return None
        if ch == 'r':
            show_ranking()
            print()
            input(col("  [Enterキーで戻る] ", GRAY))
            return title_screen()
        if ch == 'n':
            db_delete_save()
            return _new_game()
        # コンティニュー
        tuna = Tuna(name=name)
        tuna.stage_idx  = stage_idx
        tuna.fed        = fed
        tuna.total      = total
        tuna.turns_left = turns_left
        tuna.fat        = fat
        tuna.muscle     = muscle
        tuna.health     = health
        tuna.marbling   = marbling
        tuna.msg(col(f"おかえり！残り{turns_left}ターン。{tuna.name}を育てよう！", GREEN + BOLD))
        return tuna
    return _new_game()

def _new_game():
    clear()
    print(TITLE_ART)
    print(col(f"  全{TURNS_MAX}ターン制。えさだけじゃなく運動・休憩・マッサージも大切！", YELLOW))
    print()
    print(col("  マグロの名前をつけてあげよう！（EnterでマグロTR郎）", GRAY))
    print()
    print(col("  名前> ", YELLOW), end='', flush=True)
    try:
        name = input().strip()
    except (EOFError, KeyboardInterrupt):
        return None
    tuna = Tuna(name=name or "マグロ太郎")
    db_save(tuna)
    tuna.msg(col(f"{tuna.name}の育成スタート！{TURNS_MAX}ターンで最高のマグロを目指せ！", GREEN + BOLD))
    return tuna


# ─── メイン ──────────────────────────────────
def main():
    tuna = title_screen()
    if tuna is None:
        return

    while True:
        # ターン切れチェック
        if tuna.turns_left <= 0:
            completion_screen(tuna, finished=tuna.is_complete)
            break

        draw_screen(tuna)
        try:
            line = input().strip()
        except (EOFError, KeyboardInterrupt):
            print(col(f"\n  またね！{tuna.name}を大切に！\n", CYAN))
            break

        if not line:
            tuna.msg(col("なにをする？", WHITE))
            continue

        parts = line.split(None, 1)
        cmd   = parts[0].lower()
        arg   = parts[1] if len(parts) > 1 else ""

        if cmd in ('q', 'quit', 'exit'):
            clear()
            print(col(f"\n  {tuna.name}を育ててくれてありがとう！またね！\n", CYAN))
            break

        elif cmd in ('f', 'feed', 'えさ'):
            evolved = tuna.action_feed(arg)
            if evolved:
                tuna.do_evolve()
                if tuna.is_complete:
                    completion_screen(tuna, finished=True)
                    break
                evolve_animation(tuna)
                tuna.msg(col(f"【{tuna.stage['name']}】に進化！残り{tuna.turns_left}ターン。", tuna.stage['color'] + BOLD))

        elif cmd in ('e', 'ex', 'exercise', '運動'):
            tuna.action_exercise()

        elif cmd in ('r', 'rest', '休む', 'やすむ'):
            tuna.action_rest()

        elif cmd in ('m', 'massage', 'マッサージ'):
            tuna.action_massage()

        elif cmd in ('sw', 'swim', '泳ぐ', 'およぐ'):
            swim_animation(tuna)
            tuna.msg(col(f"気持ちよさそうに泳いだ！  筋肉↑ 脂質↓ 体力↑  残り{tuna.turns_left}ターン", CYAN))

        elif cmd in ('rank', 'ranking', 'ランキング'):
            show_ranking()
            print()
            input(col("  [Enterキーで戻る] ", GRAY))
            tuna.msg(col("ランキングを確認した！", WHITE))

        elif cmd in ('n', 'name', '名前'):
            if arg:
                old = tuna.name; tuna.name = arg; db_save(tuna)
                tuna.msg(col(f"名前を【{old}】→【{tuna.name}】に変えたよ！", GREEN))
            else:
                draw_screen(tuna)
                print(col("  新しい名前> ", YELLOW), end='', flush=True)
                try:
                    new_name = input().strip()
                    if new_name:
                        old = tuna.name; tuna.name = new_name; db_save(tuna)
                        tuna.msg(col(f"名前を【{old}】→【{tuna.name}】に変えたよ！", GREEN))
                    else:
                        tuna.msg(col("名前は変えなかった。", GRAY))
                except (EOFError, KeyboardInterrupt):
                    tuna.msg(col("名前は変えなかった。", GRAY))
        else:
            tuna.msg(
                col(f"「{line}」は分からない。", GRAY),
                col("  [f]えさ  [e]運動  [r]休む  [m]マッサージ  [sw]泳ぐ  [rank]  [q]終了", WHITE),
            )


if __name__ == '__main__':
    main()
