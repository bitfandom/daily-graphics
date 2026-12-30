"""The mystery player Reels, from live data to Instagram. SPORT is bithoops, bitfooty or bitfutbol.

    python reels.py build     pick a player and make the video, cover and caption in reel_out/
    python reels.py publish   post what build made (the files must already be online)
Set PREVIEW=1 to build whatever the time or season, without posting.
"""
import json
import os
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

import post_story
import reel_sports
import worst_form

SITE = os.environ.get("SPORT") or "bithoops"
MELBOURNE = ZoneInfo("Australia/Melbourne")
AUTO_FROM = date(2026, 12, 26)       # scheduled runs are previews only before this date
REST_DAYS = 28                      # nobody appears twice in 4 weeks, Reel or carousel
MIN_PRICE, MIN_GAMES = 6.0, 5
STORY_MIN_PRICE = 4.0               # the story Reel can feature cheaper players
STORY_REPEAT_DAYS = 60              # a story can come round again after this, with a new opening and look
OUT = Path("reel_out")
HISTORY = Path(f"history_reels_{SITE}.json")
CAROUSELS = Path("history.json" if SITE == "bithoops" else f"history_{SITE}.json")
# Sports that may post by themselves. BitFutbol isn't live yet: add "bitfutbol" here when it is
LIVE = {"bithoops", "bitfooty"}
INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"

