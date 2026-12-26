"""Pick 3 buys and 3 sells from a site's Market page and make the carousel.

Run:  python weekly_picks.py             (BitHoops)
      python weekly_picks.py bitfooty
      python weekly_picks.py bitfutbol   (needs scrape_all.py in the same folder)
"""
import json
import os
import random
import re
import sys
from pathlib import Path
from datetime import date, datetime, timedelta
from statistics import mean
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

import make_cards

MIN_GAMES, MAX_DAYS_IDLE = 3, 14       # skips injured and barely used players
PRICE_FLOOR = 3.5                      # players at or below this never appear
BANNED_PRICE = 10.0                    # the starting price: never featured, any sport
REST_WEEKS = 4                         # no repeat within a 4 week period
HISTORY = {"bithoops": Path("history.json"), "bitfooty": Path("history_bitfooty.json"),
           "bitfutbol": Path("history_bitfutbol.json")}

# The selection rules: where the price sits against the season average, and the last move
SITES = ("bithoops", "bitfooty", "bitfutbol")
GAP = 0.15                             # "well" above or under the season average (15%)
DIP = 15.0                             # a big fall in the last move (%)
RISE = 0.1                             # a cheap player must also have risen more than this (%)
TOP_CHOICES = 8                        # pick at random from this many of the strongest
STAR_PRICE = 15.0                      # the first card must be a player valued above this
OWNERSHIP_CHANCE = 0.25                # how often a carousel mentions ownership, once at most
LOW_OWNED, HIGH_OWNED = 5.0, 15.0      # % of portfolios
# Not live yet: slides can be previewed, but nothing is posted before this date
LAUNCH = {"bitfooty": date(2027, 3, 1), "bitfutbol": date(2027, 8, 1)}
# (first month, last month) of each season. Posting opens on the 1st of the first month
SEASON_MONTHS = {"bithoops": (10, 6), "bitfooty": (3, 9), "bitfutbol": (8, 5)}
ENOUGH = 30                            # fewer eligible players than this: use last season too


def month_open(site, today):
    first, last = SEASON_MONTHS[site]
    return first <= today.month <= last if first <= last else today.month >= first or today.month <= last


def in_season(site, today, game_days):
    """From the 1st of the opening month until there is no game left to play."""
    if not month_open(site, today):
        return False
    first = SEASON_MONTHS[site][0]
    opened = date(today.year if today.month >= first else today.year - 1, first, 1)
    days = [date.fromisoformat(d[:10]) for d in game_days if d]
    if not any(opened <= d < today for d in days):
        return today.month == first                     # opening month, before the first game
    return any(today <= d <= today + timedelta(days=21) for d in days)
IDLE_TEAM_MATCHES = 3                 # AFL: must have played one of his team's last 3
AFL_FINALS = {25: "Wildcard", 26: "Finals 1", 27: "Semi Finals", 28: "Semi Finals",
              29: "Prelim Finals", 30: "Grand Final"}

def money(value):
    return f"-${abs(value):.2f}" if value < 0 else f"${value:.2f}"


def next_lead():
    """BUY and SELL take turns as the first slide, across all three platforms."""
    record = Path("weekly.json")                  # written when a carousel is posted
    last = json.loads(record.read_text()).get("first") if record.exists() else None
    return "sell" if last == "buy" else "buy"


def pick_cards(players, used, mention, lead="buy"):
    """Buys and sells, dearest first. The first slide is from the lead side, above STAR_PRICE.

    The other side only gets cheaper players, so the lead card stays the dearest of the six.
    If the lead side has nobody expensive enough, the other side goes first.
    """
    USED_LINES.clear()
    for side in (lead, "sell" if lead == "buy" else "buy"):
        other = "buy" if side == "sell" else "sell"
        taken = set(used)
        star = pick(players, side, taken, mention, star=True)
        if star is None:
            continue
        said = any(c["rule"] in ("Hidden Gem", "Crowd Favourite") for c in star)
        top = max(make_cards.value(c) for c in star)
        cheaper = [p for p in players if round(p["price"], 2) < top]
        try:
            rest = pick(cheaper, other, taken, mention and not said)
        except SystemExit:
            continue
        buys, sells = (star, rest) if side == "buy" else (rest, star)
        for cards in (buys, sells):
            cards.sort(key=make_cards.value, reverse=True)
        used.update(taken)
        return buys, sells
    raise SystemExit(f"No player above ${STAR_PRICE:.0f} can lead the post, so nothing was made")


