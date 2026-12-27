# -*- coding: utf-8 -*-
"""테란 빌드 코치 오버레이 (스타크래프트 2, AI전 연습용)

스타2가 켜져 있을 때 스스로 여는 로컬 주소(localhost:6119)에서 게임 시간만 읽는다.
게임에 키를 입력하거나 메모리를 읽지 않는다. 파이썬 기본 라이브러리만 사용.
"""
import base64
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import wave
import webbrowser
from xml.sax.saxutils import escape

WIN = sys.platform == "win32"
URL = os.environ.get("SC2_URL", "http://127.0.0.1:6119")
HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(HERE, "settings.json")

BUILDS = os.path.join(HERE, "builds")
VOICES = os.path.join(HERE, "voice")
VOICE_MAKER = ("https://colab.research.google.com/github/haein1011/"
               "Starcraft2-build-coach/blob/main/voice_maker.ipynb")
MAKER = "https://claude.ai/artifact/3WZK96GwrxtLzNrE8eaZ6u"

RACES = ("프로토스", "저그", "테란")
RACE_CODE = {"prot": "프로토스", "zerg": "저그", "terr": "테란"}

# 빌드는 builds 폴더의 txt 파일. 한 줄에 "인구수 시간 할일" (인구수는 없어도 됨)
LINE = re.compile(r"^\s*(?:(\d{1,3})\s+)?(\d{1,2}):([0-5]\d)\??\s+(.+?)\s*$")


def parse_build(text):
    """글 -> (이름, [(초, 할 일, 인구수)], 상대 종족, 조합, [(초, 팁)])"""
    name, steps, vs, combo, tips = "", [], "", "", []
    for line in text.lstrip("\ufeff").splitlines():
        m = re.match(r"^\s*이름\s*:\s*(.+?)\s*$", line)
        if m:
            name = m.group(1)
            continue
        m = re.match(r"^\s*상대\s*:\s*(.+?)\s*$", line)
        if m:
            vs = m.group(1) if m.group(1) in RACES else ""
            continue
        m = re.match(r"^\s*조합\s*:\s*(.+?)\s*$", line)
        if m:
            combo = m.group(1)[:60]
            continue
        m = re.match(r"^\s*팁\s*(?:(\d{1,2}):([0-5]\d))?\s*:?\s+(.+?)\s*$", line)
        if m:
            tips.append((int(m.group(1) or 0) * 60 + int(m.group(2) or 0), m.group(3)[:80]))
            continue
        m = LINE.match(line)
        if m:
            steps.append((int(m.group(2)) * 60 + int(m.group(3)), m.group(4)[:40], m.group(1) or ""))
    steps.sort(key=lambda x: x[0])
    tips.sort(key=lambda x: x[0])
    return name[:40], steps, vs, combo, tips


def list_builds():
    try:
        return sorted(f[:-4] for f in os.listdir(BUILDS) if f.lower().endswith(".txt"))
    except OSError:
        return []


def read_build(name):
    """빌드 이름 -> (단계들, 상대 종족, 조합, 팁들)"""
    try:
        with open(os.path.join(BUILDS, name + ".txt"), encoding="utf-8") as f:
            return parse_build(f.read())[1:]
    except (OSError, UnicodeDecodeError):
        return [], "", "", []


def add_build(text):
    """복사한 글을 빌드 파일로 저장하고 파일 이름을 돌려준다. 빌드가 아니면 None"""
    name, steps, vs, combo, tips = parse_build(text)
    if len(steps) < 3:
        return None
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", name).strip(" .") or "새 빌드"
    os.makedirs(BUILDS, exist_ok=True)
    have, out, n = set(list_builds()), base, 2
    while out in have:
        out, n = "%s %d" % (base, n), n + 1
    with open(os.path.join(BUILDS, out + ".txt"), "w", encoding="utf-8") as f:
        f.write("이름: %s\n" % out)
        if vs:
            f.write("상대: %s\n" % vs)
        if combo:
            f.write("조합: %s\n" % combo)
        for t, tip in tips:
            f.write("팁 %s %s\n" % (fmt(t), tip))
        for t, what, sup in steps:
            f.write("%s%s %s\n" % (sup + " " if sup else "", fmt(t), what))
    return out


