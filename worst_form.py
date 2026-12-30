"""The "3 stars in the worst form" and "3 stars in the best form" Reels, mid-month and at month end.

Only posts if a game has been played since the sport's last video.

    python worst_form.py due      which sport (if any) posts today
    python worst_form.py build    make the video, cover and caption in reel_out/   (SPORT=bithoops etc., KIND=worst or best)
Posting is done by "python reels.py publish" and socials.py, the same as the daily Reels.
Set PREVIEW=1 to build any day without posting.
"""
import base64
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import wave
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent
MELBOURNE = ZoneInfo("Australia/Melbourne")
OUT = Path("reel_out")

# mid: the day of the month for the mid-month video. days_early: days before the last day for the month-end one
SPORTS = {
    "bithoops": dict(mid=13, days_early=2, brand="BitHoops", say="Bit Hoops", league="NBA", cant="can't buy a bucket", hot="can't miss"),
    "bitfutbol": dict(mid=14, days_early=1, brand="BitFutbol", say="Bit Footbol", league="Premier League",
                      cant="can't catch a break", hot="can do no wrong"),
    "bitfooty": dict(mid=15, days_early=0, brand="BitFooty", say="Bit Footy", league="AFL", cant="can't buy a kick", hot="can't do a thing wrong"),
}
LIVE = {"bithoops", "bitfooty"}          # add "bitfutbol" here when its platform is live
START = {"bithoops": date(2026, 12, 1), "bitfutbol": date(2027, 1, 1), "bitfooty": date(2027, 3, 1)}

# (first month, last month) of each season. Kept here because the date check runs before anything is installed
SEASON = {"bithoops": (10, 6), "bitfooty": (3, 9), "bitfutbol": (8, 5)}

MIN_AVG = 10.0          # only players who are normally above average
MIN_DROP = 0.15         # worst form: at least this far below the season average
MIN_RISE = 0.15         # best form: at least this far above it
KINDS = ("worst", "best")
TOP_N = 60              # sports with no list in worst_form_stars.json use the top 60 by season average


# ---------- the calendar ----------

def in_season(sport, today):
    first, last = SEASON[sport]
    return first <= today.month <= last if first <= last else today.month >= first or today.month <= last