def caption(buys, sells):
    """One caption for the whole carousel, in slide order."""
    blocks = []
    for action, c in make_cards.running_order(buys, sells):
        mark = "\u2705" if action == "buy" else "\U0001F4B0"
        blocks.append(f"{action.upper()}: {c['name']} {mark}\n{c['caption']}")
    blocks.append("Who are you backing? Play free at BitFandom.com\nIn-game prices only, no real money required.")
    return "\n\n".join(blocks)


def build_players(players, summaries, today=None):
    """Join the two feeds and keep only players who are really playing."""
    today = today or datetime.now(ZoneInfo("Australia/Melbourne")).date()
    out = []
    for season in sorted({s["season"] for s in summaries}, reverse=True):
        out = season_players(players, summaries, season, today)
        if len(out) >= ENOUGH:
            break
    return out


def season_players(players, summaries, season, today):
    stats = {s["player_id"]: s for s in summaries if s["season"] == season}
    played = [g["d"] for s in stats.values() for g in s["recent"]]
    if not played:
        return []
    latest = max(played)
    resting_season = (today - date.fromisoformat(latest[:10])).days > 30
    cutoff = "" if resting_season else (date.fromisoformat(latest) - timedelta(days=MAX_DAYS_IDLE)).isoformat()
    out = []
    for info in players:
        s = stats.get(info["id"])
        if not s or not info["is_active"] or s["games_played"] < MIN_GAMES or float(info["current_value"] or 0) <= PRICE_FLOOR:
            continue
        games = sorted((g for g in s["recent"] if g.get("s", season) == season), key=lambda g: g["d"], reverse=True)
        if not games or games[0]["d"] < cutoff:
            continue
        out.append({"id": info["id"], "name": info["name"], "price": float(info["current_value"]),
                    "own": float(info["ownership_pct"] or 0), "avg": float(s["season_avg"]),
                    "chg": float(s["pct_change"] or 0), "scores": [float(g["p"]) for g in games],
                    "today": float(games[0]["p"]) if games[0]["d"] == latest and not resting_season else None,
                    "day": games[0]["d"]})
    return out


def add_hoops_games(players, rows, matches):
    """Who each BitHoops player faced last time out, from the site's fixtures."""
    team_of = {r["id"]: r.get("team_id") for r in rows}
    names = {r["team_id"]: r["teams"]["name"] for r in rows if r.get("team_id") and (r.get("teams") or {}).get("name")}
    abbr_of = {r["id"]: (r.get("teams") or {}).get("abbr") for r in rows}
    full = {(r.get("teams") or {}).get("abbr"): (r.get("teams") or {}).get("name") for r in rows}
    for p in players:
        team = team_of.get(p["id"])
        for m in matches:
            sides = (m.get("home_team_id"), m.get("away_team_id"))
            if team and m.get("match_date") == p.get("day") and team in sides:
                p["game"] = last_game(p["scores"][0], names.get(sides[1 - sides.index(team)]), team == sides[0], "the ")
                break
            abbrs = [(m.get(k) or {}).get("abbr") for k in ("teams_home", "teams_away")]
            if abbr_of.get(p["id"]) in abbrs and (m.get("match_date") or "")[:10] == (p.get("day") or "")[:10]:
                away = abbrs.index(abbr_of[p["id"]]) == 1
                p["game"] = last_game(p["scores"][0], full.get(abbrs[0 if away else 1]), not away, "the ")
                break


def last_game(score, opponent, at_home, the=""):
    """One sentence about the most recent game."""
    if not opponent:
        return None
    venue = ("at home to " if at_home else "away at ") + the + opponent
    return random.choice([f"Last time out, {venue}, he put up a game worth {money(score)}.",
                          f"His latest outing, {venue}, was worth {money(score)}."])


def build_footy(players, data, changes):
    """Join the player list, match history and Market table for AFL."""
    out = []
    for season in sorted({data["matches"][match][0] for _, match, _ in data["perfs"]}, reverse=True):
        out = footy_season(players, data, changes, season)
        if len(out) >= ENOUGH:
            break
    return out


