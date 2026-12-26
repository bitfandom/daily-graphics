"""BitFooty and BitFutbol data for the Reels, read from the Market page and each player's panel.

(BitHoops has its own reader in reels.py.)
"""
import json
import re
import urllib.request
from datetime import date, datetime, timedelta

import weekly_picks

# team code on the site -> what the voice calls them
AFL = {"ADE": "Crows", "BRL": "Lions", "CAR": "Blues", "COL": "Magpies", "ESS": "Bombers", "FRE": "Dockers",
       "GEE": "Cats", "GCS": "Suns", "GWS": "Giants", "HAW": "Hawks", "MEL": "Demons", "NME": "Kangaroos",
       "PTA": "Power", "RIC": "Tigers", "STK": "Saints", "SYD": "Swans", "WCE": "Eagles", "WBD": "Bulldogs"}
EPL = {"ARS": "Arsenal", "AVL": "Aston Villa", "BOU": "Bournemouth", "BRE": "Brentford", "BHA": "Brighton",
       "BUR": "Burnley", "CHE": "Chelsea", "COV": "Coventry", "CRY": "Crystal Palace", "EVE": "Everton",
       "FUL": "Fulham", "HUL": "Hull", "IPS": "Ipswich", "LEE": "Leeds", "LEI": "Leicester", "LIV": "Liverpool",
       "MCI": "Manchester City", "MUN": "Manchester United", "NEW": "Newcastle", "NFO": "Nottingham Forest",
       "SOU": "Southampton", "SUN": "Sunderland", "TOT": "Tottenham", "WHU": "West Ham", "WOL": "Wolves"}
AFL_INJURIES = "https://www.footyinfo.com/injuries"
EPL_INJURIES = "https://fantasy.premierleague.com/api/bootstrap-static/"

# the figures behind the price chart, read from the chart itself
CHART = """() => {
  const el = document.querySelector('.recharts-line-curve') || document.querySelector('.recharts-surface');
  if (!el) return [];
  let f = el[Object.keys(el).find(k => k.startsWith('__reactFiber'))];
  while (f) {
    const d = f.memoizedProps && f.memoizedProps.data;
    if (Array.isArray(d) && d.length && !('x' in d[0])) return d.map(p => Object.values(p));
    f = f.return;
  }
  return [];
}"""


# ---------- the Market page ----------

def fetch_market(browser, sport):
    store = {"players": {}, "matches": {}, "stats": {}, "settings": {}}
    page = browser.new_page(viewport={"width": 1440, "height": 900})

    def record(response):
        path = response.url.split("?")[0]
        if "/rest/v1/" not in path:
            return
        try:
            body = response.json()
        except Exception:
            return
        table = path.rsplit("/", 1)[1]
        rows = body if isinstance(body, list) else [body]
        if table == "players":
            for r in rows:
                if r.get("id"):
                    store["players"].setdefault(r["id"], {}).update(r)
        elif table == "matches":
            for r in rows:
                if r.get("id") and r.get("match_date"):
                    store["matches"].setdefault(r["id"], {}).update(r)
        elif table == "fc_match_stats":
            for r in rows:
                store["stats"][r["id"]] = r
        elif table == "platform_settings" and rows:
            store["settings"].update(rows[0])

    page.on("response", record)
    open_market(page, sport)
    page.wait_for_timeout(20000)
    weekly_picks.show_average_column(page)
    table = weekly_picks.read_table(page)
    if not table:
        raise SystemExit("The Market table did not load, so nothing was made")
    return page, store, table


def open_market(page, sport):
    page.goto(f"https://{sport}.com/market", wait_until="domcontentloaded")
    page.locator("table tbody tr").first.wait_for(timeout=40000)
    # the welcome tour box sits over the page for first time visitors
    page.add_style_tag(content='div.fixed.inset-0[class*="z-[200]"] { display: none !important; }')


def players_from(sport, store, table):
    ids = {}
    if sport == "bitfooty":
        for p in store["players"].values():
            ids[p["name"]] = p["id"]
    else:
        for x in store["stats"].values():
            ids[x["name"]] = x["player_id"]
    out = []
    for (name, team), row in table.items():
        price, avg = weekly_picks.number(row.get("VALUE")), weekly_picks.number(row.get("SZNAVG"))
        chg = weekly_picks.number(row.get("CHG%"))
        if not name or price is None or chg is None or not avg or avg <= 0:
            continue
        code = (team or "").split()[-1].upper() if team else ""
        out.append({"id": ids.get(name, name), "name": name, "price": price, "avg": avg, "chg": chg,
                    "own": weekly_picks.number(row.get("OWN%")) or 0.0, "abbr": code,
                    "position": row.get("POS") or ""})
    return out


# ---------- one player ----------

def fetch_player(page, sport, name):
    """Price history, last games and the stats of the latest one."""
    open_market(page, sport)
    search = page.get_by_placeholder(re.compile("search", re.I))
    if search.count():
        search.first.fill(name)
    cell = page.locator("table tbody td").filter(has_text=re.compile(rf"^\s*{re.escape(name)}\s*$")).first
    cell.wait_for(timeout=20000)
    cell.dispatch_event("click")
    page.get_by_text(re.compile("last 10 performances", re.I)).wait_for(timeout=20000)
    page.wait_for_timeout(2500)
    chart = page.evaluate(CHART)
    games = performances(page)
    if not games:
        return None
    first = games[0][0]
    page.get_by_text(re.compile(re.escape(first.split(" v ")[0]))).first.dispatch_event("click")
    page.wait_for_timeout(1500)
    history = []
    for point in chart:
        label = next(v for v in point if isinstance(v, str))
        value = next(v for v in point if isinstance(v, (int, float)))
        history.append((label.split("\n")[0].strip(), float(value)))
    return {"history": history, "games": games, "stats": breakdown(page, first)}