# 반복 알림: (이름, 첫 시각, 간격, 음성). 겹치면 앞에 있는 것부터 말함
REPEATS = [
    ("지게로봇", 117, 64, "지게로봇 떨어뜨릴 시간이에요!"),
    ("보급고", 60, 40, "인구수 안 막히게, 보급고 챙겨요!"),
    ("병력 생산", 225, 45, "병영이 심심하대요. 병력 뽑아 주세요!"),
    ("건설로봇", 12, 25, "건설로봇, 계속 뽑고 있죠?"),
]
DEFAULTS = {"v": 3, "build": "해병 의료선 기본", "vs": "자동",
            "by": {"프로토스": "토스전 지뢰 드랍", "저그": "저그전 트리플 밴시", "테란": "테란전 투가스"},
            "lines": 12, "pace": 1.0,
            "sound": "cute", "say_rep": False, "tips": True, "alpha": 70, "x": 40, "y": 160,
            "rep": {r[0]: True for r in REPEATS}}


def load_conf():
    c = json.loads(json.dumps(DEFAULTS))
    try:
        with open(CONF, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("v") != 3:            # 예전 설정은 창 위치만 이어받음
            d = {k: d[k] for k in ("x", "y") if k in d}
        c["rep"].update(d.pop("rep", {}))
        c["by"].update(d.pop("by", {}))
        c.update(d)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return c


def fmt(s):
    s = max(0, int(s))
    return "%d:%02d" % (s // 60, s % 60)


def scaled(steps, conf):
    return [(round(s * conf["pace"]), a, b) for s, a, b in steps]


def judge(game, ui):
    """스타2 응답 -> off / menu / human / play"""
    if game is None or ui is None:
        return "off"
    players = game.get("players") or []
    if ui.get("activeScreens") or not players or game.get("isReplay"):
        return "menu"
    if any(p.get("result") not in (None, "", "Undecided") for p in players):
        return "menu"
    if sum(p.get("type") != "computer" for p in players) > 1:
        return "human"
    return "play"


def enemy_race(game):
    """상대 컴퓨터가 하나일 때 그 종족. 무작위거나 모르면 빈 문자열"""
    foes = [p for p in (game or {}).get("players") or [] if p.get("type") == "computer"]
    return RACE_CODE.get(str(foes[0].get("race", ""))[:4].lower(), "") if len(foes) == 1 else ""


class Scheduler:
    """게임 시간을 넣으면 지금 말할 문장을 돌려준다."""

    def __init__(self):
        self.reset()

    def reset(self, at=-1.0):
        self.last, self.quiet, self.due = at, -9.0, set()

    def step(self, t, conf, steps):
        if t < self.last - 1:          # 새 게임
            self.reset()
        elif t - self.last > 15 and t > 15:  # 게임 중간에 켰을 때 지난 것은 건너뜀
            self.reset(t)
        for i, (_, first, gap, _say) in enumerate(REPEATS):
            def n(x):
                return -1 if x < first else int((x - first) // gap)
            if n(t) > n(self.last):
                self.due.add(i)
        hit = [s for s in steps if self.last < s[0] <= t]
        self.last = max(self.last, t)
        if hit:
            self.quiet = t
            return ", ".join(s[1] for s in hit[-3:]) + "!", True, [s[1] for s in hit[-3:]]
        if t - self.quiet > 3 and not any(0 < s[0] - t < 3 for s in steps):
            for i in sorted(self.due):
                self.due.discard(i)
                if conf["rep"].get(REPEATS[i][0]):
                    self.quiet = t
                    return REPEATS[i][3], False, ["반복 " + REPEATS[i][0]]
        return None


class Clock(threading.Thread):
    """0.4초마다 게임 상태를 읽는다."""

    def __init__(self):
        super().__init__(daemon=True)
        self.state, self.t, self.at, self.moving = "off", 0.0, time.monotonic(), False
        self.race = ""
        self.lock = threading.Lock()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(self, path):
        try:
            with self.opener.open(URL + path, timeout=1.5) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None

    def run(self):
        while True:
            game = self.get("/game")
            ui = self.get("/ui") if game is not None else None
            st = judge(game, ui)
            try:
                t = float((game or {}).get("displayTime") or 0)
            except (TypeError, ValueError):
                t = 0.0
            with self.lock:
                now = time.monotonic()
                if t != self.t:
                    self.t, self.at, self.moving = t, now, True
                elif now - self.at > 1.6:   # 시간이 멈춤 = 일시정지
                    self.moving = False
                self.state = st
                if st == "play":
                    self.race = enemy_race(game)
            time.sleep(0.4 if st != "off" else 2)

    def read(self):
        with self.lock:
            extra = min(1.0, time.monotonic() - self.at) if self.moving else 0
            return self.state, self.t + extra


VOICE_PS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'ko*' } | Select-Object -First 1
if (-not $v) { [Console]::Out.WriteLine('NO'); exit }
$s.SelectVoice($v.VoiceInfo.Name); $s.Rate = 1
[Console]::Out.WriteLine('OK')
while ($null -ne ($l = [Console]::In.ReadLine())) {
  if ($l.StartsWith('!')) { $s.SpeakAsyncCancelAll(); $l = $l.Substring(1) }
  if ($l) {
    $x = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($l))
    try { [void]$s.SpeakSsmlAsync($x) } catch { [void]$s.SpeakAsync(($x -replace '<[^>]+>', '')) }
  }
}
"""


def ssml(text, mode):
    """귀여운 목소리는 윈도우 한국어 음성의 음높이를 올려서 만든다."""
    body = escape(text)
    if mode == "cute":
        body = '<prosody pitch="+45%%" rate="+8%%">%s</prosody>' % body
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            'xml:lang="ko-KR">%s</speak>' % body)


def key(text):
    return re.sub(r"\s+", "", text)


class Pack:
    """voice 폴더의 목소리 팩. index.json 에 {"할 일": "파일.wav"} 형식으로 적혀 있다."""

    def __init__(self):
        self.files, self.turn = {}, 0
        self.load()

    def load(self):
        self.files = {}
        try:
            with open(os.path.join(VOICES, "index.json"), encoding="utf-8") as f:
                for k, v in json.load(f).items():
                    path = os.path.join(VOICES, os.path.basename(v))
                    if os.path.isfile(path):
                        self.files[key(k)] = path
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def find(self, names):
        """똑같은 대사가 없으면 그 안에 들어 있는 가장 긴 대사를 쓴다 (화염차 2기씩 -> 화염차)."""
        out = []
        for n in map(key, names):
            # 옮기기, 추가처럼 뜻이 달라지는 말이 빠지면 엉뚱한 대사가 되므로 쓰지 않는다
            k = n if n in self.files else max(
                (f for f in self.files if f in n and not re.search("옮기|추가|늘리|반응로|기술실", n.replace(f, ""))),
                key=len, default=None)
            if k:
                out.append(self.files[k])
        return out

    def play(self, paths):
        """앞에서 말하던 것은 끊고 차례대로 재생한다."""
        self.turn += 1
        threading.Thread(target=self._run, args=(paths, self.turn), daemon=True).start()

    def _run(self, paths, turn):
        import winsound
        for path in paths:
            try:
                with wave.open(path) as w:
                    end = time.monotonic() + w.getnframes() / w.getframerate() + 0.05
                if turn != self.turn:
                    return
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except (OSError, EOFError, RuntimeError, wave.Error, ZeroDivisionError):
                continue
            while time.monotonic() < end:
                if turn != self.turn:
                    return
                time.sleep(0.03)


class Voice:
    def __init__(self):
        self.pack = Pack()
        self.p, self.ok = None, False
        self.started = False

    def prepare(self):
        """말로 알려주기를 골랐을 때만 음성 엔진을 켠다."""
        if WIN and not self.started:
            self.started = True
            threading.Thread(target=self.start, daemon=True).start()

    def start(self):
        try:
            enc = base64.b64encode(VOICE_PS.encode("utf-16-le")).decode()
            self.p = subprocess.Popen(
                ["powershell", "-NoProfile", "-EncodedCommand", enc],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="ascii", errors="replace", creationflags=0x08000000)
            self.ok = "OK" in self.p.stdout.readline()
        except OSError:
            self.ok = False

    def say(self, text, main, names=(), mode="cute"):
        if mode == "cute":
            paths = self.pack.find(names)
            if paths:
                return self.pack.play(paths)
        if mode != "beep" and self.ok:
            try:
                b = base64.b64encode(ssml(text, mode).encode("utf-8")).decode()
                self.p.stdin.write(("!" if main else "") + b + "\n")
                self.p.stdin.flush()
                return
            except (OSError, ValueError):
                self.ok = False
        if WIN:
            import winsound
            threading.Thread(target=winsound.Beep, args=(880 if main else 520, 160), daemon=True).start()

    def close(self):
        if self.p:
            try:
                self.p.stdin.close()
                self.p.terminate()
            except OSError:
                pass


BG, INK, DIM, HOT, DARK = "#0a2023", "#eaf4f1", "#7f9f9b", "#ff6a45", "#1c0a05"
MAXROWS = 16
SOON = 20         # 몇 초 안에 할 일을 주황 글자로 보일지
KEEP = 12         # 시간이 지난 뒤 몇 초 동안 칠해 둘지
FLASH = 3         # 차례가 되면 몇 초 동안 깜빡일지


def rows_for(t, steps, playing, blink, lines):
    """화면에 그릴 줄: (인구수, 시간, 할 일, 글자색, 바탕색). 지금 할 일이 여러 개면 모두 칠한다."""
    first = 0
    if playing:
        first = next((i for i, s in enumerate(steps) if s[0] > t - KEEP), len(steps))
    top = max(0, min(first - 2, len(steps) - lines))
    out = []
    for at, name, sup in steps[top:top + lines]:
        fg, bg = INK, BG
        if playing:
            if at <= t - KEEP:
                fg = DIM
            elif at <= t:
                fg, bg = (HOT, BG) if t - at < FLASH and not blink else (DARK, HOT)
            elif at <= t + SOON:
                fg = HOT
        out.append((sup, fmt(at), name, fg, bg))
    return out


class App:
    def __init__(self):
        self.conf, self.clock, self.voice, self.sch = load_conf(), Clock(), Voice(), Scheduler()
        self.root = r = tk.Tk()
        r.title("테란 빌드 코치")
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.attributes("-alpha", self.opacity())
        r.configure(bg=BG)
        x = min(max(0, int(self.conf["x"])), r.winfo_screenwidth() - 120)
        y = min(max(0, int(self.conf["y"])), r.winfo_screenheight() - 80)
        r.geometry("+%d+%d" % (x, y))
        font = "Malgun Gothic" if WIN else "Noto Sans CJK KR"
        box = tk.Frame(r, bg=BG, padx=8, pady=8)
        box.pack()
        self.head = tk.Label(box, bg=BG, fg=INK, font=(font, 13, "bold"), anchor="w", padx=8)
        self.head.pack(fill="x", pady=(0, 4))
        tabs = tk.Frame(box, bg=BG)
        tabs.pack(fill="x", pady=(0, 4))
        self.tabs = {}
        for v in ("자동",) + RACES:
            w = tk.Label(tabs, text=v, bg=BG, fg=DIM, font=(font, 12, "bold"), padx=8, pady=3, cursor="hand2")
            w.pack(side="left")
            w.bind("<ButtonRelease-1>", lambda e, v=v: self.pick(v, e))
            self.tabs[v] = w
        self.race = ""
        self.rows = []
        for _ in range(MAXROWS):
            f = tk.Frame(box, bg=BG)
            a = tk.Label(f, bg=BG, font=(font, 13, "bold"), width=3, anchor="e", padx=6, pady=0)
            b = tk.Label(f, bg=BG, font=(font, 13, "bold"), width=5, anchor="w", padx=6, pady=0)
            c = tk.Label(f, bg=BG, font=(font, 13, "bold"), width=21, anchor="w", pady=0)
            for w in (a, b, c):
                w.pack(side="left", fill="y")
            self.rows.append((f, a, b, c))
        self.nrows = 0
        self.note, self.note_until = "", 0
        self.load_build()
        self.foot = tk.Frame(box, bg=BG)
        self.foot.pack(side="bottom", fill="x", pady=(6, 0))
        self.info = tk.Frame(box, bg=BG)
        self.l_combo = tk.Label(self.info, bg=BG, fg=INK, font=(font, 11, "bold"), anchor="w", justify="left", padx=8)
        self.l_combo.pack(fill="x")
        self.l_tip = tk.Label(self.info, bg=BG, fg="#f3dc8c", font=(font, 11, "bold"), anchor="nw", justify="left",
                              padx=8, height=2)
        self.l_tip.pack(fill="x")
        self.info_on = False
        self.chips = {}
        for name in ("건설로봇", "보급고", "지게로봇", "병력 생산"):
            w = tk.Label(self.foot, text=name, bg=BG, fg=DIM, font=(font, 11, "bold"), padx=8, pady=2)
            w.pack(side="left")
            self.chips[name] = w
        self.rep_name, self.rep_until = "", 0
        self.through = None
        self.shown = True
        self.make_menu()
        self.load_build()
        r.bind_all("<Button-1>", self.grab)
        r.bind_all("<B1-Motion>", self.drag)
        r.bind_all("<ButtonRelease-1>", lambda e: self.save())
        r.bind_all("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        r.update_idletasks()
        if self.conf["sound"] in ("cute", "voice"):
            self.voice.prepare()
        self.clock.start()
        self.tick()

    # ----- 메뉴와 설정 -----
    def make_menu(self):
        m = self.menu = tk.Menu(self.root, tearoff=0)
        self.v_build = tk.StringVar(value=self.conf["build"])
        self.v_lines = tk.IntVar(value=self.conf["lines"])
        self.v_alpha = tk.IntVar(value=self.conf["alpha"])
        self.v_tips = tk.BooleanVar(value=self.conf["tips"])
        self.v_sayrep = tk.BooleanVar(value=self.conf["say_rep"])
        self.v_pace = tk.DoubleVar(value=self.conf["pace"])
        self.v_sound = tk.StringVar(value=self.conf["sound"])
        self.v_rep = {k: tk.BooleanVar(value=v) for k, v in self.conf["rep"].items()}
        self.m_build = tk.Menu(m, tearoff=0, postcommand=self.fill_builds)
        self.fill_builds()
        m.add_cascade(label="빌드", menu=self.m_build)
        a = tk.Menu(m, tearoff=0)
        for v in (6, 9, 12, 16):
            a.add_radiobutton(label="%d줄" % v, value=v, variable=self.v_lines, command=self.apply)
        m.add_cascade(label="보이는 줄 수", menu=a)
        b = tk.Menu(m, tearoff=0)
        for name, v in (("기준 시간", 1.0), ("조금 여유 있게", 1.25), ("아주 여유 있게", 1.5)):
            b.add_radiobutton(label=name, value=v, variable=self.v_pace, command=self.apply)
        m.add_cascade(label="속도", menu=b)
        c = tk.Menu(m, tearoff=0)
        for k, v in self.v_rep.items():
            c.add_checkbutton(label=k, variable=v, command=self.apply)
        m.add_cascade(label="아래쪽 반복 알림", menu=c)
        o = tk.Menu(m, tearoff=0)
        for name, v in (("진하게", 100), ("조금 진하게", 85), ("보통", 70), ("연하게", 55), ("아주 연하게", 40)):
            o.add_radiobutton(label=name, value=v, variable=self.v_alpha, command=self.apply)
        m.add_cascade(label="투명도", menu=o)
        m.add_checkbutton(label="조합과 팁 보기", variable=self.v_tips, command=self.apply)
        d = tk.Menu(m, tearoff=0)
        for name, v in (("없음", "none"), ("삐 소리만", "beep"), ("귀여운 목소리", "cute"), ("기본 목소리", "voice")):
            d.add_radiobutton(label=name, value=v, variable=self.v_sound, command=self.apply)
        d.add_separator()
        d.add_checkbutton(label="반복 알림도 말하기", variable=self.v_sayrep, command=self.apply)
        d.add_command(label="들어보기", command=self.try_voice)
        d.add_command(label="AI 목소리 팩 만들기 (웹페이지 열기)", command=lambda: webbrowser.open(VOICE_MAKER))
        m.add_cascade(label="소리", menu=d)
        if WIN:
            m.add_command(label="지난 랭겜 분석 보기", command=lambda: os.startfile(os.path.join(HERE, "analyze.bat")))
        m.add_separator()
        m.add_command(label="종료", command=self.quit)

    def fill_builds(self):
        m = self.m_build
        m.delete(0, "end")
        for name in list_builds():
            m.add_radiobutton(label=name, value=name, variable=self.v_build, command=self.apply)
        m.add_separator()
        m.add_command(label="유튜브 영상으로 만들기 (웹페이지 열기)", command=lambda: webbrowser.open(MAKER))
        m.add_command(label="복사한 빌드 추가", command=self.paste_build)
        if WIN:
            m.add_command(label="빌드 폴더 열기", command=lambda: os.startfile(BUILDS))

    def pick(self, vs, e=None):
        """상대 종족 버튼. 끌어서 옮긴 것이면 무시한다."""
        if e and hasattr(self, "from_") and abs(e.x_root - self.from_[0]) + abs(e.y_root - self.from_[1]) > 6:
            return
        self.conf["vs"] = vs
        self.load_build()
        self.sch.reset()
        self.save()

    def load_build(self):
        """상대 종족에 맞는 빌드를 읽는다. vs 가 비어 있으면 직접 고른 빌드 그대로 쓴다."""
        c = self.conf
        race = self.race if c["vs"] == "자동" else c["vs"]
        name = c["by"].get(race, "") if race else c["build"]
        for name in [name, c["build"]] + list_builds():
            self.steps, _vs, self.combo, self.tips = read_build(name)
            if self.steps:
                break
        self.now_build = name if self.steps else ""
        if hasattr(self, "v_build"):
            self.v_build.set(self.now_build)

    def try_voice(self):
        self.voice.pack.load()
        if self.conf["sound"] == "cute" and not self.voice.pack.files:
            self.tell("목소리 팩이 없어서 기본 음성이에요")
        self.voice.say("보급고 지을 시간이에요!", True, ["보급고"], self.conf["sound"])

    def tell(self, text):
        self.note, self.note_until = text, time.monotonic() + 5

    def paste_build(self):
        try:
            name = add_build(self.root.clipboard_get())
        except tk.TclError:
            name = None
        except OSError:
            return self.tell("파일을 저장하지 못했어요")
        if not name:
            return self.tell("복사한 글에서 빌드를 못 찾았어요")
        self.v_build.set(name)
        self.apply()
        self.tell("추가했어요")

    def opacity(self):
        try:
            return min(99, max(30, int(self.conf["alpha"]))) / 100   # 100이면 창이 새로 만들어져 클릭 통과가 풀릴 수 있음
        except (TypeError, ValueError):
            return 0.7

    def apply(self):
        self.conf.update(lines=self.v_lines.get(), say_rep=self.v_sayrep.get(), tips=self.v_tips.get(), alpha=self.v_alpha.get(),
                         pace=self.v_pace.get(), sound=self.v_sound.get(),
                         rep={k: v.get() for k, v in self.v_rep.items()})
        if self.conf["sound"] in ("cute", "voice"):
            self.voice.prepare()
        self.root.attributes("-alpha", self.opacity())
        name = self.v_build.get()
        if name != self.now_build:
            vs = read_build(name)[1]
            self.conf["vs"] = vs
            if vs:
                self.conf["by"][vs] = name
            else:
                self.conf["build"] = name
        self.load_build()
        self.sch.reset()
        self.save()

    def save(self):
        self.conf["x"], self.conf["y"] = self.root.winfo_x(), self.root.winfo_y()
        try:
            with open(CONF, "w", encoding="utf-8") as f:
                json.dump(self.conf, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    def quit(self):
        self.save()
        self.voice.close()
        self.root.destroy()

    def grab(self, e):
        self.from_ = (e.x_root, e.y_root)
        self.off = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def drag(self, e):
        if hasattr(self, "off"):
            self.root.geometry("+%d+%d" % (e.x_root - self.off[0], e.y_root - self.off[1]))

    # ----- 창 상태 -----
    def click_through(self, on):
        """게임 중에는 마우스가 오버레이를 통과해서 게임이 클릭되게 한다."""
        if self.through == on:
            return
        self.through = on
        if not WIN:
            self.root.attributes("-alpha", self.opacity())
            return
        u = ctypes.windll.user32
        u.GetParent.restype = ctypes.c_void_p
        u.GetParent.argtypes = [ctypes.c_void_p]
        u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
        h = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        # LAYERED | NOACTIVATE | TOOLWINDOW, 게임 중에는 TRANSPARENT 추가
        st = u.GetWindowLongW(h, -20) | 0x80000 | 0x8000000 | 0x80
        st = st | 0x20 if on else st & ~0x20
        u.SetWindowLongW(h, -20, ctypes.c_long(st).value)
        self.root.attributes("-alpha", self.opacity())   # 창 속성을 바꾼 뒤 다시 적용

    def show(self, on):
        if on != self.shown:
            self.shown = on
            if on:
                self.root.deiconify()
                self.root.attributes("-topmost", True)
                self.through = None
            else:
                self.root.withdraw()

    @staticmethod
    def put(w, **kw):
        kw = {k: v for k, v in kw.items() if str(w.cget(k)) != str(v)}
        if kw:
            w.config(**kw)

    def paint(self, head, rows, chip):
        self.put(self.head, text=head[:26])
        if len(rows) != self.nrows:
            for i, (f, *_x) in enumerate(self.rows):
                f.pack_forget()
                if i < len(rows):
                    f.pack(fill="x")
            self.nrows = len(rows)
        for (f, *labels), (a, b, c, fg, bg) in zip(self.rows, rows):
            self.put(f, bg=bg)
            for w, text in zip(labels, (a, b, c)):
                self.put(w, text=text, fg=fg, bg=bg)
        for name, w in self.chips.items():
            on = name == chip
            self.put(w, fg=DARK if on else DIM, bg=HOT if on else BG)

    def show_info(self, t):
        """아래쪽에 유닛 조합과 지금 시간에 맞는 팁을 보여준다."""
        on = bool(self.conf["tips"] and (self.combo or self.tips))
        if on != self.info_on:
            self.info_on = on
            if on:
                self.info.pack(side="bottom", fill="x", pady=(6, 0), before=self.foot)
            else:
                self.info.pack_forget()
        if on:
            w = max(200, self.head.winfo_width() - 20)
            tip = [x for at, x in self.tips if at * self.conf["pace"] <= t] or [x for _, x in self.tips[:1]]
            self.put(self.l_combo, text="조합  " + self.combo if self.combo else "", wraplength=w)
            self.put(self.l_tip, text="TIP  " + tip[-1] if tip else "", wraplength=w)

    def tick(self):
        try:
            self.update()
        finally:
            self.root.after(150, self.tick)

    def update(self):
        st, t = self.clock.read()
        self.show(st != "human")
        self.click_through(st == "play")
        if st == "play" and self.clock.race and self.clock.race != self.race:
            self.race = self.clock.race
            if self.conf["vs"] == "자동":
                self.load_build()
        for v, w in self.tabs.items():
            on = v == self.conf["vs"]
            hint = self.conf["vs"] == "자동" and v == self.race
            self.put(w, fg=DARK if on else INK if hint else DIM, bg=HOT if on else BG)
        S, lines = scaled(self.steps, self.conf), min(MAXROWS, self.conf["lines"])
        self.show_info(t if st == "play" else 0)
        blink = int(time.monotonic() / 0.35) % 2 == 0
        if st != "play":
            self.sch.reset()
            self.rep_until = 0
            head = "스타2를 켜주세요" if st == "off" else "준비 완료, " + self.now_build
            if time.monotonic() < self.note_until:
                head = self.note
            elif not S:
                head = "builds 폴더에 빌드가 없어요"
            self.paint(head, rows_for(0, S, False, blink, lines), "")
            return
        out = self.sch.step(t, self.conf, S)
        if out:
            if self.conf["sound"] != "none" and (out[1] or self.conf["say_rep"]):
                self.voice.say(*out, mode=self.conf["sound"])
            if not out[1]:
                self.rep_name = next(x[0] for x in REPEATS if x[3] == out[0])
                self.rep_until = time.monotonic() + 3.5
        chip = self.rep_name if time.monotonic() < self.rep_until and blink else ""
        self.paint("%s   %s" % (fmt(t), self.now_build), rows_for(t, S, True, blink, lines), chip)


if __name__ == "__main__":
    if WIN:
        # 두 번 켜지는 것 방지
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW(None, False, "TerranBuildCoach")
        if ctypes.get_last_error() == 183:
            sys.exit()
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    App().root.mainloop()