def footy_season(players, data, changes, season):
    team_matches = {}                                   # team id -> rounds it played
    for year, rnd, home, away in data["matches"]:
        if year == season:
            for side in (home, away):
                team_matches.setdefault(data["teams"][side], set()).add(rnd)
    games = {}                                          # player id -> {round: score}
    for who, match, score in data["perfs"]:
        year, rnd = data["matches"][match][:2]
        if year == season:
            games.setdefault(data["players"][who], {})[rnd] = float(score)
    team_of = dict(zip(data["players"], data["playerTeams"]))
    names = {team_of[i["id"]]: i["teams"]["name"] for i in players
             if i["id"] in team_of and (i.get("teams") or {}).get("name")}

    def game_line(who, mine):
        team, rnd = team_of.get(who), max(mine)
        for year, played, home, away in data["matches"]:
            sides = (data["teams"][home], data["teams"][away])
            if year == season and played == rnd and team in sides:
                return last_game(mine[rnd], names.get(sides[1 - sides.index(team)]), team == sides[0])

    out, missing = [], 0
    for info in players:
        mine = games.get(info["id"], {})
        counted = [v for r, v in mine.items() if r > 0]  # the site's average skips Opening Round
        price = float(info["current_value"] or 0)
        rounds = sorted(team_matches.get(team_of.get(info["id"]), ()), reverse=True)
        if (not info["is_active"] or price <= PRICE_FLOOR or len(counted) < MIN_GAMES
                or not any(r in mine for r in rounds[:IDLE_TEAM_MATCHES])):
            continue
        chg = changes.get((info["name"], (info.get("teams") or {}).get("abbr")))
        if chg is None:
            missing += 1
            continue
        out.append({"id": info["id"], "name": info["name"], "price": price,
                    "own": float(info["ownership_pct"] or 0), "avg": mean(counted), "chg": chg,
                    "scores": [mine[r] for r in sorted(mine, reverse=True)],
                    "today": mine.get(rounds[0]), "game": game_line(info["id"], mine)})
    if missing > 0.05 * (missing + len(out)):
        raise SystemExit(f"Could not read the price change for {missing} players from the Market table, "
                         "so nothing was made. Send me this message.")
    return out


def next_round(matches, today):
    """(label for the bubble, days until it starts). No fixture yet means Round 1."""
    ahead = sorted((m["match_date"], m["round"]) for m in matches
                   if m.get("status") != "completed" and (m.get("match_date") or "") >= today.isoformat())
    if not ahead:
        return "R1", None
    day, rnd = ahead[0]
    return AFL_FINALS.get(rnd, f"R{rnd}"), (date.fromisoformat(day) - today).days


def read_table(page):
    """Every row of the Market table as {column: text}, scrolling until no new ones appear."""
    script = """() => {
        const t = document.querySelector('table'); if (!t) return [];
        const heads = [...t.querySelectorAll('thead th')].map(h => h.innerText.replace(/[^A-Za-z%$]/g, '').toUpperCase());
        const rows = [...t.querySelectorAll('tbody tr')];
        const out = rows.map(r => Object.fromEntries([...r.cells].map((c, i) => [heads[i], c.innerText.trim()])));
        if (rows.length) rows[rows.length - 1].scrollIntoView();
        return out; }"""
    found, quiet = {}, 0
    while quiet < 4:
        before = len(found)
        for row in page.evaluate(script):
            found[(row.get("NAME"), row.get("TEAM"))] = row
        quiet = quiet + 1 if len(found) == before else 0
        more = page.get_by_role("button", name=re.compile(r"next|load more|show more", re.I))
        if quiet == 1 and more.count() and more.first.is_enabled():
            more.first.click()
        page.wait_for_timeout(400)
    return found


def number(text):
    """'+$6.50' -> 6.5, '-3.8%' -> -3.8, a dash or blank -> None."""
    try:
        return float(re.sub(r"[$%+,]", "", text).replace("\u2212", "-"))
    except (TypeError, ValueError):
        return None


def read_changes(page):
    """{(name, team): change %} from the Market table."""
    changes = {key: number(row.get("CHG%")) for key, row in read_table(page).items()}
    return {key: value for key, value in changes.items() if value is not None}


def match_score(stats, weights):
    return sum(weights.get(k, 0) * v for k, v in stats.items())


