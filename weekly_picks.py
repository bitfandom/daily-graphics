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
from statistics import mean, pstdev
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

import make_cards

MIN_GAMES, MAX_DAYS_IDLE = 3, 14       # skips injured and barely used players
PRICE_FLOOR = 3.5                      # players at or below this never appear
BANNED_PRICE = 10.0                    # the starting price: never featured, any sport
REST_WEEKS = 2                         # weeks a featured player sits out
HISTORY = {"bithoops": Path("history.json"), "bitfooty": Path("history_bitfooty.json"),
           "bitfutbol": Path("history_bitfutbol.json")}

# Price and average cut-offs used by the rules. AFL scores sit in a narrower band.
LIMITS = {
    "bithoops": dict(bargain_avg=15, budget_price=5, budget_avg=10, under_price=20, under_avg=25,
                     star=20, freefall=40, freefall_avg=15, gem=15, steady=15, over_price=15, over_avg=10,
                     trap_avg=5, rich_price=25, rich_avg=20, spike=40),
    "bitfooty": dict(bargain_avg=13, budget_price=7, budget_avg=10, under_price=18, under_avg=17,
                     star=17, freefall=15, freefall_avg=13, gem=13, steady=13, over_price=15, over_avg=12,
                     trap_avg=9, rich_price=20, rich_avg=18, spike=15),
    "bitfutbol": dict(bargain_avg=11, budget_price=6, budget_avg=8, under_price=18, under_avg=15,
                      star=14, freefall=25, freefall_avg=10, gem=11, steady=11, over_price=12, over_avg=9,
                      trap_avg=7, rich_price=18, rich_avg=15, spike=40),
}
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
L = dict(LIMITS["bithoops"])          # the limits for the sport being run
IDLE_TEAM_MATCHES = 3                 # AFL: must have played one of his team's last 3
AFL_FINALS = {25: "Wildcard", 26: "Finals 1", 27: "Semi Finals", 28: "Semi Finals",
              29: "Prelim Finals", 30: "Grand Final"}

TOP = max
LOW = min


def rule(action, group, name, reason, where, score, best=TOP):
    return dict(action=action, group=group, name=name, reason=reason,
                where=where, score=score, best=best)


def avg_last(p, n):
    return mean(p["scores"][:n]) if len(p["scores"]) >= n else None


def spread(p):
    return pstdev(p["scores"][:10]) if len(p["scores"]) >= 10 else None


premium = lambda p: p["price"] - p["avg"]
over = lambda p: p["price"] > p["avg"]
B, S = "buy", "sell"

