# -*- coding: utf-8 -*-
"""랭겜 리플레이 분석기

끝난 게임의 리플레이 파일만 읽어서 report.html 을 만든다. 게임 중에는 아무것도 하지 않는다.
  python replay_report.py            최근 래더 1:1 10판
  python replay_report.py 폴더       다른 리플레이 폴더
"""
import glob
import html
import json
import os
import re
import sys
import time
import webbrowser
import my_stats

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "report_cache.json")
OUT = os.path.join(HERE, "report.html")
VERSION = 3          # 분석 방식을 바꾸면 올린다 (예전 기록을 다시 계산)
GAMES = 10
IDLE_UNTIL = 480     # 사령부가 논 시간은 8분까지만 본다 (그 뒤엔 일꾼을 일부러 멈추기도 함)
SCV_TIME = 12        # 건설로봇 생산 시간(초)
MORPH = {"OrbitalCommand": 25, "PlanetaryFortress": 36}
FPS = 22.4           # '매우 빠름' 속도에서 1초당 게임 프레임

WORKERS = {"SCV", "Probe", "Drone"}
RACE = {"Terran": "테란", "Protoss": "프로토스", "Zerg": "저그"}
UPGRADES = {
    "Stimpack": "전투 자극제", "ShieldWall": "전투 방패", "PunisherGrenades": "충격탄",
    "BansheeCloak": "밴시 은폐", "TerranInfantryWeaponsLevel1": "보병 무기 1단계",
    "TerranInfantryArmorsLevel1": "보병 장갑 1단계", "TerranVehicleWeaponsLevel1": "차량 무기 1단계",
}
UNITS = {"SiegeTank": "공성 전차", "Medivac": "의료선", "VikingFighter": "바이킹", "Raven": "밤까마귀",
         "Liberator": "해방선", "Banshee": "밴시", "Marauder": "불곰"}
ENEMY = {   # 보이면 대비해야 하는 것들
    "FusionCore": "융합로", "Battlecruiser": "전투순양함", "Liberator": "해방선", "Banshee": "밴시",
    "PlanetaryFortress": "행성 요새", "SiegeTank": "공성 전차", "DarkShrine": "암흑 성소",
    "DarkTemplar": "암흑 기사", "Stargate": "우주관문", "Colossus": "거신", "HighTemplar": "고위 기사",
    "Carrier": "우주모함", "VoidRay": "공허 포격기", "Spire": "둥지탑", "Mutalisk": "뮤탈리스크",
    "BanelingNest": "맹독충 둥지", "RoachWarren": "바퀴 소굴", "LurkerDenMP": "가시지옥 굴", "Ultralisk": "울트라리스크",
}