def build_futbol(table, lines, weights):
    """Join the Market table to each player's match stats."""
    newest = date.fromisoformat(max(x["game_date"] for x in lines))
    year = newest.year if newest.month >= 7 else newest.year - 1
    out = futbol_since(table, lines, weights, date(year, 7, 1).isoformat())
    if len(out) < ENOUGH:
        out = futbol_since(table, lines, weights, date(year - 1, 7, 1).isoformat())
    return out


def futbol_game(line, lines):
    """'He had 1 goal and 2 key passes against Chelsea last time out.'"""
    rivals = {x["club"] for x in lines if x.get("game_id") == line.get("game_id")} - {line["club"]}
    if len(rivals) != 1:
        return None
    stats = line["stats"]
    wanted = [("goals", "goal", "goals"), ("assists", "assist", "assists"), ("saves", "save", "saves"),
              ("shotsOnTarget", "shot on target", "shots on target"), ("keyPasses", "key pass", "key passes"),
              ("tacklesWon", "tackle won", "tackles won")]
    did = [f"{stats[k]:g} {one if stats[k] == 1 else many}" for k, one, many in wanted if stats.get(k)][:2]
    if not did:
        did = [f"{stats['minutes']:g} minutes"]
    return f"He logged {' and '.join(did)} against {rivals.pop()} last time out."


def futbol_since(table, lines, weights, season_start):
    kinds = {"ATTACKER": "attacker", "MIDFIELDER": "midfielder", "DEFENDER": "defender", "GK": "goalkeeper"}
    games, club_days, club_of, ids, latest_line = {}, {}, {}, {}, {}
    for x in sorted(lines, key=lambda x: x["game_date"]):
        if x["game_date"] < season_start:
            continue
        club_days.setdefault(x["club"], set()).add(x["game_date"])
        if x["stats"].get("minutes"):
            kind = weights.get(kinds.get(x["position"], "outfield"), weights["outfield"])
            games.setdefault(x["name"], {})[x["game_date"]] = match_score(x["stats"], kind)
            club_of[x["name"]], ids[x["name"]] = x["club"], x["player_id"]
            latest_line[x["name"]] = x               # lines are in date order
    out, computed = [], 0
    for (name, _), row in table.items():
        mine = games.get(name, {})
        price, chg = number(row.get("VALUE")), number(row.get("CHG%"))
        if price is None or chg is None or price <= PRICE_FLOOR or len(mine) < MIN_GAMES:
            continue
        recent = sorted(club_days[club_of[name]], reverse=True)
        if not any(day in mine for day in recent[:IDLE_TEAM_MATCHES]):
            continue
        average = number(row.get("SZNAVG"))       # the site's own figure when shown
        if average is None:
            average, computed = mean(mine.values()), computed + 1
        out.append({"id": ids[name], "name": name, "price": price, "avg": average, "chg": chg,
                    "own": number(row.get("OWN%")) or 0.0,
                    "scores": [mine[d] for d in sorted(mine, reverse=True)],
                    "today": mine.get(recent[0]), "game": futbol_game(latest_line[name], lines)})
    if computed:
        print(f"Note: no SZN AVG on the Market table for {computed} players, so it was worked out from match stats")
    return out


def show_average_column(page):
    """Switch SZN AVG on if the Columns menu has it turned off."""
    heading = page.locator("table thead th", has_text=re.compile(r"(szn|season)\s*avg", re.I))
    if heading.count():
        return
    try:
        page.get_by_role("button", name=re.compile("columns", re.I)).click(timeout=5000)
        page.get_by_text(re.compile(r"^\s*(szn|season)\s*avg", re.I)).last.click(timeout=5000)
        page.keyboard.press("Escape")
        page.wait_for_timeout(1000)
    except Exception:
        pass                                  # not offered: build_futbol works it out


def fetch_futbol():
    lines, model = {}, {}

    def record(response):
        path = response.url.split("?")[0]
        if path.endswith("/rest/v1/fc_match_stats"):
            for row in response.json():
                lines[row["id"]] = row
        elif path.endswith("/rest/v1/fc_global_model"):
            body = response.json()
            model.update((body[0] if isinstance(body, list) else body)["weights"])

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("response", record)
        page.goto("https://bitfutbol.com/market", wait_until="domcontentloaded")
        page.wait_for_timeout(30000)
        page.add_style_tag(content='div.fixed.inset-0[class*="z-[200]"] { display: none !important; }')
        show_average_column(page)
        table = read_table(page)
        browser.close()
    if not lines or not model or not table:
        raise SystemExit("The Market page did not load its data. Try again.")
    print(f"Read {len(table)} players from the Market table and {len(lines)} match stat lines")
    return table, list(lines.values()), model