RULES = [
    rule(B, "value", "The Bargain", "Elite output, bargain price", lambda p: p["price"] < 10 and p["avg"] > L["bargain_avg"], lambda p: p["avg"]),
    rule(B, "value", "The Budget Buy", "Cheap and still scoring", lambda p: p["price"] < L["budget_price"] and p["avg"] > L["budget_avg"], lambda p: p["avg"]),
    rule(B, "value", "The Undervalued Star", "Star numbers, lower price", lambda p: p["price"] < L["under_price"] and p["avg"] > L["under_avg"], lambda p: p["avg"]),
    rule(B, "value", "Best Bang for Buck", "Great output for price", lambda p: p["price"] >= 5, lambda p: p["avg"] / p["price"]),
    rule(B, "value", "The Discount", "Trading well below average", lambda p: p["avg"] > p["price"], lambda p: p["avg"] - p["price"]),
    rule(B, "value", "The Half-Price Hero", "Half price, full output", lambda p: p["price"] < 0.5 * p["avg"], lambda p: p["avg"]),
    rule(B, "value", "The Affordable Elite", "Elite scorer under $15", lambda p: p["price"] < 15, lambda p: p["avg"]),
    rule(B, "price", "Buy the Dip", "Big dip, buy now", lambda p: p["price"] > 10 and p["chg"] < 0, lambda p: p["chg"], LOW),
    rule(B, "price", "The Fallen Star", "Star price has fallen", lambda p: p["avg"] > L["star"] and p["chg"] < 0, lambda p: p["chg"], LOW),
    rule(B, "price", "The Hot Hand", "Price is surging", lambda p: p["price"] > 10 and p["chg"] > 0, lambda p: p["chg"]),
    rule(B, "price", "The Breakout", "Cheap and breaking out", lambda p: p["price"] < 10 and p["chg"] > 0, lambda p: p["chg"]),
    rule(B, "price", "The Freefall", "Oversold after big fall", lambda p: p["chg"] < -L["freefall"] and p["avg"] > L["freefall_avg"], lambda p: p["chg"], LOW),
    rule(B, "ownership", "The Hidden Gem", "Barely owned, scoring well", lambda p: p["own"] < 5 and p["avg"] > L["gem"], lambda p: p["avg"]),
    rule(B, "ownership", "The Secret Weapon", "Nobody owns him yet", lambda p: p["own"] == 0, lambda p: p["avg"]),
    rule(B, "ownership", "The Crowd Favourite", "Popular pick with owners", lambda p: p["own"] > 0, lambda p: p["own"]),
    rule(B, "ownership", "The Unpopular Star", "Star few people own", lambda p: p["avg"] > L["star"], lambda p: p["own"], LOW),
    rule(B, "form", "The MVP", "Big score last game", lambda p: p["today"] is not None, lambda p: p["today"]),
    rule(B, "form", "The Discount MVP", "Huge night, small price", lambda p: p["today"] is not None and p["price"] < 15, lambda p: p["today"]),
    rule(B, "form", "The In-Form Player", "Hot over five games", lambda p: avg_last(p, 5) is not None, lambda p: avg_last(p, 5)),
    rule(B, "form", "The Consistent Performer", "Delivers every single game", lambda p: spread(p) is not None and p["avg"] > L["steady"], spread, LOW),
    rule(B, "form", "The Breakout Performance", "Smashed his season average", lambda p: p["avg"] > 0 and p["scores"][0] > p["avg"], lambda p: (p["scores"][0] - p["avg"]) / p["avg"]),

    rule(S, "value", "The Overpriced Player", "Price well above output", lambda p: p["price"] > L["over_price"] and p["avg"] < L["over_avg"], premium),
    rule(S, "value", "The Budget Trap", "Looks cheap, isn't", lambda p: p["price"] > 10 and p["avg"] < L["trap_avg"], premium),
    rule(S, "value", "The Overvalued Star", "Star price, modest output", lambda p: p["price"] > L["rich_price"] and p["avg"] < L["rich_avg"], premium),
    rule(S, "value", "Worst Bang for Buck", "Poor return on price", lambda p: p["price"] >= 5 and over(p), lambda p: p["avg"] / p["price"], LOW),
    rule(S, "value", "The Premium", "Paying a big premium", over, premium),
    rule(S, "value", "The Double-Price Trap", "Double what he's averaging", lambda p: p["price"] >= 5 and p["price"] > 2 * p["avg"], premium),
    rule(S, "value", "The Expensive Underperformer", "Expensive and underdelivering", lambda p: p["price"] > 15 and over(p), lambda p: p["avg"], LOW),
    rule(S, "price", "Sell the Rally", "Sell into the rally", lambda p: p["price"] > 10 and over(p) and p["chg"] > 0, lambda p: p["chg"]),
    rule(S, "price", "The Overheated Star", "Star running too hot", lambda p: p["avg"] > L["star"] and over(p) and p["chg"] > 0, lambda p: p["chg"]),
    rule(S, "price", "The Fading Hot Hand", "Momentum is fading fast", lambda p: p["price"] > 10 and over(p) and p["chg"] < 0, lambda p: p["chg"], LOW),
    rule(S, "price", "The Failed Breakout", "Breakout has stalled", lambda p: p["price"] < 10 and over(p) and p["chg"] < 0, lambda p: p["chg"], LOW),
    rule(S, "price", "The Price Spike", "Spiked too far, fast", lambda p: p["chg"] > L["spike"] and over(p), lambda p: p["chg"]),
    rule(S, "ownership", "The Overcrowded Trade", "Crowded and overpriced", lambda p: p["own"] > 5 and over(p), premium),
    rule(S, "ownership", "The Consensus Trap", "Popular but overpriced", lambda p: p["own"] > 0 and over(p), lambda p: p["own"]),
    rule(S, "ownership", "The Falling Favourite", "Favourite on the slide", lambda p: p["own"] > 0 and p["chg"] < 0 and over(p), lambda p: p["own"]),
    rule(S, "ownership", "The Overhyped Star", "Hype exceeds the output", lambda p: p["own"] > 0 and p["avg"] > L["star"] and over(p), lambda p: p["own"]),
    rule(S, "form", "The Disappointment", "Flopped last time out", lambda p: p["today"] is not None and over(p), lambda p: p["today"], LOW),
    rule(S, "form", "The Expensive Flop", "Big price, big flop", lambda p: p["today"] is not None and p["price"] > 15 and over(p), lambda p: p["today"], LOW),
    rule(S, "form", "The Out-of-Form Player", "Cold over five games", lambda p: avg_last(p, 5) is not None and over(p), lambda p: avg_last(p, 5), LOW),
    rule(S, "form", "The Unreliable Performer", "Too up and down", lambda p: spread(p) is not None and p["avg"] > L["steady"] and over(p), spread),
    rule(S, "form", "The Performance Drop", "Well below usual level", lambda p: p["avg"] > 0 and over(p) and p["scores"][0] < p["avg"], lambda p: (p["avg"] - p["scores"][0]) / p["avg"]),
]