def due(today):
    """The sport whose turn it is today, or None. Whether there is new data is checked when building."""
    last = (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    for sport, s in SPORTS.items():
        if (today.day == s["mid"] or (last - today).days == s["days_early"]) and sport in LIVE \
                and today >= START[sport] and in_season(sport, today):
            return sport
    return None


def last_posted(sport, kind):
    """The date of this sport's last video of this kind, or None."""
    path = Path(f"history_reels_{sport}.json")
    if not path.exists():
        return None
    days = [x["at"] for x in json.loads(path.read_text(encoding="utf-8")) if x.get("format") == kind]
    return date.fromisoformat(max(days)) if days else None


def nothing_new(latest, last):
    """True if no game has been played since the last video (an international break, say).
    latest: date of the newest game in the data. Games dated the day of a 6pm post are played after it."""
    return last is not None and (latest is None or date.fromisoformat(latest) < last)


def posted_today(today, kinds=KINDS):
    for sport in SPORTS:
        path = Path(f"history_reels_{sport}.json")
        if path.exists() and any(x.get("format") in kinds and x["at"] == today.isoformat()
                                 for x in json.loads(path.read_text(encoding="utf-8"))):
            return True
    return False


def stand_down(now):
    """One Reel a day: should the daily Reel skip this run?"""
    return posted_today(now.date()) or (due(now.date()) is not None and now.hour < 18)


def mid_month(day):
    return day.day <= 15


def opening(day):
    """The end of the hook: generic mid-month, named after the coming month at month end."""
    return "right now?" if mid_month(day) else f"going into {when(day)}?"


def when(day):
    if day.month == 12:
        return "the new year"
    if day.month == 8:
        return "the end of winter"
    return f"the end of {day:%B}"


def output(**values):
    for name in ("GITHUB_OUTPUT",):
        if os.environ.get(name):
            with open(os.environ[name], "a") as f:
                f.writelines(f"{k}={v}\n" for k, v in values.items())


# ---------- who is in the worst form ----------

def stars(sport):
    path = ROOT / "worst_form_stars.json"
    return json.loads(path.read_text(encoding="utf-8")).get(sport, {}) if path.exists() else {}


def shortlist(sport, players, plain, kind):
    """Players who could be featured, biggest drop (or rise) first. players: name, price, avg, league_rank."""
    named = {plain(k): v for k, v in stars(sport).items()}
    out = []
    for p in players:
        if p["avg"] <= MIN_AVG:
            continue
        if (p["price"] / p["avg"] - 1 < MIN_RISE) if kind == "best" else (1 - p["price"] / p["avg"] < MIN_DROP):
            continue
        if named:
            if plain(p["name"]) not in named:
                continue
            claim = named[plain(p["name"])]
        else:
            if p["league_rank"] > TOP_N:
                continue
            claim = {"claim": f"a top {number(TOP_N)} player on {SPORTS[sport]['say']} this season",
                     "short": f"Top {TOP_N} on {SPORTS[sport]['brand']}."}
        out.append({**p, **claim})
    return sorted(out, key=lambda p: p["price"] / p["avg"], reverse=kind == "best")


def number(n):
    from reels import words
    return words(n)


def league_table(everyone):
    """Season averages of every player: what the chart of the league is drawn from."""
    avgs = sorted((float(a) for a in everyone), reverse=True)
    bins = [0] * 29
    for a in avgs:
        bins[min(max(int(a), 0), 28)] += 1
    return avgs, bins


def shots(page, games=3):
    """(made, attempted) over the last few games, read from the open player panel. None if not shown."""
    import re
    made = tried = 0
    text = page.evaluate("document.body.innerText")
    labels = re.findall(r"\d{4}, \d{1,2} [A-Z][a-z]{2} v [A-Z]{2,4}", text)[:games]
    if len(labels) < games:
        return None
    for label in labels:
        page.get_by_text(label, exact=True).first.dispatch_event("click")
        page.wait_for_timeout(900)
        block = page.evaluate("document.body.innerText").split(label, 1)[1].split("Performance Value")[0]
        got = {k: int(n) for k, n in re.findall(r"([23]FG (?:Made|Missed))\s*\n\s*(\d+)", block)}
        if not got:
            return None
        hit = got.get("2FG Made", 0) + got.get("3FG Made", 0)
        made += hit
        tried += hit + got.get("2FG Missed", 0) + got.get("3FG Missed", 0)
    return (made, tried) if tried else None


def gather_hoops(browser, today, kind):
    import reels
    page, store, players, summaries, matches = reels.fetch_league(browser)
    season = max(s["season"] for s in summaries)
    stats = {s["player_id"]: s for s in summaries if s["season"] == season}
    avgs, bins = league_table(s["season_avg"] for s in stats.values() if s.get("season_avg") is not None)
    hurt = reels.injured()
    everyone = []
    for p in players.values():
        s = stats.get(p["id"])
        if not s or not p.get("is_active") or s["games_played"] < 5 or not s.get("recent") \
                or reels.plain(p["name"]) in hurt:
            continue
        avg = float(s["season_avg"] or 0)
        everyone.append({"id": p["id"], "name": p["name"], "price": float(p.get("current_value") or 0), "avg": avg,
                         "abbr": (p.get("teams") or {}).get("abbr"), "day": max(g["d"] for g in s["recent"])[:10],
                         "league_rank": sum(a > avg for a in avgs) + 1})
    chosen = []
    for p in shortlist("bithoops", everyone, reels.plain, kind):
        games = reels.team_games(p, matches)
        if not games or p["day"] != games[-1]["match_date"][:10] or (today - date.fromisoformat(p["day"])).days > 10:
            continue                                        # sat out, or hasn't played lately
        try:
            history, _ = reels.fetch_player(page, store, p["name"])
            if len(history) < 5:
                continue
            values = [float(h["value"]) for h in history[-5:]]
            values[-1] = p["price"]
            chosen.append({**p, "values": values, "last3": [float(h["performance_value"]) for h in history[-3:]],
                           "shots": shots(page)})
        except Exception as error:
            print(f"Could not open {p['name']}: {str(error).splitlines()[0]}")
        if len(chosen) == 3:
            break
    return chosen, avgs, bins, max((p["day"] for p in everyone), default=None)


def gather_panel(browser, sport, today, kind):
    """BitFooty and BitFutbol, from the Market page and player panels."""
    import reel_sports
    import reels
    page, store, table = reel_sports.fetch_market(browser, sport)
    found = reel_sports.players_from(sport, store, table)
    avgs, bins = league_table(p["avg"] for p in found)
    hurt = reel_sports.injured(browser, sport, reels.plain)
    everyone = [{**p, "league_rank": sum(a > p["avg"] for a in avgs) + 1} for p in found if not hurt(p["name"])]
    chosen, played = [], [m["match_date"][:10] for m in store["matches"].values() if m.get("status") == "completed"]
    for p in shortlist(sport, everyone, reels.plain, kind):
        try:
            detail = reel_sports.fetch_player(page, sport, p["name"])
            if not detail or len(detail["history"]) < 5 or len(detail["games"]) < 3 \
                    or not reel_sports.played_last(sport, p, detail, store, today):
                continue
            if sport == "bitfutbol":                       # its game labels carry the date
                label = detail["games"][0][0].split(" v ")[0]
                played.append(datetime.strptime(label, "%b %d, %Y").date().isoformat())
            values = [v for _, v in detail["history"][-5:]]
            values[-1] = p["price"]
            chosen.append({**p, "values": values, "last3": [v for _, v in detail["games"][:3]][::-1], "shots": None})
        except Exception as error:
            print(f"Could not open {p['name']}: {str(error).splitlines()[0]}")
        if len(chosen) == 3:
            break
    return chosen, avgs, bins, max(played, default=None)


def gather(sport, today, kind="worst"):
    """Everything the video needs, or None if there aren't three players to show."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        chosen, avgs, bins, latest = (gather_hoops(browser, today, kind) if sport == "bithoops"
                              else gather_panel(browser, sport, today, kind))
        browser.close()
    if len(chosen) < 3:
        print(f"Only {len(chosen)} players fit the rules today")
        return None
    top = chosen[0]
    return {"sport": sport, "kind": kind, "date": today.isoformat(), "players": chosen[::-1],          # #3, #2, #1
            "latest": latest,
            "bins": bins, "total": len(avgs), "behind": sum(a < top["avg"] for a in avgs)}


# ---------- the words ----------

def money(v):
    return f"-${abs(v):.2f}" if v < 0 else f"${v:.2f}"


def drop_of(p):
    """How far from his season average, as a whole percentage (below it, or above it for the best form)."""
    return round(abs(1 - p["price"] / p["avg"]) * 100)


def script(d):
    """(lines the voice says, the same lines as written on screen)"""
    from reels import spoken_money, words
    s = SPORTS[d["sport"]]
    third, second, first = d["players"]
    today = date.fromisoformat(d["date"])
    written = lambda text: text.replace("All Star", "All-Star").replace(s["say"], s["brand"])
    spoken, shown = {}, {}

    def line(key, say, show=None):
        spoken[key], shown[key] = say, show or written(say)

    ending = opening(today)
    best = d.get("kind") == "best"
    form, claim_to = ("best", s["hot"]) if best else ("worst", s["cant"])
    line("hook",
         f"Which three {s['league']} stars are in the {form} form {ending} Number one is {first['claim']}, "
         f"and right now he {claim_to}.",
         written(f"Which 3 {s['league']} stars are in the {form} form {ending} #1 is {first['claim']}, "
                 f"and right now he {claim_to}."))
    measure = "who's flying" if best else "these drop offs"
    line("how", f"So how do we measure {measure}? {s['say']} gives every player a value for their recent form. "
                "We compare it with their season average.",
         f"So how do we measure {measure.replace('drop offs', 'drop-offs')}? {s['brand']} gives every player a value for their recent form. "
         "We compare it with their season average.")
    for key, p, lead, lead_shown in (("p3", third, "So who's number three?", "So who's #3?"),
                                     ("p2", second, "At number two,", "At #2,")):
        line(key, f"{lead} {p['name']}, {p['claim']}, is {'up' if best else 'down'} {words(drop_of(p))} percent {'on' if best else 'from'} his season average "
                  f"of {spoken_money(p['avg'])}.",
             written(f"{lead_shown} {p['name']}, {p['claim']}, is {'up' if best else 'down'} {drop_of(p)}% {'on' if best else 'from'} his season average "
                     f"of {money(p['avg'])}."))
    made = first.get("shots")
    if made and (made[0] / made[1] >= 0.48 if best else made[0] / made[1] < 0.42):
        line("shoot", f"Now number one. So just how {'good' if best else 'bad'} has he been? He's shooting {words(made[0])} from "
                      f"{words(made[1])} in his last three games.",
             f"Now #1. So just how {'good' if best else 'bad'} has he been? He's shooting {made[0]} from {made[1]} in his last 3 games.")
    else:
        a, b, c = first["last3"]
        line("shoot", f"Now number one. So just how {'good' if best else 'bad'} has he been? His last three games were worth "
                      f"{spoken_money(a)}, {spoken_money(b)} and {spoken_money(c)}.",
             f"Now #1. So just how {'good' if best else 'bad'} has he been? His last 3 games were worth {money(a)}, {money(b)} and {money(c)}.")
    bucket = next((n for n in (10, 25, 50, 100, 150, 200) if first["league_rank"] <= n), None)
    rank = f" That puts him in the top {words(bucket)} in the league." if bucket else ""
    line("rate", f"But how good is he normally? Using the {s['say']} rating system, he's averaging "
                 f"{spoken_money(first['avg'])} on the season.{rank}",
         f"But how good is he normally? Using the {s['brand']} rating system, he's averaging {money(first['avg'])} "
         "on the season." + (f" That puts him in the top {bucket} in the league." if bucket else ""))
    price = first["price"]
    against = ("well below the ten dollar mark of an average performance" if price < 8 else
               "below the ten dollar mark of an average performance" if price < 10 else
               "a long way short of his usual level")
    lead, way = ("And", "up") if best else ("However,", "down")
    if best:
        against = ("more than double the ten dollar mark of an average performance" if price >= 20 else
                   "well above the ten dollar mark of an average performance" if price >= 12 else
                   "well above his usual level")
    line("now", f"{lead} right now he's {way} to {spoken_money(price)}, {against}.",
         f"{lead} right now he's {way} to {money(price)}, {against.replace('ten dollar', '$10')}.")
    big = "massive" if drop_of(first) >= 40 else "hefty"
    what = "jump" if best else "fall"
    line("fall", f"How big is that {what}? A {big} {words(drop_of(first))} percent.",
         f"How big is that {what}? A {big} {drop_of(first)}%.")
    line("who", f"So who is it? It's {first['name']}.")
    ask = "Think he can keep it going?" if best else "Think he'll bounce back?"
    line("cta", f"{ask} Make your call on {s['say']} dot com.",
         f"{ask} Make your call on {s['brand']}.com.")
    return spoken, shown


def caption(d):
    s, first = SPORTS[d["sport"]], d["players"][-1]
    claim = first["claim"].replace("All Star", "All-Star").replace(s["say"], s["brand"])
    best = d.get("kind") == "best"
    form, state, icon, ask = (("best", s["hot"], "\U0001F4C8", "Think he can keep it going?") if best
                              else ("worst", s["cant"], "\U0001F4C9", "Think he'll bounce back?"))
    return (f"Which 3 {s['league']} stars are in the {form} form {opening(date.fromisoformat(d['date']))} "
            f"{icon}\n\n"
            f"#1 is {claim}, and right now he {state}.\n\n"
            f"{ask} Make your call on {s['brand']}.com and tell us below \U0001F447\n\n"
            "Play free at bitfandom.com. No real money required.")


# ---------- the pictures ----------

def cutouts(sport, kind="worst"):
    """Three different gold silhouettes for #3, #2 and #1. Stock poses, so they give nothing away."""
    from PIL import Image
    pose = "buy" if kind == "best" else "sell"
    folder = ROOT / sport / pose
    wanted = [folder / f"BitHoops_{pose.title()}_{n}.png" for n in (1, 7, 4)]
    if not all(p.exists() for p in wanted):
        wanted = random.sample(sorted(folder.glob("*.png")), 3)
    out = []
    for path in wanted:
        image = Image.open(path).convert("RGBA")
        alpha = image.getchannel("A").point(lambda v: 0 if v < 40 else v)
        flat = Image.new("RGBA", image.size, (232, 178, 61, 255))
        flat.putalpha(alpha)
        buffer = io.BytesIO()
        flat.crop(alpha.getbbox()).save(buffer, "PNG")
        out.append("data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode())
    return out


def svg(inner):
    return f'<svg style="position:absolute;left:0;top:0" width="1080" height="1920" viewBox="0 0 1080 1920">{inner}</svg>'


def T(x, y, text, size=30, col="#8B91A7", anchor="start", cls="", extra=""):
    return (f'<text x="{x:.0f}" y="{y:.0f}" font-size="{size}" font-weight="800" fill="{col}" text-anchor="{anchor}" '
            f'font-family="IN,Inter" class="{cls}" {extra}>{text}</text>')


def line_path(pts, col, delay, length, width=10):
    path = " L".join(f"{x:.0f} {y:.0f}" for x, y in pts)
    return (f'<path class="draw" data-d="{delay}" data-l="{length}" d="M{path}" pathLength="1" fill="none" '
            f'stroke="{col}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>')


def dot(x, y, col, delay, r=14, cls="pop"):
    return f'<circle class="{cls}" data-d="{delay}" data-r="{r}" cx="{x:.0f}" cy="{y:.0f}" r="{r}" fill="{col}"/>'


def panel(y, h):
    return f'<rect x="70" y="{y}" width="940" height="{h}" rx="36" fill="#141724" stroke="#2A3044" stroke-width="2"/>'


def history(values, avg, x0=140, y0=920, w=800, h=400, delay=0.5, tone="#E5534B"):
    hi = max(avg, max(values)) * 1.12
    lo = min(min(values) - avg * 0.18, 0 if min(values) < 0 else max(min(values) - avg * 0.18, 0))
    Y = lambda v: y0 + h - (v - lo) / (hi - lo) * h
    pts = [(x0 + i * w / (len(values) - 1), Y(v)) for i, v in enumerate(values)]
    under = " ".join(f"L{x:.0f} {y:.0f}" for x, y in pts)
    o = (f'<path class="fade" data-d="{delay + 1.5}" d="M{x0} {Y(avg):.0f} {under} L{x0 + w} {Y(avg):.0f} Z" '
         f'fill="{tone}" opacity=".22"/>')
    o += (f'<line class="fade" data-d="{delay}" x1="{x0}" x2="{x0 + w}" y1="{Y(avg):.0f}" y2="{Y(avg):.0f}" '
          f'stroke="#C9CEDD" stroke-width="5" stroke-dasharray="18 14"/>')
    o += T(x0 + w, Y(avg) - 18, f"SEASON AVG {money(avg)}", 28, "#C9CEDD", "end", "fade", f'data-d="{delay}"')
    o += line_path(pts, "#DA874C", delay + 0.3, 1.5)
    for i, (x, y) in enumerate(pts):
        o += dot(x, y, "#DA874C", delay + 0.3 + 1.5 * i / (len(values) - 1), 12)
    o += dot(*pts[-1], "#DA874C", 0, 14, "pulse")
    o += T(pts[-1][0], pts[-1][1] + 62, money(values[-1]), 40, "#DA874C", "end", "fade", f'data-d="{delay + 1.8}"')
    return o + T(x0, y0 + h + 55, "VALUE, LAST 5 GAMES", 26)


def bounce(values, avg, name, best=False):
    """His real form, then a green arrow up and a red arrow down that keep moving while the question is asked."""
    hi, lo = max(avg, max(values)), min(min(values), 0)
    Y = lambda v: 1010 - (v - lo) / (hi - lo) * 300
    pts = [(130 + i * 122, Y(v)) for i, v in enumerate(values)]
    x, y = pts[-1]
    o = panel(590, 530) + T(110, 645, f"{name.upper()} · LAST 5 GAMES", 28)
    o += (f'<line x1="120" x2="960" y1="{Y(avg):.0f}" y2="{Y(avg):.0f}" stroke="#C9CEDD" stroke-width="5" '
          'stroke-dasharray="18 14"/>') + T(120, Y(avg) + (36 if best else -16), f"SEASON AVG {money(avg)}", 26, "#C9CEDD")
    o += line_path(pts, "#DA874C", 0.2, 1.3)
    for i, (px, py) in enumerate(pts):
        o += dot(px, py, "#DA874C", 0.2 + 1.3 * i / 4, 13)
    o += T(x, y + 62, money(values[-1]), 40, "#DA874C", "middle", "fade", 'data-d="1.4"')
    up, down = (y - 80, Y(avg) + 30) if best else (max(Y(avg) - 30, 690), min(y + 100, 1085))
    for tx, ty, col in ((945, up, "#3BD27A"), (945, down, "#E5534B")):
        dx, dy = tx - x, ty - y
        size = (dx * dx + dy * dy) ** .5
        ux, uy = dx / size, dy / size
        head = (f"M{tx + ux * 26:.0f} {ty + uy * 26:.0f} L{tx - ux * 20 - uy * 28:.0f} {ty - uy * 20 + ux * 28:.0f} "
                f"L{tx - ux * 20 + uy * 28:.0f} {ty - uy * 20 - ux * 28:.0f} Z")
        o += (f'<g class="fade" data-d="1.5"><line class="march" x1="{x + ux * 34:.0f}" y1="{y + uy * 34:.0f}" '
              f'x2="{tx - ux * 20:.0f}" y2="{ty - uy * 20:.0f}" stroke="{col}" stroke-width="14" '
              f'stroke-dasharray="30 18"/><path class="nudge" data-x="{ux:.3f}" data-y="{uy:.3f}" d="{head}" '
              f'fill="{col}"/></g>')
    return svg(o)


def drop_screen():
    Y = [600, 570, 615, 590, 640, 720, 800, 880, 940]
    X = [130 + i * 102 for i in range(9)]
    under = " ".join(f"L{x} {y}" for x, y in zip(X[3:], Y[3:]))
    o = panel(470, 620) + f'<path class="fade" data-d="2.6" d="M436 590 {under} L946 590 Z" fill="#E5534B" opacity=".25"/>'
    o += '<line class="fade" data-d="0.3" x1="130" x2="946" y1="590" y2="590" stroke="#C9CEDD" stroke-width="6" stroke-dasharray="18 14"/>'
    o += T(130, 540, "SEASON AVERAGE", 30, "#C9CEDD") + line_path(list(zip(X, Y)), "#DA874C", 0.8, 2.2)
    for i, (x, y) in enumerate(zip(X, Y)):
        o += dot(x, y, "#DA874C", 0.8 + 2.2 * i / 8, 12)
    o += dot(X[-1], Y[-1], "#DA874C", 0, 16, "pulse") + T(130, 1040, "RECENT FORM", 30, "#DA874C")
    o += ('<g class="fade" data-d="3.1"><line x1="946" x2="946" y1="615" y2="905" stroke="#E5534B" stroke-width="10"/>'
          '<path d="M925 890 L946 928 L967 890 Z" fill="#E5534B"/>' + T(915, 668, "DROP-OFF", 44, "#E5534B", "end") + '</g>')
    return svg(o)


def court(made, tried):
    rnd = random.Random(7)
    scored = set(rnd.sample(range(tried), made))
    o = panel(520, 820)
    o += ('<g stroke="#3A415A" stroke-width="5" fill="none"><path d="M130 580 H950"/><rect x="390" y="580" width="300" height="340"/>'
          '<circle cx="540" cy="920" r="120"/><path d="M180 580 V760 C200 1330 880 1330 900 760 V580"/>'
          '<circle cx="540" cy="640" r="30" stroke="#DA874C"/></g>')
    spots, tries = [], 0
    while len(spots) < tried:
        x, y = rnd.randint(170, 910), rnd.randint(640, 1190)
        tries += 1
        gap = 62 if tries < 3000 else 40
        if tries > 20000 or (all((x - a) ** 2 + (y - b) ** 2 > gap ** 2 for a, b in spots)
                             and (x - 540) ** 2 + (y - 640) ** 2 > 70 ** 2):
            spots.append((x, y))
    for i, (x, y) in enumerate(spots):
        delay = 0.4 + i * min(0.075, 3.4 / tried)
        if i in scored:
            o += dot(x, y, "#3BD27A", delay, 24)
        else:
            o += (f'<g class="fade" data-d="{delay:.2f}" stroke="#E5534B" stroke-width="9" stroke-linecap="round">'
                  f'<path d="M{x - 17} {y - 17} L{x + 17} {y + 17} M{x + 17} {y - 17} L{x - 17} {y + 17}"/></g>')
    o += T(330, 1400, "● made", 34, "#3BD27A", "middle") + T(750, 1400, "✕ missed", 34, "#E5534B", "middle")
    return svg(o + T(540, 1318, "Makes and misses, not shot locations", 22, anchor="middle"))


def last_games(values, avg, tone="#E5534B"):
    hi, lo = max(avg, max(values)) * 1.15, min(min(values), 0)
    Y = lambda v: 1240 - (v - lo) / (hi - lo) * 620
    o = panel(520, 820)
    o += f'<line x1="120" x2="960" y1="{Y(avg):.0f}" y2="{Y(avg):.0f}" stroke="#C9CEDD" stroke-width="5" stroke-dasharray="18 14"/>'
    o += T(960, Y(avg) - 18, f"SEASON AVG {money(avg)}", 28, "#C9CEDD", "end")
    for i, v in enumerate(values):
        x, top, base = 190 + i * 260, min(Y(v), Y(0)), max(Y(v), Y(0))
        o += (f'<rect class="grow" data-d="{0.4 + i * 0.5}" x="{x}" y="{top:.0f}" width="180" '
              f'height="{max(base - top, 6):.0f}" rx="14" fill="{tone}"/>')
        o += T(x + 90, top - 20, money(v), 40, "#fff", "middle", "fade", f'data-d="{0.8 + i * 0.5}"')
    return svg(o + T(540, 1310, "HIS LAST 3 GAMES", 26, anchor="middle"))


def surge_screen():
    """The mirror image of drop_screen: form pulling away above the season average."""
    Y = [900, 930, 885, 910, 860, 790, 720, 650, 590]
    X = [130 + i * 102 for i in range(9)]
    under = " ".join(f"L{x} {y}" for x, y in zip(X[3:], Y[3:]))
    o = panel(470, 620) + f'<path class="fade" data-d="2.6" d="M436 910 {under} L946 910 Z" fill="#3BD27A" opacity=".25"/>'
    o += '<line class="fade" data-d="0.3" x1="130" x2="946" y1="910" y2="910" stroke="#C9CEDD" stroke-width="6" stroke-dasharray="18 14"/>'
    o += T(946, 970, "SEASON AVERAGE", 30, "#C9CEDD", "end") + line_path(list(zip(X, Y)), "#DA874C", 0.8, 2.2)
    for i, (x, y) in enumerate(zip(X, Y)):
        o += dot(x, y, "#DA874C", 0.8 + 2.2 * i / 8, 12)
    o += dot(X[-1], Y[-1], "#DA874C", 0, 16, "pulse") + T(130, 560, "RECENT FORM", 30, "#DA874C")
    o += ('<g class="fade" data-d="3.1"><line x1="946" x2="946" y1="885" y2="640" stroke="#3BD27A" stroke-width="10"/>'
          '<path d="M925 655 L946 617 L967 655 Z" fill="#3BD27A"/>' + T(915, 540, "SURGE", 44, "#3BD27A", "end") + '</g>')
    return svg(o)


def rise_bars(avg, price):
    top = max(avg, price)
    H = lambda v: max(v, 0.15) / top * 540
    base = 1190
    o = panel(560, 720)
    o += f'<rect class="grow" data-d="0.2" x="170" y="{base - H(avg):.0f}" width="300" height="{H(avg):.0f}" rx="18" fill="#8B91A7"/>'
    o += f'<rect class="grow" data-d="1.0" x="610" y="{base - H(price):.0f}" width="300" height="{H(price):.0f}" rx="18" fill="#DA874C"/>'
    o += T(760, base - H(price) + 90, f"+{money(price - avg)}", 64, "#0B0D14", "middle", "fade", 'data-d="2.0"')
    o += T(320, 1245, f"SEASON {money(avg)}", 32, "#C9CEDD", "middle") + T(760, 1245, f"NOW {money(price)}", 32, "#DA874C", "middle")
    return svg(o)


def league(bins, avg, behind, total):
    top = max(bins)
    X = lambda v: 110 + v / 29 * 860
    at = min(max(int(avg), 0), 28)
    o = panel(650, 640) + T(110, 715, "SEASON AVERAGE, EVERY PLAYER", 28)
    for i, n in enumerate(bins):
        h = (n / top) ** 0.6 * 400
        o += (f'<rect class="grow" data-d="{0.3 + i * 0.04:.2f}" x="{X(i) + 2:.0f}" y="{1180 - h:.0f}" width="{860 / 29 - 4:.0f}" '
              f'height="{h:.0f}" rx="6" fill="{"#E8B23D" if i == at else "#3A415A"}"/>')
    for v in (0, 10, 20):
        o += T(X(v), 1230, f"${v}", 30, anchor="middle")
    o += (f'<g class="slide" data-d="1.6" data-dx="{X(min(avg, 29)) - X(0):.0f}"><line x1="{X(0):.0f}" x2="{X(0):.0f}" y1="780" '
          f'y2="1180" stroke="#fff" stroke-width="6"/><circle cx="{X(0):.0f}" cy="780" r="20" fill="#fff"/></g>')
    o += T(540, 1370, "0", 70, "#E8B23D", "middle", "num", f'data-d="1.6" data-v="{behind}" data-suf=" of {total}"')
    return svg(o + T(540, 1420, "PLAYERS AVERAGE LESS THAN HIM", 28, anchor="middle"))


def fall_bars(avg, price):
    H = lambda v: max(v, 0.15) / avg * 540
    base = 1190
    o = panel(560, 720)
    o += f'<rect class="grow" data-d="0.2" x="170" y="{base - H(avg):.0f}" width="300" height="{H(avg):.0f}" rx="18" fill="#8B91A7"/>'
    o += (f'<rect class="shrink" data-d="1.0" data-a="{H(avg):.0f}" data-b="{H(price):.0f}" data-base="{base}" x="610" '
          f'y="{base - H(avg):.0f}" width="300" height="{H(avg):.0f}" rx="18" fill="#DA874C"/>')
    o += (f'<rect class="fade" data-d="2.3" x="610" y="{base - H(avg):.0f}" width="300" height="{max(H(avg) - H(price) - 14, 10):.0f}" '
          'rx="18" fill="#E5534B22" stroke="#E5534B" stroke-width="6" stroke-dasharray="16 12"/>')
    o += T(760, base - H(avg) + 190, f"-{money(avg - price)}", 64, "#E5534B", "middle", "fade", 'data-d="2.5"')
    o += T(320, 1245, f"SEASON {money(avg)}", 32, "#C9CEDD", "middle") + T(760, 1245, f"NOW {money(price)}", 32, "#DA874C", "middle")
    return svg(o)


def fit(text, biggest, room):
    return min(biggest, int(room / max(len(text), 1)))


CSS = """body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#0B0D14;color:#fff;font-family:IN,Inter,sans-serif;position:relative}
body:before{content:'';position:absolute;inset:0;background:radial-gradient(900px 700px at 85% 12%,#DA874C26,transparent 70%),radial-gradient(900px 800px at 0% 100%,#1B2A6B55,transparent 70%)}
/* scale .86 keeps everything clear of Instagram's header, caption and side buttons */
.s{display:none;position:absolute;inset:0;scale:.86}
.hdr{position:absolute;left:70px;top:235px;width:330px;max-height:60px;object-fit:contain;object-position:left}
.fan{position:absolute;right:70px;top:245px;width:270px}
.foot{position:absolute;right:70px;top:300px;width:340px;text-align:right;font-size:19px;color:#8B91A7;line-height:1.5}
.k{position:absolute;left:70px;top:200px;font-weight:800;letter-spacing:6px;font-size:28px;color:#DA874C;border:2px solid #DA874C66;background:#DA874C1A;border-radius:60px;padding:12px 30px}
h1{position:absolute;left:70px;width:960px;margin:0;font-size:112px;line-height:1.06;letter-spacing:-4px;font-weight:900}em{font-style:normal;color:#E8B23D}h1 i{font-style:normal;color:#DA874C}
.txt,.small{position:absolute;left:70px;width:940px;box-sizing:border-box;font-size:54px;font-weight:800;line-height:1.35}
.card{background:#141724;border:2px solid #2A3044;border-left:10px solid #E8B23D;border-radius:30px;padding:36px 44px}
.small{font-size:42px;color:#8B91A7}
.panel{position:absolute;left:70px;width:940px;top:290px;height:1140px;box-sizing:border-box;background:#141724;border:2px solid #2A3044;border-left:12px solid #E8B23D;border-radius:36px}
.face{position:absolute;border-radius:50%;border:8px solid #E8B23D;background:radial-gradient(circle at 50% 35%,#3A2A14,#0B0D14 75%);box-shadow:0 0 60px #DA874C55;overflow:hidden}.face img{width:100%;height:100%;object-fit:contain;object-position:50% 100%}
.first,.lab{position:absolute;left:125px;font-weight:800;letter-spacing:6px;color:#8B91A7;font-size:28px}
.name{position:absolute;font-weight:900;letter-spacing:-3px;white-space:nowrap}
.score{position:absolute;left:118px;font-weight:900;color:#E5534B;letter-spacing:-8px}
.logo{position:absolute;left:70px;width:940px;box-sizing:border-box;display:flex;justify-content:center;align-items:flex-end;background:#141724;border:4px solid #E8B23D;border-radius:36px;box-shadow:0 0 60px #E8B23D44}.logo img{width:600px;max-height:110px;object-fit:contain}.logo span{font:900 88px Inter;line-height:.8}
#cap{position:absolute;left:60px;width:960px;top:1405px;text-align:center;line-height:1.9}#cap span{font-size:50px;font-weight:800;background:#1D2132;border:2px solid #2A3044;color:#fff;border-radius:60px;padding:14px 34px;box-decoration-break:clone;-webkit-box-decoration-break:clone}#cap b{color:#E8B23D}
#prog{position:absolute;left:0;top:0;height:12px;background:linear-gradient(90deg,#DA874C,#E8B23D)}
.tier{height:88px;margin-bottom:10px;background:#141724;border:2px solid #2A3044;border-left:14px solid;border-radius:22px;display:flex;align-items:center;justify-content:space-between;padding:0 40px;font-size:40px;font-weight:800}
.tier.on{outline:6px solid #DA874C;background:#3A2A14}
.txt p{margin:6px 0 0;font-size:40px;color:#8B91A7}
.q{position:absolute;left:70px;width:940px;box-sizing:border-box;background:#E8B23D;color:#0B0D14;border-radius:30px;padding:26px 36px;font-size:58px;font-weight:900;line-height:1.2;letter-spacing:-1px;text-align:center;box-shadow:0 0 50px #E8B23D55}.q em{color:#0B0D14;text-decoration:underline}
.pt{position:absolute;left:0;top:0;border-radius:50%;background:#E8B23D;pointer-events:none}
.tri{position:absolute}.tri .disc{position:absolute;inset:0;border-radius:50%;border:8px solid #E8B23D;background:radial-gradient(circle at 50% 35%,#3A2A14,#0B0D14 75%);box-shadow:0 0 60px #DA874C55;overflow:hidden}.tri img{position:absolute;left:0;bottom:0;width:100%;height:92%;object-fit:contain;object-position:50% 100%}.tri span{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:150px;font-weight:900;text-shadow:0 0 30px #000}.tri b{position:absolute;left:50%;bottom:-26px;translate:-50% 0;background:#0B0D14;border:4px solid #E8B23D;color:#E8B23D;border-radius:40px;padding:2px 24px;font-size:40px}
.badges{position:absolute;left:60px;width:960px;top:1145px;text-align:center}.badges small{display:block;font-size:26px;font-weight:900;letter-spacing:10px;color:#E8B23D;margin-bottom:14px}.badges>div{display:flex;justify-content:center;gap:24px}
.badge{position:relative;overflow:hidden;box-sizing:border-box;height:220px;border-radius:30px;background:linear-gradient(160deg,#FFE08A,#E8B23D 45%,#B9821C);border:5px solid #FFF0BE;color:#0B0D14;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px}
.badge b{font-weight:900;letter-spacing:-1px;white-space:nowrap}.badge i{position:absolute;top:-40px;bottom:-40px;width:70px;background:linear-gradient(90deg,transparent,#ffffffcc,transparent);rotate:20deg;left:-120px}
#flash{position:absolute;inset:0;background:#E5534B;opacity:0;pointer-events:none}"""

JS = """const $=i=>document.getElementById(i),cl=x=>Math.min(Math.max(x,0),1),ease=x=>1-Math.pow(1-cl(x),3);
function render(t){let k=KEYS[0];for(const x of KEYS)if(t>=AT[x]-0.3)k=x;
for(const x of KEYS)$(x).style.display=x===k?'block':'none';const s=$(k),u=t-AT[k]+0.3;
[...s.children].forEach((e,i)=>{const p=ease((u-i*0.07)/0.35);if(k!=='hook'){e.style.opacity=p;e.style.translate=`0 ${40*(1-p)}px`}});
s.querySelectorAll('.score').forEach(e=>e.textContent=(e.dataset.sign||'-')+Math.round(e.dataset.n*ease((u-0.9)/1.2))+'%');
s.querySelectorAll('.q').forEach(e=>{const p=k==='hook'?ease((t-DUR[k]*0.45)/0.3):ease((t-AT[k])/0.3);e.style.opacity=p;e.style.translate='0 0';e.style.scale=0.8+0.2*p+0.05*Math.sin(Math.PI*p)});
s.querySelectorAll('.badge').forEach(e=>{const i=+e.dataset.i,x=t-(DUR[k]*0.45+i*0.55),p=cl(x/0.3);
 e.style.opacity=cl(x/0.08);e.style.scale=p<1?1.3-0.3*p*p:1+0.035*Math.sin(t*4+i*2);
 e.style.rotate=(i?1:-1)*(2+1.5*Math.sin(t*2.4+i))+'deg';e.style.boxShadow=`0 0 ${45+30*Math.sin(t*5+i)}px #E8B23D99`;
 e.querySelector('i').style.left=(-120+((Math.max(0,x-0.3)%1.6)/0.6)*(e.offsetWidth+200))+'px'});
s.querySelectorAll('.gone').forEach(e=>{e.style.opacity=1-ease((t-(AT[k]+DUR[k]*0.4))/0.25)});
s.querySelectorAll('.late').forEach(e=>{e.style.opacity=ease((t-(AT[k]+DUR[k]*0.4))/0.25)});
const G=(e,dur)=>ease((u-(+e.dataset.d))/dur);
s.querySelectorAll('.draw').forEach(e=>{e.style.strokeDasharray=1;e.style.strokeDashoffset=1-cl((u-e.dataset.d)/e.dataset.l);e.style.opacity=u>e.dataset.d?1:0});
s.querySelectorAll('svg .fade').forEach(e=>e.style.opacity=G(e,0.5)*(+(e.getAttribute('opacity')||1)));
s.querySelectorAll('.pop').forEach(e=>{const p=cl((u-e.dataset.d)/0.3);e.setAttribute('r',p<=0?0:e.dataset.r*(p+0.5*Math.sin(Math.PI*p)))});
s.querySelectorAll('.pulse').forEach(e=>{const f=(t*0.9)%1;e.setAttribute('r',+e.dataset.r*(1+1.8*f));e.style.opacity=u>2.3?0.5*(1-f):0});
s.querySelectorAll('.grow').forEach(e=>{const h=+e.getAttribute('height'),b=+e.getAttribute('y')+h,p=G(e,0.6);e.style.transformOrigin=`0px ${b}px`;e.style.transform=`scaleY(${p})`});
s.querySelectorAll('.shrink').forEach(e=>{const h=+e.dataset.a+(e.dataset.b-e.dataset.a)*G(e,1.5);e.setAttribute('height',h);e.setAttribute('y',e.dataset.base-h)});
s.querySelectorAll('.slide').forEach(e=>e.style.transform=`translateX(${e.dataset.dx*G(e,1.8)}px)`);
s.querySelectorAll('.num').forEach(e=>{const v=e.dataset.v*G(e,1.8);e.textContent=(e.dataset.pre||'')+v.toFixed(+(e.dataset.dp||0))+(e.dataset.suf||'')});
s.querySelectorAll('.march').forEach(e=>e.style.strokeDashoffset=-t*110);
s.querySelectorAll('.nudge').forEach(e=>{const m=14*Math.abs(Math.sin(t*4));e.style.transform=`translate(${m*e.dataset.x}px,${m*e.dataset.y}px)`});
// the big percentage slams in as the voice says it, shakes, then keeps throbbing
let flash=0;
s.querySelectorAll('.slam').forEach(e=>{const x=t-(AT[k]+DUR[k]*0.5),p=cl(x/0.28),shake=x>0.28&&x<0.8?Math.sin(x*70)*22*(0.8-x):0;
 e.style.opacity=cl(x/0.08);e.style.scale=x<0.28?2.6-1.6*p*p:1+0.05*Math.abs(Math.sin((x-0.28)*5));e.style.translate=`${shake}px 0`;
 if(x>0.26&&x<0.7)flash=0.45*(1-(x-0.26)/0.44)});
$('flash').style.opacity=flash;
s.querySelectorAll('.spin').forEach(e=>e.style.rotate=(t*35)+'deg');
s.querySelectorAll('.face').forEach(e=>e.style.scale=1+0.025*Math.sin(t*3));
s.querySelectorAll('.tri').forEach(e=>{const d=+e.dataset.d,n=+e.dataset.n,p=cl((u-d)/0.4),o=p<1?1+2.7*Math.pow(p-1,3)+1.7*Math.pow(p-1,2):1;
 e.style.opacity=cl(p*3);e.style.scale=Math.max(0,o);e.style.translate=`0 ${11*Math.sin(t*2.6+n*2.1)}px`;e.style.rotate=(3*Math.sin(t*2+n*1.7))+'deg';
 e.querySelector('span').style.scale=1+0.14*Math.abs(Math.sin(t*3.2+n))});
s.querySelectorAll('.ring').forEach(e=>{e.style.opacity=cl((u-1.6)/0.4);e.style.rotate=(t*35)+'deg'});
document.querySelectorAll('.pt').forEach(e=>{const y=((e.dataset.y-t*e.dataset.s)%1900+1900)%1900;e.style.transform=`translate(${+e.dataset.x+18*Math.sin(t+ +e.dataset.y)}px,${y}px)`});
let c=CH[0];for(const g of CH)if(t>=g[0][1]-0.05)c=g;
let now=0;c.forEach((w,i)=>{if(t>=w[1])now=i});$('cap').innerHTML='<span>'+c.map((w,i)=>i===now?'<b>'+w[0]+'</b>':w[0]).join(' ')+'</span>';
$('prog').style.width=(1080*t/END)+'px'}"""


STAR = '<path d="M50 4 L63 36 L97 38 L70 60 L80 94 L50 74 L20 94 L30 60 L3 38 L37 36 Z"/>'
TROPHY = ('<path d="M28 6 H72 V34 C72 52 62 62 55 64 V76 H68 V94 H32 V76 H45 V64 C38 62 28 52 28 34 Z"/>'
          '<path d="M28 14 H8 C8 36 18 46 32 46 V36 C24 36 19 30 18 23 H28 Z M72 14 H92 C92 36 82 46 68 46 V36 C76 36 81 30 82 23 H72 Z"/>')


def badges(p):
    """#1's honours as gold plaques that stamp in one after the other."""
    names = (p.get("badges") or [p["short"].rstrip(".").upper()])[:2]
    width = 460 if len(names) == 2 else 760
    cards = "".join(
        f'<div class="badge" data-i="{i}" style="width:{width}px"><svg viewBox="0 0 100 100" width="104" height="104" '
        f'fill="#0B0D14">{STAR if i == 0 else TROPHY}</svg><b style="font-size:{fit(n, 50, width * 1.45)}px">{n}</b><i></i></div>'
        for i, n in enumerate(names))
    return f'<div class="badges"><small>#1 HAS WON</small><div>{cards}</div></div>'


def screens(d):
    s = SPORTS[d["sport"]]
    third, second, first = d["players"]
    best = d.get("kind") == "best"
    tone, sign = ("#3BD27A", "+") if best else ("#E5534B", "-")
    sils = cutouts(d["sport"], d.get("kind", "worst"))
    today = date.fromisoformat(d["date"])
    kick = lambda t: f'<div class="k">{t}</div>'
    face = lambda i, top, left, size: (f'<div class="face" style="top:{top}px;left:{left}px;width:{size}px;height:{size}px">'
                                       f'<img src="{sils[i]}"></div>')
    logo = logo_of(d["sport"])

    trio = ""
    for n, i, left, top, size, delay in ((3, 0, 70, 800, 272, 0.2), (2, 1, 738, 800, 272, 0.75), (1, 2, 358, 728, 364, 1.3)):
        trio += (f'<div class="tri" data-d="{delay}" data-n="{n}" style="left:{left}px;top:{top}px;width:{size}px;height:{size}px">'
                 f'<div class="disc"><img src="{sils[i]}"><span>?</span></div><b>#{n}</b></div>')
    ring = ('<svg class="ring" style="position:absolute;left:330px;top:700px" width="420" height="420"><circle cx="210" cy="210" '
            'r="200" fill="none" stroke="#E8B23D" stroke-width="6" stroke-dasharray="90 60" opacity=".8"/></svg>')
    stars_only = "All-Stars only. " if d["sport"] == "bithoops" and stars(d["sport"]) else f"The biggest {'rises' if best else 'drops'}. "
    out = {"hook": kick(f"{s['league'].upper()} · {'FORM CHECK' if mid_month(today) else when(today).replace('the ', '').upper()}")
           + f'<h1 style="top:290px;font-size:{fit(s["league"] + " stars", 118, 1500)}px">3 {s["league"]} stars<br>in the <em>{'best' if best else 'worst'}<br>form</em></h1>'
           + trio
           + badges(first)
           + f'<div class="small" style="top:668px;font-size:30px">{stars_only}Injured players left out.</div>' + ring,
           "how": kick("HOW WE MEASURE IT") + f'<h1 style="top:290px;font-size:100px">The <em>{"surge" if best else "drop-off"}</em></h1>'
           + (surge_screen() if best else drop_screen())
           + '<div class="txt card" style="top:1130px;font-size:44px;border-left-color:#DA874C">Recent form <span style="color:#8B91A7">vs</span> season average<p><b style="color:#E8B23D">$10</b> = an average performance</p></div>'}

    for key, rank, i, p in (("p3", 3, 0, third), ("p2", 2, 1, second)):
        claim = p["short"].rstrip(".").upper()
        out[key] = (kick(f"#{rank}") + '<div class="panel"></div>' + face(i, 330, 115, 230)
                    + f'<div class="first" style="left:385px;top:375px;font-size:{fit(claim, 28, 750)}px">{claim}</div>'
                    + f'<div class="name" style="left:382px;top:420px;font-size:{fit(p["name"], 66, 1000)}px">{p["name"]}</div>'
                    + f'<div class="score" data-n="{drop_of(p)}" data-sign="{sign}" style="top:585px;font-size:190px;color:{tone}">0%</div>'
                    + f'<div class="lab" style="top:805px">{"ABOVE" if best else "BELOW"} HIS SEASON AVERAGE</div>'
                    + svg(history(p["values"], p["avg"], tone=tone)))

    made = first.get("shots")
    if made and (made[0] / made[1] >= 0.48 if best else made[0] / made[1] < 0.42):
        out["shoot"] = (kick("NOW #1") + f'<h1 class="num" data-d="0.4" data-v="{made[0]}" data-suf="/{made[1]}" '
                        f'style="top:275px;font-size:180px;text-align:center;color:{tone}">0/{made[1]}</h1>'
                        '<div class="small" style="top:462px;text-align:center;font-size:34px">Shooting, last 3 games</div>' + court(*made))
    else:
        out["shoot"] = (kick("NOW #1") + f'<h1 style="top:300px;font-size:96px;text-align:center">Just how <i>{"good" if best else "bad"}?</i></h1>'
                        + last_games(first["last3"], first["avg"], tone))

    out["rate"] = (kick("HIS NORMAL LEVEL") + '<div class="small" style="top:300px">Season average</div>'
                   f'<h1 class="num" data-d="0.3" data-v="{first["avg"]}" data-pre="$" data-dp="2" style="top:360px;font-size:200px;color:#E8B23D">$0.00</h1>'
                   + league(d["bins"], first["avg"], d["behind"], d["total"]))

    price = first["price"]
    on = 0 if price >= 40 else 1 if price >= 30 else 2 if price >= 20 else 3 if price >= 10 else 4 if price >= 0 else 5
    ladder = "".join(f'<div class="tier{" on" if i == on else ""}" style="border-left-color:{c}"><b style="color:{c}">{n}</b><span>{r}</span></div>'
                     for i, (n, r, c) in enumerate((("All-Time", "$40+", "#F6D97A"), ("Superstar", "$30 to $40", "#4FD1E8"),
                                                    ("Elite", "$20 to $30", "#3BD27A"), ("Good", "$10 to $20", "#E8B23D"),
                                                    ("Poor", "$0 to $10", "#A9AFC6"), ("Bad", "under $0", "#E5534B"))))
    out["now"] = (kick("AND NOW" if best else "HOWEVER") + '<div class="small" style="top:300px">Right now</div>'
                  f'<h1 style="top:360px;font-size:230px;color:#DA874C">{money(price)}</h1>'
                  f'<div style="position:absolute;left:70px;top:680px;width:940px">{ladder}</div>')

    big = "A MASSIVE" if drop_of(first) >= 40 else "A HEFTY"
    out["fall"] = (kick("THE JUMP" if best else "THE FALL")
                   + f'<div class="small slam" style="top:275px;text-align:center;color:#fff;font-size:56px;letter-spacing:10px">{big}</div>'
                   + f'<h1 class="slam" style="top:335px;font-size:220px;line-height:1;text-align:center;color:{tone};text-shadow:0 0 50px {tone}99">{drop_of(first)}%</h1>'
                   + (rise_bars if best else fall_bars)(first["avg"], price)
                   + f'<div class="q" style="top:1320px;font-size:48px;padding:16px">How <em>big</em> is that {"jump" if best else "fall"}?</div>')

    parts = first["name"].split(" ", 1)
    out["who"] = (kick("#1")
                  + f'<div class="face" style="top:330px;left:240px;width:600px;height:600px"><img src="{sils[2]}">'
                  '<div class="gone" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:220px;font-weight:900;text-shadow:0 0 30px #000">?</div></div>'
                  + f'<h1 class="late" style="top:1010px;font-size:{fit(max(parts, key=len), 180, 1500)}px;text-align:center"><em>{"<br>".join(parts)}</em></h1>')

    out["cta"] = (kick("YOUR CALL") + ('<h1 style="top:290px;font-size:120px">Can he<br><i>keep it going?</i></h1>' if best else
                  '<h1 style="top:290px;font-size:120px">Think he\'ll<br><i>bounce back?</i></h1>')
                  + bounce(first["values"], first["avg"], first["name"], best)
                  + f'<div class="logo" style="top:1160px;padding:30px 0"><img src="{logo}"><span>.com</span></div>'
                  + '<div class="small" style="top:1365px;text-align:center;font-size:36px">Play free. In-game currency only.</div>')
    return out


def logo_of(sport):
    import make_graphics as g
    path = ROOT / f"{sport}_long.png"
    data = base64.b64encode(path.read_bytes()).decode() if path.exists() else g.LOGOS[sport]
    return "data:image/png;base64," + data


def page(d, shown, dur, at, end):
    import make_graphics as g
    import reel_video
    import story_reel
    rnd = random.Random(3)
    dots = ""
    for _ in range(45):
        w = rnd.randint(4, 11)
        dots += (f'<i class="pt" data-x="{rnd.randint(0, 1070)}" data-y="{rnd.randint(0, 1900)}" data-s="{rnd.randint(25, 90)}" '
                 f'style="width:{w}px;height:{w}px;opacity:{rnd.uniform(.15, .5):.2f}"></i>')
    chunks = []                                   # captions: a few words at a time, the spoken one highlighted
    for k, text in shown.items():
        words = text.split()
        total, seen, group = sum(len(w) + 1 for w in words), 0, []
        for w in words:
            group.append((w, at[k] + dur[k] * 0.95 * seen / total))
            seen += len(w) + 1
            if len(group) == 4 or w[-1] in ".?!":
                chunks.append(group)
                group = []
        if group:
            chunks.append(group)
    s = SPORTS[d["sport"]]
    day = date.fromisoformat(d["date"])
    body = "".join(f'<div class="s" id="{k}">{v}</div>' for k, v in screens(d).items())
    html = ('<meta charset="utf-8"><style>' + story_reel.fonts() + CSS + '</style>' + body + dots
            + f'<img class="hdr" src="{logo_of(d["sport"])}"><img class="fan" src="data:image/png;base64,{g.FANDOM_LOGO}">'
            + '<div id="cap"></div><div id="prog"></div>'
            + f'<div class="foot">{s["brand"]} values, {day.day} {day:%b %Y}<br>Season average vs current value</div>'
            + '<div id="flash"></div><script>'
            + f"const KEYS={json.dumps(list(shown))},DUR={json.dumps(dur)},AT={json.dumps(at)},CH={json.dumps(chunks)},END={end};"
            + JS + "</script>")
    accent = reel_video.ACCENT[d["sport"]]        # drawn in BitHoops orange: swap it for the other sports
    if d.get("kind") == "best":
        html = html.replace("background:#E5534B;opacity:0", "background:#3BD27A;opacity:0")
    return html.replace("#DA874C", accent)


def make(d, video, cover):
    import numpy as np
    import eleven
    import reel_video
    import story_reel
    from playwright.sync_api import sync_playwright
    SR, FPS = story_reel.SR, story_reel.FPS
    spoken, shown = script(d)
    third, second, first = d["players"]
    voice = {}
    for k, text in spoken.items():
        name = {"p3": third["name"], "p2": second["name"]}.get(k, first["name"])
        # A sport with an approved voice never swaps to the free one on GitHub: any failure stops the run, so nothing
        # posts. (reel_video.narrate would fall back line by line and mix two voices in one video.)
        if eleven.active(d["sport"]) or (os.environ.get("GITHUB_ACTIONS") and d["sport"] in eleven.APPROVED):
            voice.update(eleven.speak({k: text}, name, d["sport"], [])[0])
        else:
            voice.update(reel_video.narrate({"sport": d["sport"], "lines": {k: text}, "name": name, "reuse": []}))
    at, dur, t = {}, {}, 0.1
    for k in spoken:
        dur[k] = len(voice[k]) / SR
        at[k] = t
        t += dur[k] + 0.35
    end = t + 1.8                                 # the arrows keep moving after the last words
    mix = np.zeros(int(end * SR) + SR, np.float32)

    def add(sound, start):
        i = int(max(start, 0) * SR)
        mix[i:i + len(sound)] += sound[:len(mix) - i]

    def sweep(length, f0, f1, decay, vol):
        x = np.arange(int(length * SR)) / SR
        return (vol * np.sin(2 * np.pi * (f0 + f1 * x) * x) * np.exp(-x * decay)).astype(np.float32)

    for k in spoken:
        add(voice[k] / max(np.abs(voice[k]).max(), 1e-4) * 0.88, at[k])
        add(sweep(0.12, 300, 2200, 30, 0.25), at[k] - 0.3)
    for delay in (0.2, 0.75, 1.3):                # a pop as each silhouette lands
        add(sweep(0.14, 420, 900, 26, 0.3), at["hook"] + delay)
    for i in range(len((first.get("badges") or [1])[:2])):      # a hit as each honour stamps in
        add(sweep(0.3, 150, -60, 11, 0.55), at["hook"] + dur["hook"] * 0.45 + i * 0.55 - 0.05)
    add(sweep(0.6, 90, -40, 6, 0.8), at["fall"] + dur["fall"] * 0.5 + 0.26)         # the hit on the percentage
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        html = page(d, shown, dur, at, end)
        (folder / "page.html").write_text(html, encoding="utf-8")
        (folder / "job.json").write_text(json.dumps({"end": end}))
        with wave.open(str(folder / "sound.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((np.clip(mix[:int(end * SR)], -1, 1) * 32767).astype(np.int16).tobytes())
        frames = int(end * FPS)
        workers = max(1, min(4, os.cpu_count() or 1))
        splits = [frames * i // workers for i in range(workers + 1)]
        jobs = [subprocess.Popen([sys.executable, str(ROOT / "story_reel.py"), str(folder), str(a), str(b)])
                for a, b in zip(splits, splits[1:])]
        if any([j.wait() for j in jobs]):
            raise SystemExit("The video could not be made")
        (folder / "list.txt").write_text("".join(f"file 'part{a}.mp4'\n" for a in splits[:-1]))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(folder / "list.txt"),
                        "-i", str(folder / "sound.wav"), "-c:v", "copy", "-af", "loudnorm=I=-15:TP=-1.5", "-ar", "48000",
                        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(video)], check=True)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            view = browser.new_page(viewport={"width": 1080, "height": 1920})
            view.set_content(html)
            view.evaluate("Promise.all([...document.fonts].map(f=>f.load()))")
            view.evaluate(f"render({at['hook'] + dur['hook'] * 0.9})")
            view.screenshot(path=str(cover), type="jpeg", quality=92)
            browser.close()
    return end


# ---------- running ----------

def build():
    output(ready="false", post="false")
    preview = bool(os.environ.get("PREVIEW"))
    now = datetime.now(MELBOURNE)
    today = now.date()
    sport = os.environ.get("SPORT") or "bithoops"
    kind = os.environ.get("KIND") or "worst"
    if not preview:
        if due(today) != sport:
            print(f"{sport}'s video isn't due today, or it isn't switched on yet")
            return
        if posted_today(today, (kind,)):
            print("Already posted today")
            return
    d = gather(sport, today, kind)
    if not d:
        if preview:
            sys.exit("Not enough players fit the rules to make a video")
        print("::warning::No form video today: not enough players fit the rules")
        return
    if not preview and nothing_new(d["latest"], last_posted(sport, kind)):
        print(f"No {sport} games since the last video, so nothing is posted")
        return
    OUT.mkdir(exist_ok=True)
    seconds = make(d, OUT / "reel.mp4", OUT / "cover.jpg")
    first = d["players"][-1]
    (OUT / "caption.txt").write_text(caption(d), encoding="utf-8")
    info = {"at": today.isoformat(), "slot": "pm", "id": first["id"], "name": first["name"], "verdict": "NONE",
            "intro": kind, "closer": None, "format": kind}
    (OUT / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{sport} {kind} form: {', '.join(p['name'] for p in d['players'])}, {seconds:.0f} seconds")
    output(ready="true", post="false" if preview else "true")


if __name__ == "__main__":
    if sys.argv[1] == "due":
        now = datetime.now(MELBOURNE)
        sport = os.environ.get("SPORT") or due(now.date())
        kind = os.environ.get("KIND") or "worst"
        go = bool(sport) and (bool(os.environ.get("PREVIEW"))
                              or (due(now.date()) == sport and not posted_today(now.date(), (kind,))))
        print(f"Form video today: {sport if go else 'none'}")
        output(go="true" if go else "false", sport=sport or "")
    else:
        build()