def next_matchweek():
    """One after the latest matchweek with results on the BitFutbol homepage."""
    import scrape_all
    with sync_playwright() as p:
        browser = p.chromium.launch()
        data = scrape_all.scrape(browser, "bitfutbol", "https://bitfutbol.com")
        browser.close()
    found = re.search(r"(\d+)$", data.get("date") or "")
    if not found:
        raise SystemExit("Could not read the matchweek from the homepage, so nothing was made")
    latest = int(found.group(1))
    finished = latest == 38 and datetime.now(ZoneInfo("Australia/Melbourne")).month in (4, 5, 6)
    return None if finished else f"MW{latest % 38 + 1}"


def fetch_footy():
    players, matches, data = {}, {}, {}

    def record(response):
        path = response.url.split("?")[0]
        if path.endswith("/rest/v1/players"):
            for row in response.json():
                players.setdefault(row["id"], {}).update(row)
        elif path.endswith("/rest/v1/matches"):
            for row in response.json():
                if "match_date" in row:
                    matches.setdefault(row["id"], {}).update(row)
        elif path.endswith("/rpc/get_valuation_dataset"):
            data.update(response.json())

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("response", record)
        page.goto("https://bitfooty.com/market", wait_until="domcontentloaded")
        page.wait_for_timeout(30000)
        page.add_style_tag(content='div.fixed.inset-0[class*="z-[200]"] { display: none !important; }')
        changes = read_changes(page)
        browser.close()
    if not players or not data or not changes:
        raise SystemExit("The Market page did not load its data. Try again.")
    print(f"Read {len(changes)} price changes from the Market table")
    return list(players.values()), data, list(matches.values()), changes


def candidates(players, kind, gap):
    """Players who fit a kind of pick, strongest first."""
    rows = [p for p in players if p["avg"] > 0 and round(p["price"], 2) != BANNED_PRICE]
    if kind == "dip":          # just fallen hard, and not now expensive
        found = [p for p in rows if p["chg"] <= -DIP and p["price"] <= p["avg"] * (1 + GAP)]
        return sorted(found, key=lambda p: p["chg"])
    if kind == "value":        # well under his average and starting to move up
        found = [p for p in rows if p["price"] <= p["avg"] * (1 - gap) and p["chg"] > RISE]
        return sorted(found, key=lambda p: p["avg"] - p["price"], reverse=True)
    found = [p for p in rows if p["price"] > p["avg"] * (1 + gap)]                 # sell
    return sorted(found, key=lambda p: p["price"] - p["avg"], reverse=True)


USED_LINES = set()                     # so one caption doesn't repeat a sentence pattern


def fresh(options):
    """A wording not yet used in this caption."""
    left = [o for o in options if o not in USED_LINES] or options
    chosen = random.choice(left)
    USED_LINES.add(chosen)
    return chosen


def surname(name):
    parts = [w for w in name.split() if w.rstrip(".").lower() not in ("jr", "sr", "ii", "iii", "iv")]
    return " ".join(parts[1:] or parts)