def after_heading(page):
    text = page.evaluate("document.body.innerText")
    return re.split("(?i)last 10 performances", text)[-1]


def performances(page):
    """[(label, value)] newest first, e.g. ('2026, R24 v GCS', 26.87) or ('Dec 20, 2026 v ARS', 46.1)."""
    found = re.findall(r"((?:\d{4}, \w+|[A-Z][a-z]{2} \d{1,2}, \d{4})\s+v\s+[A-Z]{2,4})\s+(-?\$-?[\d.]+)",
                       after_heading(page))
    return [(" ".join(label.split()), float(value.replace("$", ""))) for label, value in found]


def breakdown(page, first):
    """{stat name: how many} for the latest game."""
    text = after_heading(page).split("Performance Value")[0]
    pairs = re.findall(r"^\s*([A-Za-z0-9 ]+?)\s*\n\s*([\d.]+)\s*\([+-]?\-?\$", text, re.M)
    return {name.strip().lower(): float(n) for name, n in pairs}


def last_game_lines(sport, game, stats, words):
    """(spoken sentence, caption top, caption bottom)."""
    code = game.split(" v ")[-1].strip()
    team = (AFL if sport == "bitfooty" else EPL).get(code)
    if not team:
        return None
    say_team = f"the {team}" if sport == "bitfooty" else team
    n = lambda key: int(stats.get(key, 0))
    count = lambda k, one, many: f"{words(k)} {one if k == 1 else many}"
    if sport == "bitfooty":
        touches, goals = n("kicks") + n("handballs"), n("goals")
        if not touches and not goals:
            return None
        parts = [count(touches, "disposal", "disposals")] if touches else []
        if goals:
            parts.append("kicked " + count(goals, "goal", "goals"))
        top = f"{touches} disposals" if touches else f"{goals} goal{'s' if goals != 1 else ''}"
        first = "had " + parts[0] if touches else parts[0]
        spoken = f"Last game, against {say_team}, he " + " and ".join([first] + parts[1:]) + "."
    else:
        wanted = [("goals", "goal", "goals"), ("assists", "assist", "assists"), ("saves", "save", "saves"),
                  ("shots on target", "shot on target", "shots on target"),
                  ("key passes", "key pass", "key passes"), ("tackles won", "tackle won", "tackles won")]
        did = [(n(k), one, many) for k, one, many in wanted if n(k)][:2]
        if not did:
            if not n("minutes"):
                return None
            did = [(n("minutes"), "minute", "minutes")]
        spoken = f"Last game, against {say_team}, he had " + " and ".join(count(*d) for d in did) + "."
        top = f"{did[0][0]} {did[0][1] if did[0][0] == 1 else did[0][2]}"
    return spoken, top, f"v {team}"


# ---------- who can be featured ----------

def injured(browser, sport, plain):
    """A test for "is this player on the injury list". No list, no Reel."""
    if sport == "bitfooty":
        page = browser.new_page()
        page.goto(AFL_INJURIES, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        names = {plain(n) for n in page.eval_on_selector_all("table tr td:first-child",
                                                             "e => e.map(x => x.innerText.trim())") if n}
        page.close()
        if len(names) < 5:
            raise SystemExit("The AFL injury list did not load, so nothing was made")
        return lambda name: plain(name) in names

    request = urllib.request.Request(EPL_INJURIES, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        players = json.load(response)["elements"]
    out = [set(plain(f"{p['first_name']} {p['second_name']} {p['web_name']}").split())
           for p in players if p.get("status") != "a"]
    if not players:
        raise SystemExit("The Premier League injury list did not load, so nothing was made")
    return lambda name: any(set(plain(name).split()) <= full for full in out)


def played_last(sport, player, detail, store, today):
    """Did he play his team's most recent game? Only checked for real posts."""
    label = detail["games"][0][0]
    if sport == "bitfutbol":
        day = datetime.strptime(label.split(" v ")[0], "%b %d, %Y").date()
        return (today - day).days <= 8
    found = re.match(r"(\d{4}), R(\d+)", label)
    team = next((p.get("team_id") for p in store["players"].values()
                 if p["name"] == player["name"] and p.get("team_id")), None)
    if not found or not team or int(found[1]) != today.year:
        return False
    mine = [m for m in store["matches"].values() if team in (m.get("home_team_id"), m.get("away_team_id"))]
    if any(m["match_date"][:10] == today.isoformat() and m.get("status") != "completed" for m in mine):
        return False                                       # his price is about to change
    done = [m for m in mine if m.get("status") == "completed" and m.get("season") == today.year]
    if not done:
        return False
    latest = max(done, key=lambda m: m["match_date"])
    return latest["round"] == int(found[2]) and (today - date.fromisoformat(latest["match_date"][:10])) <= timedelta(10)