# One sentence per rule for the caption
WHY = {
    "The Bargain": "He averages {avg} but costs only {price}, so you're getting big output on the cheap.",
    "The Budget Buy": "A {avg} average for just {price} frees up cash for your stars.",
    "The Undervalued Star": "He's putting up a {avg} average and still sits at only {price}.",
    "Best Bang for Buck": "A {avg} average at {price} is serious return for your money.",
    "The Discount": "His price of {price} is well under his {avg} average.",
    "The Half-Price Hero": "He's going for less than half of his {avg} average.",
    "The Affordable Elite": "A {avg} average for under $15 is hard to pass up.",
    "Buy the Dip": "His price just dropped {chg}, which could be your window to get in.",
    "The Fallen Star": "He averages {avg} but has fallen {chg}, so back the class to bounce.",
    "The Hot Hand": "His price is up {chg} and you can still jump on at {price}.",
    "The Breakout": "Up {chg} and still under $10, he could be the next big riser.",
    "The Freefall": "Down {chg} despite a {avg} average, which looks like an overreaction.",
    "The Hidden Gem": "Only {own} own him, even though he averages {avg}.",
    "The Secret Weapon": "Nobody owns him yet, and he averages {avg}.",
    "The Crowd Favourite": "He's in {own} of portfolios, so plenty of people are backing him.",
    "The Unpopular Star": "A {avg} average with only {own} ownership is your chance to stand out.",
    "The MVP": "He scored {today} last game day and has all the momentum.",
    "The Discount MVP": "He scored {today} last game day and is still under $15.",
    "The In-Form Player": "He's averaging {last5} over his last five games.",
    "The Consistent Performer": "He averages {avg} and rarely has a shocker.",
    "The Breakout Performance": "His last score of {last} blew past his {avg} average.",
    "The Overpriced Player": "You're paying {price} for a player averaging only {avg}.",
    "The Budget Trap": "At {price} with a {avg} average, he's not the value he looks.",
    "The Overvalued Star": "A {price} price tag is steep for a {avg} average.",
    "Worst Bang for Buck": "A {avg} average is a thin return on {price}.",
    "The Premium": "His {price} price sits well above his {avg} average.",
    "The Double-Price Trap": "He costs more than double his {avg} average.",
    "The Expensive Underperformer": "He's priced at {price} while averaging just {avg}.",
    "Sell the Rally": "Up {chg} and now above his {avg} average, so lock in the gains.",
    "The Overheated Star": "A {chg} jump has pushed him past his {avg} average.",
    "The Fading Hot Hand": "He's dropped {chg} and is still priced above his {avg} average.",
    "The Failed Breakout": "He's slipped {chg} and may have further to fall.",
    "The Price Spike": "A {chg} spike looks too hot to last.",
    "The Overcrowded Trade": "{own} own him at {price}, well above his {avg} average.",
    "The Consensus Trap": "Plenty own him, but {price} is more than his {avg} average.",
    "The Falling Favourite": "Down {chg} and still above his {avg} average, so beat the rush.",
    "The Overhyped Star": "{own} are holding him at a price above his {avg} average.",
    "The Disappointment": "He managed only {today} last game day while priced at {price}.",
    "The Expensive Flop": "A score of {today} doesn't justify a {price} price.",
    "The Out-of-Form Player": "He's averaging just {last5} over his last five games.",
    "The Unreliable Performer": "His scores swing wildly, which is risky at {price}.",
    "The Performance Drop": "His last score of {last} was well below his {avg} average.",
}


def sentence(rule_name, p):
    money = lambda v: f"-${abs(v):.2f}" if v < 0 else f"${v:.2f}"
    recent = p["scores"][:5]
    return WHY[rule_name].format(
        price=money(p["price"]), avg=money(p["avg"]), chg=f"{abs(p['chg']):.1f}%",
        own=f"{p['own']:.1f}%", last=money(p["scores"][0]), last5=money(mean(recent)),
        today=money(p["today"]) if p["today"] is not None else "")