def describe(kind, p, mention_owners):
    """(rule name, words on the slide, caption sentences, whether ownership was used).

    Fun names and facts only: nothing here tells anyone what to do.
    """
    used_owners = False
    if kind == "dip":
        title = fresh(["Big Stumble", "Bargain Bin", "Sudden Slide"])
        reason = f"{title}, down {abs(p['chg']):.1f}% last game"
        lines = [
            "{last} is currently valued at {price} after a {move} slide last time out. Could be a second-chance window.",
            "A {move} drop has {last} sitting at {price} right now. One to keep on the radar.",
            "The market wasn't kind to {last}, who's down {move} and currently valued at {price}. Overreaction or not?",
        ]
    elif kind == "value":
        if mention_owners and p["own"] < LOW_OWNED:
            title, reason, used_owners = "Hidden Gem", "Hidden gem in good form", True
            lines = ["Not many have clocked {last} yet. He's currently valued at {price}, still under his {avg} "
                     "season average, and just rose {move}."]
        else:
            title = fresh(["Value Play", "On the Rise", "Bounce Back"])
            reason = f"{title}, {(1 - p['price'] / p['avg']) * 100:.0f}% under season average"
            lines = [
                "Currently valued at {price}, {last} is still under his {avg} season average, "
                "and his last move was up {move}.",
                "{last} is valued at {price} right now, under a season average of {avg}, after ticking up {move}.",
                "There are signs of life from {last}: up {move} to {price}, with a season average of {avg}.",
            ]
    else:
        above = f"{(p['price'] / p['avg'] - 1) * 100:.0f}%"
        reason_end = f"{above} above season average"
        if mention_owners and p["own"] >= HIGH_OWNED:
            title, used_owners = "Crowd Favourite", True
            lines = ["{own} of portfolios hold {last}, who is currently valued at {price}, "
                     "{above} above his {avg} season average."]
        elif p["chg"] > 0:
            title = fresh(["Riding High", "Fresh Spike", "Running Hot"])
            lines = [
                "Currently valued at {price}, {last} is sitting {above} above his {avg} season average. Is this the peak?",
                "The glow-up is real: {last} is up {move} to {price}, {above} over his {avg} season average.",
                "{last} is on a heater and now valued at {price}, well clear of his {avg} season average. "
                "Worth a think.",
            ]
        else:
            title = fresh(["Cooling Off", "Premium Tag", "Lofty Price"])
            lines = [
                "{last} is currently valued at {price}, which is still {above} above his {avg} season average.",
                "At a current value of {price}, {last} sits {above} higher than his {avg} season average.",
                "The price on {last} hasn't come back to earth: {price} now, with a season average of {avg}.",
            ]
        reason = f"{title}, {reason_end}"
    values = dict(last=surname(p["name"]), price=money(p["price"]), avg=money(p["avg"]),
                  move=f"{abs(p['chg']):.1f}%", own=f"{p.get('own', 0):.1f}%",
                  above=f"{(p['price'] / p['avg'] - 1) * 100:.0f}%")
    text = f"{title}: " + fresh(lines).format(**values)
    if p.get("game"):
        text += " " + p["game"]
    return title, reason, text, used_owners


def pick(players, action, used, mention_owners=False, count=3, star=False):
    """Three players for one side. Buys mix fallen prices with cheap risers."""
    kinds = ["sell"] * count
    if action == "buy":
        kinds = ["dip", "value", random.choice(["dip", "value"])]
        random.shuffle(kinds)
    chosen = []
    for kind in kinds:
        pool = players
        if star and not chosen:                  # the headline player for the first card
            pool = [p for p in players if p["price"] > STAR_PRICE]
        options = []
        # Use the full gap if possible; in a quiet week, accept a smaller one
        for gap in (GAP, GAP / 3, 0.0):
            for wanted in [kind] + [k for k in ("dip", "value") if action == "buy" and k != kind]:
                options = [p for p in candidates(pool, wanted, gap) if p["id"] not in used]
                if options:
                    break
            if options:
                break
        if not options:
            if pool is not players:
                return None                      # no expensive player fits this side
            raise SystemExit(f"Only {len(chosen)} {action} picks qualify, so nothing was made")
        if pool is not players:                  # headline: one of the dearest who qualify
            options = sorted(options, key=lambda p: p["price"], reverse=True)[:5]
        p = random.choice(options[:TOP_CHOICES])
        name, reason, text, mentioned = describe(wanted, p, mention_owners)
        mention_owners = mention_owners and not mentioned
        used.add(p["id"])
        chosen.append({"id": p["id"], "rule": name, "name": p["name"], "price": f"${p['price']:.2f}",
                       "reason": reason, "caption": text, "chg": p["chg"]})
    return chosen