# name: (on screen line 1, line 2, spoken question). {price} is filled in
# Each opening: (screen line 1, screen line 2, the question).
# The voice says "<This Laker + his latest price change>. <question> Stay tuned to hear what our experts would do."
# No filler sentence in between, and don't repeat a key word from the first sentence.
# Add new lines at the END of a group: the record of what has been used goes by position.
INTROS = {
    "drop": [
        ("Would you", "buy the dip?", "Would you buy the dip on this player?"),
        ("Would you", "pounce now?", "Would you pounce on this player?"),
        ("Would you", "panic sell?", "Would you panic sell this player?"),
        ("Would you", "still hold?", "Would you keep holding this player?"),
        ("Would you", "back a bounce?", "Would you bet on this player to bounce?"),
        ("Would you", "cut him loose?", "Would you cut this player loose?"),
        None,
        None,
    ],
    "rise": [
        ("Would you", "chase the pump?", "Would you chase the pump on this player?"),
        ("Would you", "ride the wave?", "Would you ride the wave with this player?"),
        ("Would you", "take the profit?", "Would you take the profit on this player?"),
        ("Would you", "believe the hype?", "Would you believe the hype around this player?"),
        None,
        ("Would you", "trust it?", "Would you trust this player?"),
        None,
        ("Would you", "lock it in?", "Would you lock in the profit on this player?"),
    ],
    "cheap": [
        ("Would you", "grab him?", "Would you grab this player?"),
        ("Would you", "call this a steal?", "Would you call this player a steal?"),
        ("Would you", "back him?", "Would you back this player?"),
        ("Would you", "get in early?", "Would you get in early on this player?"),
        ("Would you", "sneak him in?", "Would you sneak this player into your portfolio?"),
        ("Would you", "take the risk?", "Would you take a risk on this player?"),
        ("Would you", "go big?", "Would you go big on this player?"),
    ],
    "high": [
        ("Would you", "pay that?", "Would you pay that much for this player?"),
        ("Would you", "buy high?", "Would you buy this player?"),
        ("Is this", "the peak?", "Is this the peak for this player?"),
        ("Would you", "cash out?", "Would you cash out on this player?"),
        ("Would you", "trust him?", "Would you trust this player to hold his value?"),
        ("Would you", "avoid him?", "Would you avoid this player?"),
        ("Would you", "call him overvalued?", "Would you call this player overvalued?"),
    ],
    "flat": [
        ("Would you", "add him?", "Would this player make your portfolio?"),
        ("Would you", "keep him?", "Would you keep this player?"),
        ("Would you", "make a move?", "Would you act on this player?"),
        None,
        ("Would you", "sit tight?", "Would you sit tight with this player?"),
        ("Would you", "make the call?", "Would you buy or sell this player?"),
    ],
    # true of anyone: used when a player's own groups have all been used this week
    "any": [
        None,
        ("Would you", "own him?", "Would you own this player?"),
        ("Would you", "trust him?", "Would you trust this player with your money?"),
        ("Would you", "make your move?", "Would you make a move on this player?"),
        ("Would you", "buy in?", "Would you buy into this player?"),
        ("Would you", "stick or twist?", "Would you stick or twist on this player?"),
        ("Would you", "take him on?", "Would you take a chance on this player?"),
        None,
    ],
}
POSITIONS = {"MID": "MIDFIELDER", "DEF": "DEFENDER", "FWD": "FORWARD", "RUCK": "RUCKMAN", "RUC": "RUCKMAN",
             "GK": "GOALKEEPER", "ATT": "FORWARD", "PG": "GUARD", "SG": "GUARD", "G": "GUARD", "SF": "FORWARD", "PF": "FORWARD", "F": "FORWARD",
             "C": "CENTRE"}

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen").split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def words(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (" " + ONES[n % 10] if n % 10 else "")
    return ONES[n // 100] + " hundred" + (" and " + words(n % 100) if n % 100 else "")


def spoken_money(v):
    dollars, cents = divmod(round(abs(v) * 100), 100)
    text = words(dollars) + (" dollar" if dollars == 1 else " dollars")
    if cents:
        text += " and " + words(cents) + (" cent" if cents == 1 else " cents")
    return ("minus " if v < 0 else "") + text


# ---------- data ----------

def record_feeds(page, store):
    def record(response):
        url = response.url.split("?")[0]
        if "/rest/v1/" not in url:
            return
        try:
            rows = response.json()
        except Exception:
            return
        table = url.rsplit("/", 1)[1]
        if isinstance(rows, list):
            store.setdefault(table, []).extend(rows)
    page.on("response", record)


def fetch_league(browser):
    """Players, season averages and every fixture, from the home and Market pages."""
    store = {}
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    record_feeds(page, store)
    for path in ("/", "/market"):
        page.goto("https://bithoops.com" + path, wait_until="domcontentloaded")
        page.wait_for_timeout(25000)
    players = {}
    for row in store.get("players", []):
        players.setdefault(row["id"], {}).update(row)
    matches = {}
    for m in store.get("matches", []):
        matches.setdefault(m["id"], {}).update(m)
    summaries = store.get("player_value_summary", [])
    if not players or not summaries or not matches:
        raise SystemExit("The site did not load all its data, so nothing was made")
    return page, store, players, summaries, list(matches.values())


def fetch_player(page, store, name):
    """Price history and game stats load when a player is opened."""
    for table in ("player_value_history", "player_match_stats"):
        store.pop(table, None)
    page.goto("https://bithoops.com/market", wait_until="domcontentloaded")
    cell = page.get_by_role("cell", name=name, exact=True).first
    cell.wait_for(timeout=40000)
    page.wait_for_timeout(3000)
    # send the click straight to the row, so a welcome popup over the table can't block it
    cell.dispatch_event("click")
    for _ in range(30):
        if store.get("player_value_history") and store.get("player_match_stats"):
            break
        page.wait_for_timeout(1000)
    page.wait_for_timeout(2000)
    history = [h for h in store.get("player_value_history", []) if h.get("match_date")]
    stats = [s for s in store.get("player_match_stats", []) if s.get("matches")]
    history.sort(key=lambda h: h["match_date"])
    stats.sort(key=lambda s: s["matches"]["match_date"])
    return history, stats


def injured():
    """Names on the public injury report (anything but Probable). No report, no Reel."""
    request = urllib.request.Request(INJURIES, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        report = json.load(response)
    names = {plain(i["athlete"]["displayName"]) for team in report["injuries"] for i in team["injuries"]
             if i.get("status", "").lower() != "probable"}
    if not names:
        raise SystemExit("The injury report came back empty, so nothing was made")
    return names


def plain(name):
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return " ".join(w for w in text.replace(".", "").split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def busy_teams(matches):
    """Teams playing right now or about to, so their prices are about to change."""
    now, out = datetime.now(timezone.utc), set()
    for m in matches:
        tip = m.get("tipoff_time_utc")
        if not tip or m.get("home_score") is not None and m.get("status") != "upcoming" and m.get("status") != "live":
            continue
        start = datetime.fromisoformat(tip.replace("Z", "+00:00"))
        start = start if start.tzinfo else start.replace(tzinfo=timezone.utc)
        if timedelta(minutes=-60) <= now - start <= timedelta(hours=6):
            out.update(x for x in (m.get("home_team_id"), m.get("away_team_id")) if x)
            for side in ("teams_home", "teams_away", "home_team", "away_team"):
                if (m.get(side) or {}).get("abbr"):
                    out.add(m[side]["abbr"])
    return out


# ---------- choosing ----------

def load(path, empty):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else empty


def resting(today):
    recent = lambda day: (today - date.fromisoformat(day[:10])).days < REST_DAYS
    ids = {p["id"] for p in load(HISTORY, []) if recent(p["at"])}
    ids |= {i for day, featured in load(CAROUSELS, {}).items() if recent(day) for i in featured}
    return ids


def verdict(price, avg, changes):
    change = changes[-1]
    sliding = len(changes) >= 3 and all(c < 0 for c in changes[-3:])
    if change <= -15 and price <= 1.15 * avg:
        return "HOLD" if sliding else "BUY"
    if price <= 0.85 * avg and change > 0.1:
        return "BUY"
    if price > 1.15 * avg:
        return "SELL"
    return "HOLD"


def situation(price, avg, change):
    if change <= -8:
        return "drop"
    if change >= 15:
        return "rise"
    if price > 1.15 * avg:
        return "high"
    if price < 0.9 * avg:
        return "cheap"
    return "flat"


# what to call a player from each team without naming him. Teams not listed become "<team> player"
DESCRIPTORS = {name + "s": name for name in (
    "Hawk", "Celtic", "Net", "Hornet", "Bull", "Cavalier", "Maverick", "Nugget", "Piston", "Warrior", "Rocket",
    "Pacer", "Clipper", "Laker", "Buck", "Timberwolve", "Pelican", "Knick", "76er", "Sun", "Trail Blazer", "King",
    "Spur", "Raptor", "Wizard",                                                                       # NBA
    "Crow", "Lion", "Blue", "Magpie", "Bomber", "Docker", "Cat", "Giant", "Demon", "Kangaroo", "Tiger", "Saint",
    "Swan", "Eagle", "Bulldog")}                                                                      # AFL
DESCRIPTORS.update({"Grizzlies": "Grizzly", "Timberwolves": "Timberwolf"})
DESCRIPTORS.update({                                                                  # Premier League
    "Arsenal": "Gunner", "Aston Villa": "Villan", "Bournemouth": "Cherry", "Brentford": "Bee", "Brighton": "Seagull",
    "Chelsea": "Blue", "Coventry": "Sky Blue", "Crystal Palace": "Eagle", "Everton": "Toffee", "Fulham": "Cottager",
    "Hull": "Tiger", "Ipswich": "Tractor Boy", "Leeds": "Peacock", "Liverpool": "Red", "Manchester City": "Citizen",
    "Manchester United": "Red Devil", "Newcastle": "Magpie", "Nottingham Forest": "Tricky Tree",
    "Sunderland": "Black Cat", "Tottenham": "Spur"})


def descriptor(team):
    return DESCRIPTORS.get(team, f"{team} player")          # not "player": the question already says it


def chart_story(history, team):
    """What the price chart shows, naming the team as a clue, e.g.
    "This Laker just shot up twenty four percent in price over his last two games."
    Returns the sentence and how many games it covers."""
    who = f"This {descriptor(team)}"
    values = [float(v) for _, v in history]
    steps = [b - a for a, b in zip(values, values[1:])]
    if not steps:
        return f"{who} is on the move.", 0
    run = 0
    for step in reversed(steps):
        if not step or (step > 0) != (steps[-1] > 0):
            break
        run += 1
    percent = round(abs(values[-1] / values[-1 - run] - 1) * 100) if run else 0
    if not percent:
        flat = 1                          # how many games it has stayed within 2% of today's price
        while flat < len(steps) and abs(values[-2 - flat] - values[-1]) <= 0.02 * abs(values[-1]):
            flat += 1
        span = "game" if flat == 1 else f"{words(flat)} games"
        return f"{who} has barely moved in price in his last {span}.", 1
    if steps[-1] > 0:
        moved = "shot up" if percent >= 10 else "climbed"
    else:
        moved = "dropped" if percent >= 10 else "slipped"
    if run == 1:
        return f"{who} just {moved} {words(percent)} percent in price.", run
    return f"{who} has {moved} {words(percent)} percent in price over {words(run)} games.", run


def choose_intro(kind, price, avg, posted, today):
    """An opening not used on this sport in the last seven days."""
    recent = {x["intro"] for x in posted if (today - date.fromisoformat(x["at"])).days < 7}
    extra = ["high"] if price > 1.15 * avg else ["cheap"] if price < 0.9 * avg else []
    for groups in ([kind], extra, ["any"]):
        free = [(g, i) for g in groups for i, line in enumerate(INTROS[g]) if line and f"{g}{i}" not in recent]
        if free:
            used = [x["intro"] for x in posted]
            age = lambda o: max((n for n, x in enumerate(used) if x == f"{o[0]}{o[1]}"), default=-1)
            return min(free, key=lambda o: (age(o), random.random()))
    raise SystemExit("Every opening has been used this week: add more lines to INTROS")


def candidates(players, summaries, used, hurt, busy, floor=MIN_PRICE):
    season = max(s["season"] for s in summaries)
    stats = {s["player_id"]: s for s in summaries if s["season"] == season}
    out = []
    for p in players.values():
        s = stats.get(p["id"])
        price = float(p.get("current_value") or 0)
        abbr = (p.get("teams") or {}).get("abbr")
        if (not s or not p.get("is_active") or p["id"] in used or s["games_played"] < MIN_GAMES
                or price < floor or price == 10.0 or float(s["season_avg"] or 0) <= 0
                or plain(p["name"]) in hurt or abbr in busy or not s["recent"]):
            continue
        day = max(g["d"] for g in s["recent"])[:10]
        out.append({**p, "price": price, "avg": float(s["season_avg"]), "chg": float(s["pct_change"] or 0),
                    "own": float(p.get("ownership_pct") or 0), "day": day, "abbr": abbr})
    return out


def interest(p):
    return abs(p["chg"]) + 50 * abs(p["price"] / p["avg"] - 1) + p["own"]


def team_games(p, matches):
    """This team's finished games, oldest first."""
    mine = []
    for m in matches:
        sides = [(m.get(k) or {}).get("abbr") for k in ("teams_home", "teams_away")]
        if p["abbr"] in sides and m.get("home_score") is not None and m.get("status") not in ("upcoming", "live"):
            mine.append(m)
    return sorted(mine, key=lambda m: m["match_date"])


# ---------- the script ----------

def nickname(full):
    return "Trail Blazers" if full.endswith("Trail Blazers") else full.split()[-1]


def hoops_detail(history, stats, matches):
    """What the script needs, from the BitHoops data."""
    game = stats[-1]
    match = game["matches"]
    home = game["team_id"] == match["home_team_id"]
    opponent = nickname(match["teams_away" if home else "teams_home"]["name"])
    result = next((m for m in matches if m["id"] == match.get("id") or (
        m.get("match_date") == match["match_date"]
        and (m.get("teams_home") or {}).get("abbr") == match["teams_home"]["abbr"])), None)
    pts = int(game["pts"])
    where = f"at home to the {opponent}" if home else f"away to the {opponent}"
    a1 = f"Last game, {where}, he had {words(pts)} point{'s' if pts != 1 else ''}"
    if result and result.get("home_score") is not None:
        margin = (result["home_score"] - result["away_score"]) * (1 if home else -1)
        own = nickname(match["teams_home" if home else "teams_away"]["name"])
        a1 += f", and the {own} {'won' if margin > 0 else 'lost'} by {words(abs(margin))}."
    else:
        a1 += "."
    team = match["teams_home" if home else "teams_away"]["name"]
    return {"changes": [float(h["pct_change"] or 0) for h in history], "a1": a1,
            "last": float(history[-1]["performance_value"]), "team": nickname(team),
            "history": [(f"{date.fromisoformat(h['match_date'][:10]):%-d %b}", float(h["value"])) for h in history[-5:]],
            "caption": (f"{pts} points", f"{'vs' if home else 'at'} the {opponent}")}


def panel_detail(p, detail):
    """What the script needs, from a BitFooty or BitFutbol player panel."""
    lines = reel_sports.last_game_lines(SITE, detail["games"][0][0], detail["stats"], words)
    team = (reel_sports.AFL if SITE == "bitfooty" else reel_sports.EPL).get(p["abbr"])
    values = [v for _, v in detail["history"]]
    if not lines or not team or len(values) < 4 or abs(values[-1] - p["price"]) > 0.02:
        return None
    changes = [(b - a) / abs(a) * 100 if a else 0.0 for a, b in zip(values, values[1:])]
    changes[-1] = p["chg"]                       # the site's own figure for the latest move
    return {"changes": changes, "a1": lines[0], "caption": (lines[1], lines[2]), "last": detail["games"][0][1],
            "team": team, "history": detail["history"][-5:]}


def roughly(value, poor=False):
    """"over twenty five dollars": the exact figure is on screen, so it isn't read out."""
    if value < 0:
        return "less than nothing"
    if value < 1:
        return "less than a dollar"
    whole = int(value) + 1 if poor else int(value)          # a bad game is rounded up: "under ten dollars"
    money = f"{words(whole)} dollar{'s' if whole != 1 else ''}"
    if poor:
        return f"under {money}"
    return money if round(value - whole, 2) == 0 else f"over {money}"


def build_script(p, d, posted):
    changes = d["changes"]
    price, avg, change = p["price"], p["avg"], changes[-1]
    call = verdict(price, avg, changes)
    kind = situation(price, avg, change)

    group, pick = choose_intro(kind, price, avg, posted, slot_now()[0])
    top, bottom, question = INTROS[group][pick]
    screen = (top, bottom)
    story, covered = chart_story(d["history"], d["team"])

    before = changes[:-1]
    run = 0
    for c in reversed(before):
        if c == 0 or (c > 0) != (before[-1] > 0):
            break
        run += 1
    moved = f"His price {'jumped' if change > 0 else 'fell'} {words(round(abs(change)))} percent"
    if not round(change):
        moved = "His price didn't move"
    if covered == 1:                       # the opening already gave the last move: add something new
        if change > 0 and run >= 3 and before[-1] < 0:
            moved = f"That jump came after {words(run)} straight falls"
        elif before and round(before[-1]):
            moved = f"The game before, his price {'rose' if before[-1] > 0 else 'fell'} {words(round(abs(before[-1])))} percent"
        else:
            moved = "Keep an eye on that"
    if covered == 1 and change > 0 and run >= 3 and before[-1] < 0:
        a2, cap2 = moved + ".", (f"{run} falls", f"then up {change:.0f}%")
    elif change < 0 and len(changes) >= 3 and all(c < 0 for c in changes[-3:]):
        a2, cap2 = moved + ". That's three falls in a row.", ("3 falls", "in a row")
    elif change > 0 and run >= 3 and before[-1] < 0:
        a2, cap2 = moved + f", after {words(run)} straight falls.", (f"{run} falls", f"then up {change:.0f}%")
    elif p["own"] >= 20:
        a2 = moved + f", and {words(round(p['own']))} percent of traders own him."
        cap2 = (f"{p['own']:.1f}% of traders", "own him")
    else:
        a2 = moved + "."
        cap2 = ("Price", f"{'up' if change > 0 else 'down'} {abs(change):.1f}%")

    gap = (price / avg - 1) * 100
    side = "over" if gap >= 0 else "under"
    reason = f"{abs(gap):.0f}% {side} his season average."
    reason += {"BUY": " Buy.", "SELL": " Take the profit.", "HOLD": " Sit tight."}[call]
    if kind == "drop" and call == "BUY":
        reason = f"{abs(change):.0f}% fall last game. Buy the dip."
    spoken_call = {"BUY": "Our experts would buy.", "SELL": "Our experts would sell.",
                   "HOLD": "Our experts would hold."}[call]

    # the opening names his team, so the clue is always his position
    position = re.split(r"[/, -]", p.get("position") or "")[0].upper()
    clue = f"POSITION: {POSITIONS.get(position, position)}"
    caption, closer = post_caption(p, d, posted)

    last = d["last"]
    return {
        "post": caption, "closer": closer,
        "sport": SITE, "code": p.get("abbr") or "", "name": p["name"], "price": price, "season": avg, "last": last, "change": change,
        "verdict": call, "reason": reason, "clue": clue, "screen": screen, "intro": f"{group}{pick}", "kind": kind,
        "history": d["history"],
        "reuse": [question, "Stay tuned to hear what our experts would do.",        # said word for word again and again
                  "Tell us in the comments what you would do.", spoken_call,
                  "Trade your favourite athletes for free at bit fandom dot com."],
        "captions": [(*d["caption"], "accent"), (*cap2, "#2FD17C" if change > 0 else "#E5534B")],
        "lines": {
            "hook": f"{story} {question} Stay tuned to hear what our experts would do.",
            "nums": (f"He's currently valued at {spoken_money(price)}, "
                     + (f"{words(round(abs(gap)))} percent {side}" if round(abs(gap)) else "right on")
                     + f" his season average. His last game was worth {roughly(last, change < 0)}."),
            "a1": d["a1"], "a2": a2,
            "tell": "Tell us in the comments what you would do.",
            "who": f"It's {p['name']}.",
            "call": spoken_call,
            "cta": "Trade your favourite athletes for free at bit fandom dot com.",
        },
    }


CLOSERS = [  # the question that ends a caption; add new ones at the END, as history records them by position
    "It's decision time. What's your move?",
    "Would you back him from here?",
    "Is this one worth your money?",
    "Are you getting in or getting out?",
    "Is there more to come, or is this the top?",
    "Would he make your portfolio?",
    "Bargain or trap? You tell us \U0001F447",
    "What would you do if you owned him?",
    "Do you trust the form?",
    "Are you backing him or walking away?",
    "Where does his price go next?",
    "Smart buy or risky business? \U0001F914",
]


def post_caption(p, d, posted):
    """A short, mystery-safe summary of his form, then a question. Returns (caption, which question)."""
    changes, price, avg = d["changes"], p["price"], p["avg"]
    change, who, pick = changes[-1], f"This {descriptor(d['team'])}", random.choice
    move = f"{abs(change):.0f}%"
    if not round(change):
        lead = pick([f"{who}'s price is holding steady.", f"No real movement for {who[0].lower()}{who[1:]} this time."])
    elif change > 0:
        lead = pick([f"{who}'s price just climbed {move} \U0001F4C8", f"{who} just went up {move} \U0001F4C8",
                     f"A {move} jump for {who[0].lower()}{who[1:]} \U0001F4C8"])
    else:
        lead = pick([f"{who}'s price just dropped {move} \U0001F4C9", f"{who} just went down {move} \U0001F4C9",
                     f"A {move} hit for {who[0].lower()}{who[1:]} \U0001F4C9"])
    run = 0
    for c in reversed(changes):
        if not round(c) or (c > 0) != (change > 0):
            break
        run += 1
    streak = f" That's {words(run)} {'rises' if change > 0 else 'falls'} in a row." if run >= 3 else ""

    stat, against = d["caption"]
    against = re.sub(r"^v ", "against the " if SITE == "bitfooty" else "against ", against)
    game = pick([f"Last time out: {stat} {against}.", f"He's coming off {stat} {against}.",
                 f"His latest game: {stat} {against}."])
    gap = round((price / avg - 1) * 100)
    if gap:
        side = "above" if gap > 0 else "below"
        form = pick([f"He's priced {abs(gap)}% {side} his season average.",
                     f"His price sits {abs(gap)}% {side} his season average."])
    else:
        form = "He's priced right on his season average."

    used = [x.get("closer") for x in posted]
    age = lambda i: max((n for n, x in enumerate(used) if x == i), default=-1)
    closer = min(range(len(CLOSERS)), key=lambda i: (age(i), random.random()))       # the longest unused one
    return (f"{lead}\n\n{streak.strip() + ' ' if streak else ''}{game} {form}\n\n"
            f"{CLOSERS[closer]}\n\nBuy, sell or hold? Drop your call below \U0001F447\n\n"
            "Play free at bitfandom.com. No real money required."), closer


# ---------- running ----------

def slot_now():
    now = datetime.now(MELBOURNE)
    return now.date(), "am" if now.hour < (18 if SITE == "bitfutbol" else 14) else "pm"


def output(**values):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.writelines(f"{k}={v}\n" for k, v in values.items())


def choose(players_found, open_player, posted):
    """Try strong candidates until one has everything a script needs, favouring a different verdict."""
    players_found = [p for p in players_found if p.get("position")]      # the clue needs one
    players_found.sort(key=interest, reverse=True)
    top = players_found[:40]
    random.shuffle(top)
    previous = posted[-1]["verdict"] if posted else None
    chosen, tried = None, 0
    for p in top:
        try:
            detail = open_player(p)
        except Exception as error:                      # try someone else
            print(f"Could not open {p['name']}: {str(error).splitlines()[0]}")
            detail = False
        if detail is None:
            continue                                    # ruled out without opening him
        tried += 1
        if detail:
            script = build_script(p, detail, posted)
            chosen = (p, script)
            if script["verdict"] != previous:
                break
        if (tried >= 4 and chosen) or tried >= 10:
            break
    if not chosen:
        print(f"Candidates: {len(players_found)}, players opened: {tried}")
    return chosen


def pick_hoops(browser, preview, today, posted):
    page, store, players, summaries, matches = fetch_league(browser)
    finished = [m["match_date"] for m in matches if m.get("home_score") is not None]
    upcoming = [m["match_date"] for m in matches if m.get("status") == "upcoming"
                and today - timedelta(days=1) <= date.fromisoformat(m["match_date"][:10]) <= today + timedelta(days=21)]
    if not preview and (not finished or (today - date.fromisoformat(max(finished)[:10])).days > 4 or not upcoming):
        print("No games lately or coming up, so nothing to post")
        return None
    pool = candidates(players, summaries, resting(today), injured(), busy_teams(matches))

    def open_player(p):
        games = team_games(p, matches)
        if not games or p["day"] != games[-1]["match_date"][:10]:
            return None                                 # sat out the team's latest game
        history, stats = fetch_player(page, store, p["name"])
        if len(history) >= 4 and stats and history[-1]["match_date"][:10] == p["day"]:
            return hoops_detail(history, stats, matches)
        return False

    chosen = choose(pool, open_player, posted)
    if not chosen:
        page.screenshot(path=f"{SITE}_reels.png")
        raise SystemExit("No suitable player found, so nothing was made")
    return chosen


def pick_panel(browser, preview, today, posted):
    page, store, table = reel_sports.fetch_market(browser, SITE)
    if not preview and store["settings"].get("trading_disabled"):
        print("Trading is switched off on the site, so prices aren't moving. Nothing to post")
        return None
    used, hurt = resting(today), reel_sports.injured(browser, SITE, plain)
    names_used = {plain(x["name"]) for x in posted if (today - date.fromisoformat(x["at"])).days < REST_DAYS}
    pool = [p for p in reel_sports.players_from(SITE, store, table)
            if p["price"] >= MIN_PRICE and p["price"] != 10.0 and p["id"] not in used
            and plain(p["name"]) not in names_used and not hurt(p["name"])]

    def open_player(p):
        detail = reel_sports.fetch_player(page, SITE, p["name"])
        if not detail or len(detail["games"]) < MIN_GAMES:
            return False
        if not preview and not reel_sports.played_last(SITE, p, detail, store, today):
            return False
        return panel_detail(p, detail) or False

    chosen = choose(pool, open_player, posted)
    if not chosen:
        if not preview:                                 # normal between rounds and off season
            print("Nobody has a fresh enough game, so nothing to post")
            return None
        page.screenshot(path=f"{SITE}_reels.png")
        raise SystemExit("No suitable player found, so nothing was made")
    return chosen


# Days with something else already posting: Monday (carousel), Tuesday (Tuesday Targets), Friday (The Fandom Table).
# The best and worst form video days are covered by worst_form.stand_down.
BUSY_DAYS = (0, 1, 4)                  # 0 is Monday


def daily_only(posted):
    """Past daily Reels, leaving out the best and worst form videos."""
    return [x for x in posted if x.get("format") not in ("worst", "best")]


def next_format(posted):
    """The story Reel and the mystery player Reel take turns, going by what was actually posted last."""
    wanted = (os.environ.get("FORMAT") or "auto").strip()
    if wanted != "auto":
        return wanted
    if SITE != "bithoops" or (posted and posted[-1].get("format") == "story"):
        return "classic"
    return "story"


def ticker(players, summaries, hide):
    """The strip of prices along the top: the dearest players, leaving out the mystery one."""
    moves = {s["player_id"]: float(s["pct_change"] or 0) for s in summaries}
    top = sorted((p for p in players.values() if p.get("is_active") and p["id"] != hide),
                 key=lambda p: -float(p.get("current_value") or 0))[:10]
    return [(p["name"].split()[-1].upper(), float(p["current_value"]), moves.get(p["id"], 0.0)) for p in top]


def pick_story(browser, preview, today, posted):
    """A player with a story who is fit, has just played and is a clear buy or sell. None if there isn't one."""
    import story_reel
    told = [x["story"] for x in posted if x.get("story")]
    recent = {x["story"] for x in posted if x.get("story")
              and (today - date.fromisoformat(x["at"])).days < STORY_REPEAT_DAYS}
    bank = {plain(s["player"]): {**s, "told": told.count(s["key"])}
            for s in story_reel.stories() if s["key"] not in recent}
    page, store, players, summaries, matches = fetch_league(browser)
    finished = [m["match_date"] for m in matches if m.get("home_score") is not None]
    if not preview and (not finished or (today - date.fromisoformat(max(finished)[:10])).days > 4):
        return None
    pool = [p for p in candidates(players, summaries, resting(today), injured(), busy_teams(matches), STORY_MIN_PRICE)
            if plain(p["name"]) in bank]
    print(f"Story players fit to use today: {', '.join(p['name'] for p in pool) or 'none'}")
    for p in sorted(pool, key=lambda p: (bank[plain(p["name"])]["told"], -interest(p))):   # new stories first
        try:
            games = team_games(p, matches)
            if not games or p["day"] != games[-1]["match_date"][:10]:
                continue                                       # sat out the team's latest game
            history, stats = fetch_player(page, store, p["name"])
            if not stats or history[-1]["match_date"][:10] != p["day"]:
                continue
            d = story_reel.detail(p, history, stats)
        except Exception as error:
            print(f"Could not open {p['name']}: {str(error).splitlines()[0]}")
            continue
        if d:
            return p, bank[plain(p["name"])], d, ticker(players, summaries, p["id"])
        print(f"{p['name']}: not a clear buy or sell today")
    return None


def build_story(preview, today, slot, posted):
    """Make the story Reel. False means nobody suits today, so the other Reel should be made instead."""
    import story_reel
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        chosen = pick_story(browser, preview, today, posted)
        browser.close()
    if not chosen:
        return False
    p, story, d, strip = chosen
    OUT.mkdir(exist_ok=True)
    seconds, lines = story_reel.make(story, d, strip, OUT / "reel.mp4", OUT / "cover.jpg")
    (OUT / "caption.txt").write_text(story_reel.caption(story, d), encoding="utf-8")
    info = {"at": today.isoformat(), "slot": slot, "id": p["id"], "name": p["name"], "verdict": d["verdict"],
            "intro": "story", "closer": None, "format": "story", "story": story["key"]}
    (OUT / "info.json").write_text(json.dumps({**info, "lines": lines}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{p['name']}: story Reel, {d['verdict']}, {seconds:.0f} seconds" + (" (preview only)" if preview else ""))
    output(ready="true", post="false" if preview else "true")
    return True


def build():
    import reel_video
    import weekly_picks
    output(ready="false", post="false")
    preview = bool(os.environ.get("PREVIEW"))
    scheduled = os.environ.get("GITHUB_EVENT_NAME") == "schedule"
    today, slot = slot_now()
    posted = load(HISTORY, [])
    launch = weekly_picks.LAUNCH.get(SITE)
    if not preview and (SITE not in LIVE or (launch and today < launch)):
        if scheduled:
            print(f"{SITE} isn't posting yet")
            return
        print(f"{SITE} isn't posting yet, so this is a preview")
        preview = True
    if not preview:
        if today < AUTO_FROM and scheduled:
            preview = True
        elif any(x["at"] == today.isoformat() for x in posted):   # one Reel a day
            print("Today's Reel has already been posted")
            return
        elif scheduled and today.weekday() in BUSY_DAYS:
            print("Something else posts today, so no daily Reel")
            return
    if not preview and not weekly_picks.month_open(SITE, today):
        print("Off season")
        return
    if not preview and worst_form.stand_down(datetime.now(MELBOURNE)):     # one Reel a day
        print("The month-end video has today, so no daily Reel")
        return

    style = next_format(daily_only(posted))
    if style == "story" and SITE == "bithoops":
        try:
            if build_story(preview, today, slot, posted):
                return
            if preview and os.environ.get("FORMAT") == "story":
                sys.exit("No story player is a clear buy or sell today. Try the story preview again after the next games")
            print("No story player suits today, so making the mystery player Reel instead")
        except (Exception, SystemExit) as error:
            if preview:
                raise                                   # a test run should show what went wrong
            print(f"::warning::The story Reel failed, so the mystery player Reel was made instead: {error}")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        chosen = (pick_hoops if SITE == "bithoops" else pick_panel)(browser, preview, today, posted)
        browser.close()
    if not chosen:
        return

    p, script = chosen
    OUT.mkdir(exist_ok=True)
    seconds = reel_video.make(script, OUT / "reel.mp4", OUT / "cover.jpg")
    (OUT / "caption.txt").write_text(script["post"], encoding="utf-8")
    info = {"at": today.isoformat(), "slot": slot, "id": p["id"], "name": p["name"],
            "verdict": script["verdict"], "intro": script["intro"], "closer": script["closer"], "format": "classic"}
    (OUT / "info.json").write_text(json.dumps({**info, "lines": script["lines"]}, indent=2, ensure_ascii=False),
                                   encoding="utf-8")
    print(f"{p['name']}: {script['verdict']}, {seconds:.0f} seconds" + (" (preview only)" if preview else ""))
    output(ready="true", post="false" if preview else "true")


def publish():
    info = json.loads((OUT / "info.json").read_text(encoding="utf-8"))
    token = os.environ.get("IG_TOKEN", "").strip()
    user = os.environ.get("IG_USER_ID", "").strip()
    if not token or not user:
        sys.exit("IG_TOKEN or IG_USER_ID is missing from your repository secrets")
    base = os.environ["MEDIA_BASE"]
    for name in ("reel.mp4", "cover.jpg"):
        for attempt in range(10):
            try:
                urllib.request.urlopen(f"{base}/{name}", timeout=60).close()
                break
            except urllib.error.URLError:
                time.sleep(10)
        else:
            sys.exit(f"{name} isn't online. Is the repository public?")
    container = post_story.call(f"{user}/media", token, data={
        "media_type": "REELS", "video_url": f"{base}/reel.mp4", "cover_url": f"{base}/cover.jpg",
        "caption": (OUT / "caption.txt").read_text(encoding="utf-8"),
        "share_to_feed": "false",                      # Reels tab only, not the main grid
    })["id"]
    for _ in range(60):
        status = post_story.call(container, token, params={"fields": "status_code,status"})
        if status.get("status_code") == "FINISHED":
            break
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            sys.exit(f"Instagram could not process the video: {status.get('status')}")
        time.sleep(10)
    else:
        sys.exit("Instagram was still processing after 10 minutes. Nothing was posted.")

    # Record first: if the connection drops mid-publish, skip rather than double post
    record = load(HISTORY, [])
    record.append({k: info[k] for k in ("at", "slot", "id", "name", "verdict", "intro", "closer", "format", "story")
                   if k in info})
    HISTORY.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        post_story.call(f"{user}/media_publish", token, data={"creation_id": container})
    except SystemExit:
        record.pop()
        HISTORY.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        raise
    print(f"Posted the {info['name']} Reel")


if __name__ == "__main__":
    {"build": build, "publish": publish}[sys.argv[1]]()
