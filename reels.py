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

SITE = os.environ.get("SPORT") or "bithoops"
MELBOURNE = ZoneInfo("Australia/Melbourne")
AUTO_FROM = date(2026, 12, 26)       # scheduled runs are previews only before this date
REST_DAYS = 28                      # nobody appears twice in 4 weeks, Reel or carousel
MIN_PRICE, MIN_GAMES = 8.0, 5
OUT = Path("reel_out")
HISTORY = Path(f"history_reels_{SITE}.json")
CAROUSELS = Path("history.json" if SITE == "bithoops" else f"history_{SITE}.json")
# Sports that may post by themselves. BitFutbol isn't live yet: add "bitfutbol" here when it is
LIVE = {"bithoops", "bitfooty"}
INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"

# name: (on screen line 1, line 2, spoken question). {price} is filled in
INTROS = {
    "drop": [
        ('Would you', 'buy the dip?', "He's dropped sharply since last game. Would you buy the dip on this player?"),
        ('Should you', 'pounce now?', 'His price just slid. Should you pounce while this player is cheaper?'),
        ('Would you', 'panic sell?', 'After one bad game, would you panic sell this player?'),
        ('Should you', 'still hold?', 'He just took a big hit. Should you still hold this player?'),
        ('Would you', 'back a bounce?', "He's coming off a fall. Would you back this player to bounce back?"),
        ('Should you', 'cut him loose?', 'He went backwards last game. Should you cut this player loose?'),
        ('Would you', 'stay loyal?', 'He let his owners down last game. Would you stay loyal to this player?'),
        ('Would you', 'catch the knife?', 'His value just tumbled. Would you try to catch this player on the way down?'),
    ],
    "rise": [
        ('Should you', 'chase the pump?', 'He just had a big rise. Should you chase the pump on this player?'),
        ('Would you', 'ride the wave?', 'He just shot up. Would you ride the wave with this player?'),
        ('Should you', 'take the profit?', 'His price just jumped. Should you take the profit on this player?'),
        ('Should you', 'believe the hype?', 'Everyone loves a big night. Should you believe the hype around this player?'),
        ('Would you', 'jump on?', 'His price is climbing. Would you jump on this player now?'),
        ('Should you', 'trust it?', 'He just had a monster game. Should you trust this player?'),
        ('Would you', 'hop on?', 'The bandwagon is filling up. Would you hop on this player?'),
        ('Should you', 'lock it in?', "He's just made his owners money. Should you lock in the profit on this player?"),
    ],
    "cheap": [
        ('Would you', 'grab him?', "He's going for less than usual. Would you grab this player?"),
        ('Would you', 'call this a steal?', 'He looks cheap on paper. Would you call this player a steal?'),
        ('Should you', 'back him?', "He's priced below his average. Should you back this player?"),
        ('Would you', 'get in early?', "He's still below his usual level. Would you get in early on this player?"),
        ('Should you', 'sneak him in?', "He's under his season average. Should you sneak this player into your team?"),
        ('Would you', 'take the risk?', "He's cheaper than usual, but is there a reason? Would you take a risk on this player?"),
        ('Should you', 'load up?', "He's sitting below his season average. Should you load up on this player now?"),
    ],
    "high": [
        ('Would you', 'pay {price}?', "He's priced well above his season average. Would you pay that much for this player?"),
        ('Should you', 'buy high?', 'His price is flying high. Should you really buy this player now?'),
        ('Would you', 'sell at the peak?', "He's sitting above his usual level. Would you sell this player at the peak?"),
        ('Would you', 'cash out?', 'His owners are sitting pretty. Would you cash out on this player?'),
        ('Should you', 'trust him?', "He's well above his average. Should you trust this player to stay there?"),
        ('Should you', 'avoid him?', 'He looks expensive right now. Should you avoid this player?'),
        ('Would you', 'call him overpriced?', 'He costs more than usual right now. Would you call this player overpriced?'),
    ],
    "flat": [
        ('Should he', 'make your team?', 'This one is a tough call. Should this player make your team?'),
        ('Would you', 'keep him?', 'Not much between buying and selling here. Would you keep this player?'),
        ('Should you', 'make a move?', 'His price is near his average. Should you make a move on this player?'),
        ('Would you', 'wait and see?', 'No obvious answer on this one. Would you wait and see on this player?'),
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


def candidates(players, summaries, used, hurt, busy):
    season = max(s["season"] for s in summaries)
    stats = {s["player_id"]: s for s in summaries if s["season"] == season}
    out = []
    for p in players.values():
        s = stats.get(p["id"])
        price = float(p.get("current_value") or 0)
        abbr = (p.get("teams") or {}).get("abbr")
        if (not s or not p.get("is_active") or p["id"] in used or s["games_played"] < MIN_GAMES
                or price < MIN_PRICE or price == 10.0 or float(s["season_avg"] or 0) <= 0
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
        a1 += f", and his side {'won' if margin > 0 else 'lost'} by {words(abs(margin))}."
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


def build_script(p, d, posted):
    changes = d["changes"]
    price, avg, change = p["price"], p["avg"], changes[-1]
    call = verdict(price, avg, changes)
    kind = situation(price, avg, change)

    used = [x["intro"] for x in posted]
    options = list(range(len(INTROS[kind])))
    age = lambda i: max((n for n, x in enumerate(used) if x == f"{kind}{i}"), default=-1)
    pick = min(options, key=lambda i: (age(i), random.random()))
    top, bottom, question = INTROS[kind][pick]
    screen = (top, bottom.format(price=f"${price:.2f}"))

    before = changes[:-1]
    run = 0
    for c in reversed(before):
        if c == 0 or (c > 0) != (before[-1] > 0):
            break
        run += 1
    moved = f"His price {'jumped' if change > 0 else 'fell'} {words(round(abs(change)))} percent"
    if not round(change):
        moved = "His price didn't move"
    if change < 0 and len(changes) >= 3 and all(c < 0 for c in changes[-3:]):
        a2, cap2 = moved + ". That's three falls in a row.", ("3 falls", "in a row")
    elif change > 0 and run >= 3 and before[-1] < 0:
        a2, cap2 = moved + f", after {words(run)} straight falls.", (f"{run} falls", f"then up {change:.0f}%")
    elif p["own"] >= 20:
        a2 = moved + f", and {words(round(p['own']))} percent of traders own him."
        cap2 = (f"{p['own']:.1f}% of traders", "own him")
    else:
        swings = sum((a > 0) != (b > 0) for a, b in zip(changes[-6:], changes[-5:]))
        shape = " It's been a bumpy ride." if swings >= 3 else ""
        a2 = moved + "." + shape
        cap2 = ("Price", f"{'up' if change > 0 else 'down'} {abs(change):.1f}%")

    gap = (price / avg - 1) * 100
    side = "above" if gap >= 0 else "below"
    reason = f"{abs(gap):.0f}% {side} his season average."
    reason += {"BUY": " Buy.", "SELL": " Take the profit.", "HOLD": " Sit tight."}[call]
    if kind == "drop" and call == "BUY":
        reason = f"{abs(change):.0f}% fall last game. Buy the dip."
    spoken_call = {"BUY": "Our experts would buy.", "SELL": "Our experts would sell.",
                   "HOLD": "Our experts would hold."}[call]

    by_position = len(posted) % 2 == 0
    position = re.split(r"[/, -]", p.get("position") or "")[0].upper()
    position = POSITIONS.get(position, position)
    by_position = by_position and bool(position)
    clue = f"POSITION: {position}" if by_position else f"TEAM: {d['team'].upper()}"

    last = d["last"]
    return {
        "sport": SITE, "name": p["name"], "price": price, "season": avg, "last": last, "change": change,
        "verdict": call, "reason": reason, "clue": clue, "screen": screen, "intro": f"{kind}{pick}",
        "history": d["history"],
        "captions": [(*d["caption"], "accent"), (*cap2, "#2FD17C" if change > 0 else "#E5534B")],
        "lines": {
            "hook": f"{question} Stick around to see what our experts would do.",
            "nums": (f"He's {spoken_money(price)}, {words(round(abs(gap)))} percent {side} his season average "
                     f"of {spoken_money(avg)}. His last game was worth {spoken_money(last)}."),
            "a1": d["a1"], "a2": a2,
            "tell": "Tell us in the comments what you would do.",
            "who": f"It's {p['name']}.",
            "call": spoken_call,
            "cta": "Trade your favourite athletes for free at bit fandom dot com.",
        },
    }


def post_caption(kind):
    first = {
        "drop": "His price just took a hit \U0001F4C9 and now it's decision time.",
        "rise": "His price just went \U0001F4C8 and now it's decision time.",
        "high": "This price is getting spicy \U0001F336\uFE0F so what's the move?",
        "cheap": "Going cheap or cheap for a reason? \U0001F440",
        "flat": "A proper coin flip this one \U0001FA99",
    }[kind]
    return (f"{first}\n\nBuy, sell or hold? Drop your call below \U0001F447 then stick around for the reveal.\n\n"
            "Play free at bitfandom.com. No real money required.")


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
        elif any(x["at"] == today.isoformat() and x["slot"] == slot for x in posted):
            print("This slot has already been posted")
            return
    if not preview and not weekly_picks.month_open(SITE, today):
        print("Off season")
        return

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        chosen = (pick_hoops if SITE == "bithoops" else pick_panel)(browser, preview, today, posted)
        browser.close()
    if not chosen:
        return

    p, script = chosen
    OUT.mkdir(exist_ok=True)
    seconds = reel_video.make(script, OUT / "reel.mp4", OUT / "cover.jpg")
    (OUT / "caption.txt").write_text(post_caption(script["intro"].rstrip("0123456789")), encoding="utf-8")
    info = {"at": today.isoformat(), "slot": slot, "id": p["id"], "name": p["name"],
            "verdict": script["verdict"], "intro": script["intro"]}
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
    record.append({k: info[k] for k in ("at", "slot", "id", "name", "verdict", "intro")})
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