def fetch():
    players, summaries, matches = {}, {}, {}

    def record(response):
        path = response.url.split("?")[0]
        if path.endswith("/rest/v1/players"):
            for row in response.json():
                players.setdefault(row["id"], {}).update(row)
        elif path.endswith("/rest/v1/player_value_summary"):
            for row in response.json():
                summaries[(row["player_id"], row["season"])] = row
        elif path.endswith("/rest/v1/matches"):
            for row in response.json():
                if "match_date" in row:
                    matches[row["id"]] = row

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("response", record)
        for path in ("/", "/market"):
            page.goto("https://bithoops.com" + path, wait_until="domcontentloaded")
            page.wait_for_timeout(25000)
        browser.close()
    if not players or not summaries:
        raise SystemExit("The Market page did not load its data. Try again.")
    return list(players.values()), list(summaries.values()), list(matches.values())


def post_dates(today):
    """(week's Monday, date for the bubble).

    Weekdays use today, so a delayed Monday post shows the day it really runs.
    A weekend run is a preview of next Monday's post.
    """
    if today.weekday() >= 5:
        monday = today + timedelta(days=7 - today.weekday())
        return monday, monday
    return today - timedelta(days=today.weekday()), today


def resting(history, week):
    """Ids of players featured in the previous REST_WEEKS weeks."""
    return {pid for day, ids in history.items()
            if 0 < (week - date.fromisoformat(day)).days < 7 * REST_WEEKS for pid in ids}


def main():
    """Make the slides. Returns False if the season is over, so nothing was made."""
    site = sys.argv[1] if len(sys.argv) > 1 else "bithoops"
    if site not in SITES:
        raise SystemExit("Use: bithoops, bitfooty or bitfutbol")
    today = datetime.now(ZoneInfo("Australia/Melbourne")).date()
    week, shown = post_dates(today)
    checking = bool(os.environ.get("SEASON_CHECK"))      # set by the automatic posting
    if site in LAUNCH and today < LAUNCH[site]:
        print(f"Preview only: {site} is not live until {LAUNCH[site]:%d %B %Y}, so don't post these")
    if site == "bitfutbol":
        players = build_futbol(*fetch_futbol())
        label = next_matchweek()
        if label is None:
            if checking:
                return False
            label = "MW1"
    elif site == "bitfooty":
        rows, data, matches, changes = fetch_footy()
        if checking and not in_season(site, today, [m.get("match_date") for m in matches]):
            return False
        players = build_footy(rows, data, changes)
        label, wait = next_round(matches, today)
        if wait is None or wait > 10:
            print("No game in the next 10 days: using the latest prices and form")
    else:
        rows, summaries, matches = fetch()
        if checking and not in_season(site, today, [m.get("match_date") for m in matches]):
            return False
        players = build_players(rows, summaries, today)
        add_hoops_games(players, rows, matches)
        print(f"Found the last opponent for {sum(bool(p.get('game')) for p in players)} of {len(players)} players")
        label = f"{shown:%b} {shown.day}"
    if not players:
        raise SystemExit("No players are eligible, so nothing was made")
    print(f"{len(players)} players eligible. "
          f"Longest game history: {max(len(p['scores']) for p in players)} games")
    history_file = HISTORY[site]
    history = json.loads(history_file.read_text()) if history_file.exists() else {}
    used = resting(history, week)
    reels = Path(f"history_reels_{site}.json")
    if reels.exists():
        used |= {r["id"] for r in json.loads(reels.read_text(encoding="utf-8"))
                 if (week - date.fromisoformat(r["at"])).days < 7 * REST_WEEKS}
    print(f"{len(used)} players resting from the last {REST_WEEKS} weeks")
    mention = any(p["own"] > 0 for p in players) and random.random() < OWNERSHIP_CHANCE
    buys, sells = pick_cards(players, used, mention, next_lead())
    for action, c in make_cards.running_order(buys, sells):
        print(f"{action.upper():4} {c['name']:26} {c['price']:>7}  {c['reason']}")
    make_cards.make_carousel(site, buys, sells, label)
    # Running again in the same week replaces that week's entry
    history[week.isoformat()] = [c["id"] for c in buys + sells]
    if not os.environ.get("PREVIEW"):
        history_file.write_text(json.dumps(history, indent=2))
    with open(f"picks_{site}.json", "w", encoding="utf-8") as f:
        json.dump({"buy": buys, "sell": sells}, f, indent=2, ensure_ascii=False)
    with open(f"caption_{site}.txt", "w", encoding="utf-8") as f:
        f.write(caption(buys, sells))
    print(f"Saved 7 slides and caption_{site}.txt")
    return True


if __name__ == "__main__":
    main()