def fmt(s):
    return "-" if s is None else "%d:%02d" % (int(s) // 60, int(s) % 60)


def documents():
    """윈도우 문서 폴더 (OneDrive 로 옮겨져 있어도 찾음)"""
    found = []
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders")
        found.append(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
    except (ImportError, OSError):
        pass
    return found + [os.path.join(os.path.expanduser("~"), "Documents")]


def find_replays(root=None):
    roots = [root] if root else [os.path.join(d, "StarCraft II", "Accounts") for d in documents()]
    files = {}
    for r in roots:
        for f in glob.glob(os.path.join(glob.escape(r), "**", "*.SC2Replay"), recursive=True):
            files[os.path.normcase(os.path.abspath(f))] = f
    return sorted(files.values(), key=os.path.getmtime, reverse=True)


def at(series, t):
    """[(초, 값)] 에서 t초 때의 값. 게임이 그 전에 끝났으면 None"""
    if not series or series[-1][0] < t - 8:
        return None
    return min(series, key=lambda x: abs(x[0] - t))[1]


def first_reach(series, value):
    return next((t for t, v in series if v >= value), None)


def townhalls(r, pid):
    """내 사령부마다 언제 일하고 있었는지 뽑는다 (테란만).

    [{"start": 완성된 초, "end": 마지막으로 볼 초, "busy": [(시작, 끝), ...]}, ...]
    busy 는 시간순이고 서로 겹치지 않는다. 건설로봇 생산과 궤도/행성 요새 변신을 일한 시간으로 친다.
    """
    halls, order = {}, []
    last = min(int(r.frames / FPS), IDLE_UNTIL)
    for e in r.tracker_events:
        t = e.frame / FPS
        if e.name in ("UnitBornEvent", "UnitInitEvent") and e.control_pid == pid and e.unit_type_name == "CommandCenter":
            h = {"at": e.location, "start": t if e.name == "UnitBornEvent" else None, "end": last, "busy": [], "moved": False}
            halls[e.unit_id] = h
            order.append(h)
        elif e.name == "UnitDoneEvent" and e.unit_id in halls:
            halls[e.unit_id]["start"] = t
        elif e.name == "UnitDiedEvent" and e.unit_id in halls:
            halls[e.unit_id]["end"] = min(t, last)
        elif e.name == "UnitTypeChangeEvent" and e.unit_id in halls:
            h, n = halls[e.unit_id], e.unit_type_name
            if n.endswith("Flying"):
                h["moved"] = True
            elif n in MORPH and not h.get("morphed"):
                h["morphed"] = True
                h["busy"].append((t - MORPH[n], t))
        elif e.name == "UnitBornEvent" and e.control_pid == pid and e.unit_type_name == "SCV" and t > 1:
            ready = [h for h in order if h["start"] is not None]
            far = lambda h: ((h["at"][0] - e.location[0]) ** 2 + (h["at"][1] - e.location[1]) ** 2) ** 0.5
            near = min(ready, key=far, default=None)
            if near and far(near) > 8:      # 띄워서 옮긴 사령부에서 나온 경우
                near = next((h for h in ready if h["moved"]), None)
            if near:
                near["busy"].append((t - SCV_TIME, t))
    out = []
    for h in order:
        if h["start"] is None or h["end"] - h["start"] < 1:
            continue
        a, b = round(h["start"]), round(h["end"])
        busy, prev = [], a
        for s, f in sorted(h["busy"]):
            s, f = max(round(s), prev), min(round(f), b)
            if s - prev <= 1:               # 1초 차이는 반올림 오차로 본다
                s = prev
            if f > s:
                busy.append((s, f))
                prev = f
        out.append({"start": a, "end": b, "busy": busy})
    return out


def analyze(path):
    """리플레이 하나 -> 숫자 모음. 래더 1:1 이 아니면 None"""
    import sc2reader
    r = sc2reader.load_replay(path, load_level=2)
    people = [p for p in r.players if p.is_human]
    if r.category != "Ladder" or len(r.players) != 2 or len(people) != 2:
        return None
    m = re.search(r"\d+-S2-\d+-\d+", path)
    me = next((p for p in people if m and p.toon_handle == m.group(0)), None)
    if me is None:
        return None
    mine = me.pid
    r = sc2reader.load_replay(path, load_level=3)
    me = next(p for p in r.players if p.pid == mine)
    foe = next(p for p in r.players if p.pid != mine)

    d = {"map": r.map_name, "date": os.path.getmtime(path), "len": r.frames / FPS,
         "race": RACE.get(me.play_race, me.play_race), "foe": RACE.get(foe.play_race, foe.play_race),
         # 먼저 나가면 승패가 기록되지 않는 경우가 있어서 패배로 본다
         "win": me.result == "Win"}
    for who, pid in (("me", me.pid), ("foe_", foe.pid)):
        s = [e for e in r.tracker_events if e.name == "PlayerStatsEvent" and e.pid == pid]
        d[who + "supply"] = [(e.frame / FPS, e.food_used) for e in s]
        d[who + "workers"] = [(e.frame / FPS, e.workers_active_count) for e in s]
        d[who + "minerals"] = [(e.frame / FPS, e.minerals_current) for e in s]
        d[who + "gas"] = [(e.frame / FPS, e.vespene_current) for e in s]
        if who == "me":
            # 약 7초마다 기록되므로, 막혀 있던 기록 수 x 7초
            d["blocked"] = 7 * sum(1 for e in s if e.frame / FPS > 60 and e.food_made < 200
                                   and e.food_made - e.food_used < 1)
    d["lost_workers"] = {str(me.pid): 0, str(foe.pid): 0}
    d["ups"], d["units"], d["enemy"], d["prod"] = {}, {}, {}, {}
    for e in r.tracker_events:
        t = e.frame / FPS
        if e.name == "UnitDiedEvent" and e.unit and e.unit.owner and e.unit.name in WORKERS:
            # 일벌레가 건물로 변해도 "죽음"으로 기록된다. 이때는 죽인 사람이 없다
            if e.unit.name != "Drone" or e.killing_player_id is not None:
                d["lost_workers"][str(e.unit.owner.pid)] += 1
        elif e.name == "UpgradeCompleteEvent" and e.pid == me.pid and e.upgrade_type_name in UPGRADES:
            d["ups"].setdefault(UPGRADES[e.upgrade_type_name], t)
        elif e.name in ("UnitBornEvent", "UnitInitEvent", "UnitTypeChangeEvent"):
            pid = e.control_pid if hasattr(e, "control_pid") else (e.unit.owner.pid if e.unit and e.unit.owner else 0)
            n = e.unit_type_name
            if pid == me.pid and e.name != "UnitTypeChangeEvent":
                if n in UNITS:
                    u = d["units"].setdefault(UNITS[n], [t, 0])
                    u[1] += 1
                if n in ("Barracks", "Factory", "Starport"):
                    d["prod"][n] = d["prod"].get(n, 0) + 1
            elif pid == foe.pid and n in ENEMY:
                d["enemy"].setdefault(ENEMY[n], t)
    d["halls"] = townhalls(r, me.pid) if me.play_race == "Terran" else []
    lw = d.pop("lost_workers")
    d["scv_lost"], d["scv_kill"] = lw[str(me.pid)], lw[str(foe.pid)]
    return d


def comments(d):
    """(잘한 것들, 고칠 것들)"""
    good, bad = [], []
    bank = [(t, v) for t, v in d["meminerals"] if t > 240]
    over = first_reach(bank, 1000)
    if over is not None:
        top = max(v for _, v in bank)
        bad.append("%s에 광물이 1000을 넘었고 최대 %d까지 쌓였어요. 500이 넘으면 생산 건물을 추가하세요." % (fmt(over), top))
    elif d["len"] > 420:
        good.append("광물을 1000 넘게 쌓아두지 않았어요.")
    if d["blocked"] >= 30:
        bad.append("인구수가 막혀 있던 시간이 약 %d초예요. 보급고를 조금 더 일찍 지으세요." % d["blocked"])
    elif d["len"] > 300:
        good.append("인구수가 거의 안 막혔어요.")
    if d["scv_lost"] >= 10:
        bad.append("일꾼을 %d기 잃었어요. 견제가 오면 일꾼부터 옆 기지로 빼세요." % d["scv_lost"])
    w, fw = at(d["meworkers"], 480), at(d["foe_workers"], 480)
    if w and fw:
        if w >= fw + 3:
            good.append("8분 일꾼이 %d 대 %d로 앞섰어요." % (w, fw))
        elif w + 3 <= fw:
            bad.append("8분 일꾼이 %d 대 %d로 뒤졌어요. 일꾼 생산이 끊긴 때를 찾아보세요." % (w, fw))
    t120 = first_reach(d["mesupply"], 120)
    if t120 and t120 <= 540:
        good.append("인구수 120을 %s에 찍었어요." % fmt(t120))
    elif t120:
        bad.append("인구수 120이 %s였어요. 목표는 8분대예요." % fmt(t120))
    if d["race"] == "테란" and d["len"] > 480:
        stim = d["ups"].get("전투 자극제")
        if stim is None or stim > 420:
            bad.append("전투 자극제가 %s. 6분 전에 끝내보세요." % ("없었어요" if stim is None else fmt(stim) + "에야 끝났어요"))
        else:
            good.append("전투 자극제를 %s에 끝냈어요." % fmt(stim))
    air = [k for k in ("전투순양함", "해방선", "밴시", "공허 포격기", "우주모함", "뮤탈리스크") if k in d["enemy"]]
    if air and d["race"] == "테란":
        v, seen = d["units"].get("바이킹"), min(d["enemy"][k] for k in air)
        if air != ["뮤탈리스크"] and (v is None or v[0] > seen + 60):
            bad.append("상대 공중 유닛(%s)이 %s에 나왔는데 바이킹은 %s." % (
                ", ".join(air), fmt(seen), "없었어요" if v is None else fmt(v[0]) + "에 나왔어요"))
    return good, bad


def chart(a, b, length, la, lb):
    """두 줄 그래프 SVG"""
    W, H, L, B = 760, 220, 40, 24
    top = max([v for _, v in a + b] + [1]) * 1.08
    X = lambda t: L + (W - L - 8) * t / max(length, 1)
    Y = lambda v: (H - B) - (H - B - 10) * v / top
    line = lambda s, c: '<polyline fill="none" stroke="%s" stroke-width="3" points="%s"/>' % (
        c, " ".join("%.1f,%.1f" % (X(t), Y(v)) for t, v in s))
    step = 120 if length < 1300 else 300
    grid = "".join('<text x="%.0f" y="%d" text-anchor="middle">%d분</text>' % (X(m), H - 5, m // 60)
                   for m in range(step, int(length), step))
    unit = 10 ** (len(str(int(top))) - 1)
    unit = unit if top / unit >= 2.5 else unit // 2 or 1
    v = unit
    while v < top:
        grid += '<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#2c5055"/><text x="%d" y="%.1f" text-anchor="end">%d</text>' % (
            L, W - 8, Y(v), Y(v), L - 6, Y(v) + 4, v)
        v += unit
    return ('<p class="key"><b style="color:#ff6a45">%s</b> <b style="color:#8fd0dc">%s</b></p>'
            '<svg viewBox="0 0 %d %d" role="img" aria-label="%s, %s">%s%s%s</svg>' % (
                la, lb, W, H, la, lb, grid, line(b, "#8fd0dc"), line(a, "#ff6a45")))


def my_row(d):
    """my_stats.py 에 직접 만든 함수의 결과"""
    try:
        import my_stats
        t = my_stats.first_over_500([(t, v) for t, v in d["meminerals"] if t > 240])
        return fmt(t) if isinstance(t, (int, float)) else None
    except Exception as e:   # 연습하다 난 오류가 보고서를 막지 않게
        return "오류: %s" % e


def hall_row(d, func, unit):
    """사령부마다 my_stats 의 함수를 돌린 결과. 아직 안 만들었으면 None"""
    try:
        got = [func([tuple(x) for x in h["busy"]], h["start"], h["end"]) for h in d["halls"]]
    except Exception as e:
        return "오류: %s" % e
    if not got or any(x is None for x in got):
        return None
    names = ["본진", "앞마당"] + ["%d번째" % n for n in range(3, len(got) + 1)]
    return ", ".join("%s %s%s" % (n, x, unit) for n, x in zip(names, got))


def page(games):
    e = html.escape
    d = games[0]
    good, bad = comments(d)
    rows = [("인구수 100", fmt(first_reach(d["mesupply"], 100)), fmt(first_reach(d["foe_supply"], 100))),
            ("인구수 120", fmt(first_reach(d["mesupply"], 120)), fmt(first_reach(d["foe_supply"], 120)))]
    for m in (6, 8, 10):
        a, b = at(d["meworkers"], m * 60), at(d["foe_workers"], m * 60)
        if a is not None:
            rows.append(("%d분 일꾼" % m, a, b))
    if at(d["meminerals"], 600) is not None:
        rows.append(("10분에 남은 광물", at(d["meminerals"], 600), at(d["foe_minerals"], 600)))
    rows.append(("잃은 일꾼", d["scv_lost"], d["scv_kill"]))
    rows.append(("500 넘게 쌓아둔 시간(초)", my_stats.seconds_over_500(d["meminerals"]), ""))
    for name, func, unit in (("8분까지 사령부가 논 시간 (직접 만든 칸)", my_stats.idle_seconds, "초"),
                             ("8분까지 5초 이상 논 횟수 (직접 만든 칸)", my_stats.how_many_times_user_being_sloppy, "번")):
        got = hall_row(d, func, unit)
        if got:
            rows.append((name, got, ""))
    mine = my_row(d)
    if mine:
        rows.append(("광물 500 넘은 시간 (직접 만든 칸)", mine, ""))
    tb = "".join("<tr><th>%s</th><td>%s</td><td>%s</td></tr>" % tuple(e(str(x)) for x in r) for r in rows)
    ul = lambda xs: "<ul>%s</ul>" % "".join("<li>%s</li>" % e(x) for x in xs) if xs else "<p>특별한 건 없어요.</p>"
    order = sorted([(t, k) for k, t in d["ups"].items()] + [(v[0], "첫 %s (총 %d기)" % (k, v[1])) for k, v in d["units"].items()])
    times = "".join("<li><b>%s</b> %s</li>" % (fmt(t), e(k)) for t, k in order)
    foe = "".join("<li><b>%s</b> %s</li>" % (fmt(t), e(k)) for k, t in sorted(d["enemy"].items(), key=lambda x: x[1]))
    p = d["prod"]
    prod = "병영 %d, 군수공장 %d, 우주공항 %d" % tuple(p.get(k, 0) for k in ("Barracks", "Factory", "Starport"))
    hist = "".join("<tr><td>%s</td><td>%s</td><td class=%s>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        time.strftime("%m/%d %H:%M", time.localtime(g["date"])), e(g["foe"]), "w" if g["win"] else "l",
        "승" if g["win"] else "패", fmt(g["len"]), fmt(first_reach(g["mesupply"], 120)),
        at(g["meminerals"], 600) if at(g["meminerals"], 600) is not None else "-", g["scv_lost"], "%d초" % g["blocked"])
        for g in games)
    wins = sum(g["win"] for g in games)
    return """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>랭겜 분석</title><style>
*{box-sizing:border-box}body{margin:0;background:#0f2c30;color:#eaf4f1;font:16px/1.6 "Malgun Gothic","Noto Sans CJK KR",sans-serif;word-break:keep-all}
main{max-width:960px;margin:auto;padding:28px 20px}h1{font-size:34px;line-height:1.15;margin:0}h2{font-size:20px;margin:32px 0 8px}
.sub{color:#a5c3bf;margin:6px 0 0}.two{display:grid;grid-template-columns:1fr 1fr;gap:0 32px}@media(max-width:680px){.two{grid-template-columns:1fr}}
ul{margin:0;padding-left:20px}li{margin:4px 0}table{border-collapse:collapse;width:100%%;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid #2c5055}thead th{color:#a5c3bf;font-weight:400}.scroll{overflow-x:auto}.scroll td,.scroll th{white-space:nowrap}
svg{width:100%%;height:auto}svg text{fill:#a5c3bf;font-size:13px}.key{margin:0}.key b{margin-right:14px}
.w{color:#7fe0a3;font-weight:700}.l{color:#ff9c82;font-weight:700}.bad{background:#0a2023;padding:4px 20px 16px;border-radius:8px}
</style></head><body><main>
<h1>%s, %s전 %s</h1><p class="sub">%s, %s 동안. 최근 %d판 %d승 %d패</p>
<div class="two" style="margin-top:20px"><section class="bad"><h2 style="margin-top:12px">다음 판에 고칠 것</h2>%s</section><section><h2 style="margin-top:16px">잘한 것</h2>%s</section></div>
<h2>인구수</h2>%s<h2>남은 자원</h2>%s
<div class="two"><section><h2>나와 상대</h2><table><thead><tr><th></th><th>나</th><th>상대</th></tr></thead><tbody>%s</tbody></table></section>
<section><h2>내 주요 시간</h2><ul>%s</ul><p class="sub">지은 생산 건물: %s</p><h2>상대가 준비한 것</h2>%s</section></div>
<h2>최근 랭겜</h2><div class="scroll"><table><thead><tr><th>날짜</th><th>상대</th><th>결과</th><th>길이</th><th>120 시간</th><th>10분 광물</th><th>잃은 일꾼</th><th>인구 막힘</th></tr></thead><tbody>%s</tbody></table></div>
<p class="sub">승리로 기록되지 않은 판은 패배로 셌어요.</p>
</main></body></html>""" % (
        "승리" if d["win"] else "패배", e(d["foe"]), fmt(d["len"]), e(d["map"]),
        "%d분 %d초" % (d["len"] // 60, d["len"] % 60), len(games), wins, len(games) - wins, ul(bad), ul(good),
        chart(d["mesupply"], d["foe_supply"], d["len"], "나", "상대"),
        chart(d["meminerals"], d["megas"], d["len"], "내 광물", "내 가스"),
        tb, times or "<li>기록 없음</li>", prod, "<ul>%s</ul>" % foe if foe else "<p>특별한 건 없어요.</p>", hist)


def main():
    try:
        with open(CACHE, encoding="utf-8") as f:
            cache = json.load(f)
        if cache.get("v") != VERSION:
            cache = {}
    except (OSError, ValueError, AttributeError):
        cache = {}
    old, new, games = cache.get("games", {}), {}, []
    files = find_replays(sys.argv[1] if len(sys.argv) > 1 else None)
    for f in files[:80]:
        k = "%s|%d" % (os.path.basename(f), os.path.getmtime(f))
        if k in old:
            g = old[k]
        else:
            print("읽는 중:", os.path.basename(f))
            try:
                g = analyze(f)
            except Exception as err:   # 깨졌거나 아주 오래된 리플레이는 건너뜀
                print("  건너뜀:", err)
                g = None
        new[k] = g
        if g:
            games.append(g)
            if len(games) == GAMES:
                break
    if not games:
        print("래더 1:1 리플레이를 찾지 못했어요.")
        return 1
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump({"v": VERSION, "games": new}, f, ensure_ascii=False)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page(games))
    print("완료:", OUT)
    if not os.environ.get("NO_OPEN"):
        webbrowser.open("file:///" + OUT.replace(os.sep, "/"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