def caption(buys, sells):
    """One caption for the whole carousel, in slide order."""
    blocks = []
    for buy, sell in zip(buys, sells):
        blocks.append(f"BUY: {buy['name']} \u2705\n{buy['caption']}")
        blocks.append(f"SELL: {sell['name']} \U0001F4B0\n{sell['caption']}")
    blocks.append("Who are you backing? Play free at BitFandom.com\nIn-game prices only, no real-money betting.")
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
                    "today": float(games[0]["p"]) if games[0]["d"] == latest and not resting_season else None})
    return out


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
                    "today": mine.get(rounds[0])})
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


def futbol_since(table, lines, weights, season_start):
    kinds = {"ATTACKER": "attacker", "MIDFIELDER": "midfielder", "DEFENDER": "defender", "GK": "goalkeeper"}
    games, club_days, club_of, ids = {}, {}, {}, {}
    for x in sorted(lines, key=lambda x: x["game_date"]):
        if x["game_date"] < season_start:
            continue
        club_days.setdefault(x["club"], set()).add(x["game_date"])
        if x["stats"].get("minutes"):
            kind = weights.get(kinds.get(x["position"], "outfield"), weights["outfield"])
            games.setdefault(x["name"], {})[x["game_date"]] = match_score(x["stats"], kind)
            club_of[x["name"]], ids[x["name"]] = x["club"], x["player_id"]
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
                    "today": mine.get(recent[0])})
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
                    matches[row["id"]] = row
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


def pick(players, action, used, count=3):
    """Random rules, each from a different group where possible, no player twice."""
    owned = any(p["own"] > 0 for p in players)          # no owners yet: skip ownership rules
    rules = [r for r in RULES if r["action"] == action and (owned or r["group"] != "ownership")]
    random.shuffle(rules)
    chosen, groups = [], set()
    for fresh_group_only in (True, False):
        for r in rules:
            if len(chosen) == count:
                return chosen
            if (fresh_group_only and r["group"] in groups) or any(c["rule"] == r["name"] for c in chosen):
                continue
            eligible = [p for p in players if p["id"] not in used and r["where"](p)
                        and round(p["price"], 2) != BANNED_PRICE]
            if not eligible:
                continue
            winner = r["best"](eligible, key=r["score"])
            used.add(winner["id"])
            groups.add(r["group"])
            chosen.append({"id": winner["id"], "rule": r["name"], "name": winner["name"],
                           "price": f"${winner['price']:.2f}", "reason": r["reason"], "caption": sentence(r["name"], winner), "chg": winner["chg"]})
    if len(chosen) < count:
        raise SystemExit(f"Only {len(chosen)} {action} picks qualify, so nothing was made")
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
        page.goto("https://bithoops.com/market", wait_until="domcontentloaded")
        page.wait_for_timeout(30000)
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
            if 0 < (week - date.fromisoformat(day)).days <= 7 * REST_WEEKS for pid in ids}


def main():
    """Make the slides. Returns False if the season is over, so nothing was made."""
    site = sys.argv[1] if len(sys.argv) > 1 else "bithoops"
    if site not in LIMITS:
        raise SystemExit("Use: bithoops, bitfooty or bitfutbol")
    L.update(LIMITS[site])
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
        for name, text in WHY.items():
            WHY[name] = text.replace("last game day", "last match")
    elif site == "bitfooty":
        rows, data, matches, changes = fetch_footy()
        if checking and not in_season(site, today, [m.get("match_date") for m in matches]):
            return False
        players = build_footy(rows, data, changes)
        label, wait = next_round(matches, today)
        if wait is None or wait > 10:
            print("No game in the next 10 days: using the latest prices and form")
        for name, text in WHY.items():
            WHY[name] = text.replace("last game day", "last match")
    else:
        rows, summaries, matches = fetch()
        if checking and not in_season(site, today, [m.get("match_date") for m in matches]):
            return False
        players = build_players(rows, summaries, today)
        label = f"{shown:%b} {shown.day}"
    if not players:
        raise SystemExit("No players are eligible, so nothing was made")
    print(f"{len(players)} players eligible. "
          f"Longest game history: {max(len(p['scores']) for p in players)} games")
    history_file = HISTORY[site]
    history = json.loads(history_file.read_text()) if history_file.exists() else {}
    used = resting(history, week)
    print(f"{len(used)} players resting from the last {REST_WEEKS} weeks")
    buys, sells = pick(players, "buy", used), pick(players, "sell", used)
    for pair in zip(buys, sells):
        for action, c in zip(("BUY", "SELL"), pair):
            print(f"{action:4} {c['name']:26} {c['price']:>7}  {c['rule']}: {c['reason']}")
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
