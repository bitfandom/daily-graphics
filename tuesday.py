"""Tuesday Targets: the weekly text message Reel with The Expert's three picks.

    python tuesday.py build     pick three players and make the video, cover and caption in reel_out/
    python tuesday.py publish   post what build made (the files must already be online)
Set PREVIEW=1 to build any day without posting.

Picks come from whichever sports are in season, using the same sums the sites use for
Breakeven, Proj % and Proj $. Only public data is read, so no login is needed.
"""
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from playwright.sync_api import sync_playwright

MELBOURNE = ZoneInfo("Australia/Melbourne")
OUT = Path("reel_out")
HISTORY = Path("history_targets.json")
LIVE = ["bithoops", "bitfooty"]            # add "bitfutbol" when you want it in the Reel
START = {"bithoops": date(2026, 12, 29), "bitfooty": date(2027, 3, 1), "bitfutbol": date(2027, 8, 1)}
MIN_GAMES = {"bithoops": 5, "bitfooty": 3}  # games this season before a player can be picked
PRICE_WEIGHTS = {"bithoops": [.3, .25, .2, .15, .1], "bitfooty": [.25, .2, .16, .12, .1, .08, .05, .04]}
FORM_WEIGHTS = [.145, .135, .125, .115, .105, .095, .085, .075, .065, .055]
FILTERS = {"be": (6, 10), "pct": (7, 10), "net": (6, 10)}    # (value over, season average over)


# ---------- the sites' own sums ----------

def rounded(x):
    return math.floor(x * 100 + 0.5) / 100          # the same rounding the website uses


def forecast(sport, scores, price):
    """scores: newest first. Returns (projected score, projected price, breakeven)."""
    if len(scores) >= 10:
        score = sum(s * w for s, w in zip(scores, FORM_WEIGHTS))
    else:
        weights = [len(scores) - i + 1 for i in range(len(scores))]
        score = sum(s * w / sum(weights) for s, w in zip(scores, weights))
    w = PRICE_WEIGHTS[sport]
    rest = sum((scores[i - 1] if i - 1 < len(scores) else 10) * w[i] for i in range(1, len(w)))
    projected = rounded(rounded(score) * w[0] + rest)
    if sport == "bithoops":
        projected = max(3, projected)
    return rounded(score), projected, rounded((price - rest) / w[0])


# ---------- data ----------

class Site:
    """The public data behind one website."""

    def __init__(self, browser, sport):
        context = browser.new_context()
        page = context.new_page()
        with page.expect_request(lambda r: "/rest/v1/" in r.url and "apikey" in r.headers, timeout=60000) as seen:
            page.goto(f"https://{sport}.com/market", wait_until="domcontentloaded")
        request = seen.value
        self.base = request.url.split("/rest/v1/")[0] + "/rest/v1/"
        self.key = request.headers["apikey"]
        self.api = context.request
        page.close()

    def get(self, query):
        rows = []
        while True:
            join = "&" if "?" in query else "?"
            response = self.api.get(f"{self.base}{query}{join}limit=1000&offset={len(rows)}",
                                    headers={"apikey": self.key}, timeout=60000)
            if not response.ok:
                raise SystemExit(f"The site said {response.status} to {query.split('?')[0]}")
            batch = response.json()
            rows += batch
            if len(batch) < 1000:
                return rows

    def call(self, name):
        response = self.api.post(f"{self.base}rpc/{name}", headers={"apikey": self.key}, data={}, timeout=90000)
        if not response.ok:
            raise SystemExit(f"The site said {response.status} to {name}")
        return response.json()


def fetch(browser, sport, today):
    site = Site(browser, sport)
    players = site.get("players?select=id,name,current_value,team_id,teams(name,abbr)&is_active=eq.true&order=id")
    teams = {t["id"]: t for t in site.get("teams?select=id,name,abbr&order=id")}
    when = "tipoff_time_utc," if sport == "bithoops" else ""
    matches = site.get(f"matches?select={when}match_date,status,home_team_id,away_team_id"
                       f"&match_date=gte.{today - timedelta(days=2)}&match_date=lte.{today + timedelta(days=9)}"
                       "&order=match_date,home_team_id")
    stats = {}                                       # id -> newest scores first, season average, games
    if sport == "bithoops":
        rows = site.get("player_value_summary?select=player_id,season,games_played,season_avg,value,recent&order=player_id")
        season = max(r["season"] for r in rows)
        for r in rows:
            games = sorted(r["recent"] or [], key=lambda g: (g.get("d") or "", g["s"], g["r"]), reverse=True)
            stats[r["player_id"]] = {"scores": [float(g["p"]) for g in games], "value": float(r["value"]),
                                     "avg": float(r["season_avg"] or 0),
                                     "games": r["games_played"] if r["season"] == season else 0}
    else:
        data = site.call("get_valuation_dataset")
        perfs = {}
        for p, m, score in data["perfs"]:
            season, rnd = data["matches"][m][:2]
            perfs.setdefault(data["players"][p], []).append((season, rnd, float(score or 0)))
        for pid, games in perfs.items():
            games.sort(reverse=True)
            this_year = [g[2] for g in games if g[0] == today.year and g[1] > 0]
            stats[pid] = {"scores": [g[2] for g in games], "value": None,
                          "avg": rounded(sum(this_year) / len(this_year)) if this_year else 0,
                          "games": len(this_year)}
    return players, teams, matches, stats


def next_games(matches, teams, now):
    """team id -> the opponent in its next game within 8 days. Teams playing right now are left out."""
    out, playing = {}, set()
    for m in matches:
        sides = (m["home_team_id"], m["away_team_id"])
        if m.get("tipoff_time_utc"):
            tip = datetime.fromisoformat(m["tipoff_time_utc"].replace("Z", "+00:00"))
            if tip <= now < tip + timedelta(hours=4) and m["status"] != "completed":
                playing.update(sides)
            ahead = now < tip <= now + timedelta(days=8)
            order = tip.isoformat()
        else:                                        # AFL fixtures have a local date only
            day = date.fromisoformat(m["match_date"][:10])
            ahead = now.astimezone(MELBOURNE).date() <= day <= now.astimezone(MELBOURNE).date() + timedelta(days=8)
            order = m["match_date"]
        if not ahead or m["status"] == "completed":
            continue
        for mine, other in (sides, sides[::-1]):
            if mine in teams and other in teams and (mine not in out or order < out[mine][0]):
                out[mine] = (order, teams[other])
    return {team: opp for team, (_, opp) in out.items() if team not in playing}


def nickname(sport, team):
    if sport == "bitfooty":
        import reel_sports
        return reel_sports.AFL.get(team["abbr"], team["name"])
    full = team["name"]
    return "Trail Blazers" if full.endswith("Trail Blazers") else full.split()[-1]


def candidates(sport, players, teams, matches, stats, hurt, now):
    upcoming = next_games(matches, teams, now)
    out = []
    for p in players:
        s = stats.get(p["id"])
        team = p.get("teams") or {}
        if not s or not s["scores"] or s["games"] < MIN_GAMES[sport] or p.get("team_id") not in upcoming or hurt(p["name"]):
            continue
        price = s["value"] if s["value"] is not None else float(p.get("current_value") or 0)
        if price <= 0 or price == 10.0:              # 10.00 is the starting price of someone who hasn't moved
            continue
        score, projected, breakeven = forecast(sport, s["scores"], price)
        out.append({"id": p["id"], "sport": sport, "name": p["name"], "team": team.get("abbr", ""),
                    "price": price, "avg": s["avg"], "score": score, "be": breakeven, "net": rounded(projected - price),
                    "pct": rounded((projected - price) / price * 100),
                    "opponent": nickname(sport, upcoming[p["team_id"]])})
    return out


def choose(pools, resting):
    """pools: {sport: players}. One pick per measure, spread across the sports in season."""
    sports = list(pools)
    slots = {1: [sports[:1]] * 3, 2: [sports[:1], sports[1:2], sports], 3: [[s] for s in sports]}[min(len(sports), 3)]
    picks, taken = [], set(resting)
    for metric, allowed in zip(("be", "pct", "net"), slots):
        floor, avg = FILTERS[metric]
        fits = [p for s in allowed for p in pools[s]
                if p["id"] not in taken and p["price"] > floor and p["avg"] > avg
                and (p["be"] > 0 if metric == "be" else p[metric] > 0)]
        if not fits:
            raise SystemExit(f"Nobody passes the filter for the {metric} pick, so nothing was made")
        best = min(fits, key=lambda p: p["be"]) if metric == "be" else max(fits, key=lambda p: p[metric])
        taken.add(best["id"])
        picks.append({**best, "metric": metric})
    return picks


# ---------- the words ----------

def money(v):
    return f"${v:,.2f}"


def surname(name):
    parts = name.split()
    return " ".join(parts[1:]).replace(" Jr.", "").replace(" III", "").replace(" II", "") or parts[0]


def call_name(name):
    first = name.split()[0]
    return first if first.isupper() and len(first) <= 3 else surname(name)     # "OG", "CJ"


def against_score(p):
    higher = math.floor((p["score"] / p["be"] - 1) * 100 + 0.5)
    if higher >= 1:
        return f"his projected score is {higher}% higher than that"
    return f"his projected score is {money(p['score'])}"


def follow_up(p):
    s = surname(p["name"])
    if p["metric"] == "be":
        return (f"i'm backing {call_name(p['name'])} to score over {money(p['be'])} next game against the "
                f"{p['opponent']}. {against_score(p)}")
    if p["metric"] == "pct":
        line = f"{s}'s projected to jump {p['pct']:.0f}% after the {p['opponent']} game"
        if p["price"] < p["score"]:
            line += f", and he's currently priced {'well ' if p['price'] < 0.85 * p['score'] else ''}under his projected score"
        return line
    line = f"{s} is projected to rise {money(p['net'])} after the {p['opponent']} game"
    if p["be"] > 0:
        line += f", and he only needs {money(p['be'])} to hold his price"
    return line


def caption_line(p):
    if p["metric"] == "be":
        line = against_score(p)
        return f"His breakeven is just {money(p['be'])} and {line}. Next up, the {p['opponent']}."
    if p["metric"] == "pct":
        line = f"Projected to jump {p['pct']:.0f}% after the {p['opponent']} game"
        if p["price"] < p["score"]:
            line += f", and is currently priced {'well ' if p['price'] < 0.85 * p['score'] else ''}under his projected score"
        return line + "."
    line = f"Projected to rise {money(p['net'])} after the {p['opponent']} game"
    if p["be"] > 0:
        line += f", and only needs {money(p['be'])} to hold his price"
    return line + "."


def caption(picks):
    sports = {p["sport"] for p in picks}
    home = f"{picks[0]['sport']}.com" if len(sports) == 1 else "bitfandom.com"
    blocks = ["On this week's episode of Tuesday Targets:"]
    blocks += [f"Target {n}: {p['name']}\n{caption_line(p)}" for n, p in enumerate(picks, 1)]
    blocks += [f"Make your call on {home}",
               "Get access to all advanced stats and metrics and become an expert with BitFandom Premium. "
               "Costs less than a coffee a month.",
               "In-game currency only. No real money required. Prices can fall."]
    return "\n\n".join(blocks)


def messages(picks):
    """(who, content, seconds of typing for the expert, seconds to read afterwards)"""
    def card(p):
        metric = {"be": f"Breakeven <i>{money(p['be'])}</i>", "pct": f"Proj. change <b>+{p['pct']:.1f}%</b>",
                  "net": f"Proj. rise <b>+{money(p['net'])}</b>"}[p["metric"]]
        return (f'<div class="top"><span class="nm">{p["name"]}<em>{p["team"]}</em></span><span class="pr">{money(p["price"])}</span></div>'
                f'<div class="s"><span class="m">{metric}</span> &nbsp;·&nbsp; Projected score <i>{money(p["score"])}</i></div>'
                f'<div class="u">{p["sport"]}.com</div>')
    M = [("me", "Alrighty genius, what you got for me on BitFandom this week? 👀", 0, 0.7),
         ("them", "got 3 for you", 0.8, 0.5)]
    for n, p in enumerate(picks):
        M += [("card", card(p), 1.2, 1.5 if n == 2 else 1.6),
              ("them", follow_up(p), 1.0, 1.8 if n == 2 else 1.7)]
    M += [("me", "how are you so sure??", 0, 0.5),
          ("them", "i've got BitFandom Premium, so i get the advanced metrics and forecasts 📈", 1.3, 1.9),
          ("me", "damn i might need to get on that", 0, 0.5),
          ("them", "costs me less than a coffee a month. worth it", 1.0, 1.3),
          ("me", "bet, i'll go pick up those players now 🔥", 0, 2.6)]
    return M


# ---------- the video ----------

def fonts():
    import base64
    out = ""
    for weight in (400, 600, 700):
        file = Path(f"node_modules/@fontsource/inter/files/inter-latin-{weight}-normal.woff2")
        if file.exists():
            out += (f"@font-face{{font-family:Inter;font-weight:{weight};src:url(data:font/woff2;base64,"
                    f"{base64.b64encode(file.read_bytes()).decode()})}}")
    return out

ICON = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAEEAQQDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD8yD1p1FAYMK9I5wGAKa3Jpee9JnFADhxQTk03ntSj3oAWk/nRmjgjI60ALnim/wAVLmjgDJ60DAc8UMMDFJSjpSEIelKOBSkCk46UwFX1oBzTeQKOtACk8UY4BoOAPejPIHagABzQRjmlIAHFNHXmgBSSaBQKT+KgBTjNIRk0pFAOB7UhgKQdTSgZ5oYY5oACcUtJ1WjNAg70u7ANKOOTTCAelPcB3aik7UYwKQARmijGaKdwFPNIABRjmkNAC0vWkopAFFGKDzQAE0tJjNFMBelIaKKQC0UlGaYBRRRSAUUdKTNFACmg0UlAC54pO9FLTASilNJmkAtHakpe1AB0oJ9aSigBc0D6UUgoAdnpSUUYoAKDxxRQFoGKFopMUUaiEPIozge9GaMcZpgAHFFFFIAoxRR0oAWikooABS5pKKAA0UYooAM0d6DRQAfzooooAM0vako60AFLSd6KAFpKBRQAUUUZoAOlHeiigAooozmmAtHeiikAvGOaQvSGg0AG80U4bcUUaAMPAoHNKOeaMYpgAoooHrSAKKCaKAAUUUUABoHNGKKACiiigAooxRQAUDmiigANLSYooAKKMUGgAoopKAFooooAAaKOlFABnNFHeloASjrRS0AITilyCfWkJNA4FADsCim4PrRTsAGlPNJjFB5FAB1FANIKUe1IA60GgUd+tABRRmloAQUUUmaAFzzRiijqaACig0CgAoozmg0AHalpM0E0AFBpKKAFopKXNABmikpc80AFFFFABmjNGeaOlMApetJRnmkAuQOtLkGmYyaU8c0DFopKKNQsIenNKozSZBHNKDtFNiDFWtKtkvdUsreTIjmuIom2nBwzhTj3waqc1oaD/wAh3TP+vyD/ANGrUsaP2RP/AASA+BgJH2/xnwcZ/teL/wCMU3/h0B8DP+gh4z/8G8X/AMYr7hb77fU0grh5pdzayPh//h0B8DP+f/xn/wCDeL/4xS/8OgPgZj/j/wDGf/g3i/8AjFfb9FHNLuFkfD//AA6A+Bg/5f8Axn/4N4v/AIxS/wDDn/4Gf8//AIz/APBvF/8AGK+38UtHNLuFkfD3/Dn/AOBn/QQ8Z/8Ag3i/+MUf8Of/AIGf9BDxn/4N4v8A4xX3BRRzS7hZHw1d/wDBHv4IzQssOr+NLaQ9JBqkL4/AwYr52+O3/BH7xR4S0q51b4Z+JR4xjgQyNoupwrbXrAdopFPlyN/skJnsT0r9bqMZGMZFNTkuoWR/MRf2FzpV9c2V7bTWd5bSNDPb3EZjkikU4ZGU4KsCCCDyCKdpdsl5qVnbyEhJp44mKnBAZwpx+Br9DP8AgsN8D9N8LeNvCnxK0q3S2k8RiXT9WWNcLJcwqrRTH1Zoyyk9/KX3r8+NB/5Dumf9fcH/AKMWupS5o3MmrM/ZJv8Agj/8DASPt/jPj/qLxf8Axik/4dAfAz/n/wDGf/g3i/8AjFfcL/eb602uTml3NbI/G7/god+xJ8Pf2WfAfhLWPBtxrs93qmqyWc41a9SdBGsDONoWNcHIHP1rM/4J0fsbeAv2rNK8e3PjS51uCTQ7izitRpF4kAIlSVm37o2ycoMdO9fSX/BaD/kknw6/7D83/pK9YX/BFH/kX/i9/wBfumf+iriteZ8lybK56h/w5/8AgZ/z/wDjP/wbxf8Axik/4c//AAM/6CHjP/wbxf8AxivuClrLmfcqyPh//h0B8DP+f/xn/wCDeL/4xSf8Of8A4Gf9BDxn/wCDeL/4xX3BRRzS7hZHw/8A8Of/AIGY/wCP/wAZ/wDg3i/+MUf8Of8A4Gf9BDxn/wCDeL/4xX3DSUc0u4WR8P8A/DoD4Gf9BDxn/wCDeL/4xR/w6A+Bn/QQ8Z/+DeL/AOMV9wUUc0u4WR+ePxg/4JV/BnwH8JfGvibTb7xa+oaNol5qFstxqsbxmWKF3TcBCMrlRkZHFfkah3IpPUgHiv6Of2lf+Tdfil6f8Itqf/pLJX840X+rT/dH8q6KTbvczloOJOaDg0dj6UgwRW5AbaKXOKKNQEUcUvFLntTSMGgBelXtBP8AxPdM/wCvyD/0atUT0q/oH/Id0v8A6/IP/Rq0nsNbn9OLfeb602lf77fWkrzzc+Kf+Cmn7Tnj/wDZp8O+ALvwHq1rpU+r3l5DdtdWUVyHWOONkwJAduCx6etfA/8Aw9R/aH/6HLSf/BHaf/E1+4Wo6PYausa31jbXqxklBcQrIFJ6kbgcVSHg3QB/zA9M/wDAKL/4mrUklqhNM/Er/h6j+0P/ANDnpI/7gdp/8TR/w9R/aH/6HLST/wBwO0/+Jr9tv+EN0D/oB6Z/4BRf/E0n/CGaB/0A9M/8Aov/AImq549hWfc/Er/h6j+0P/0OWk/+CO0/+Jrufgh/wU7+P3iL4r+FdHvLrS/GFvqWowWcukxaRFHLMkkgVtjRYZWAJIPIGORjNfr7/wAIboH/AEA9M/8AAKL/AOJqex8O6Vpk4ns9NsrSbBAkgtkRgO/IANJyXYLPuaPr3560UVwHxw+OHhr9n/wHd+K/FLXpsYAQsOn2clzNM4GQgCghc4+85VR3IrMo+G/+C0fiuzi8EfDXwz5itqFxqdzqZjB+ZIo4fK3EdgWmwP8AdPpX5ZaF/wAhzTP+vuD/ANGLXov7S/7Qmu/tNfFjUvGuuKLVJVW20/To5N8djaKT5cSnueWZm/iZmPAwB53oX/Ic0z/r7g/9GLXZGPLExbuz+nB/vN9aSlf7x+tJXGbH52/8FoP+SS/Dr/sYJv8A0levzz+Av7WHxI/Zpttbt/AOqWemxay8Ml4LrT47ne0YYJjePlwHbp1r9Df+C0Az8Jfh1/2H5v8A0levySNdVNJxszOTsz62/wCHp/7RP/Qz6R/4Ibb/AAo/4en/ALRP/Qz6T/4Ibb/CvknrRV8kexPMz9BP2Zf+Ci3xy+Jf7Qfw+8Ka/wCIdMutF1jWIbO7hi0aCJnjbO4B1GVPHUV+vIPAr+e79if/AJO3+En/AGMdt/7NX9CK/dH0rnqJJ6GkXdC96/O7/gpL+2V8Uv2cPiz4Y0HwLrFlp2nX+hfbp47rTYrkmX7RJHkM4yBtVeOnHvX6I1+P/wDwWZ/5L/4H/wCxW/8AbyalBJy1G9jzj/h6f+0T/wBDRpP/AIIbb/Cj/h6f+0T/ANDRpI/7gNt/hXyRRXV7OPYy5mfUfir/AIKVfHnxn4X1fw/qviPS5tM1azmsbqNNEt0ZopUKOAwGQSrHkcivlxQFAA6DilFFNRUdhNtiHrS4FAbaeaQnmqELgGim7qKoBcc0Zx1pQOKMZpAIOav6D/yHtL/6/IP/AEatUKv6D/yHdM/6/IP/AEatS9hrc/pwf77fWkpX+831NJXnm5ynj74r+DPhXBZTeMfFWkeF4b12S2fVrxLcTMoBYLuIyQCM49RXG/8ADX3wP/6K34N/8HUH/wAVXhH/AAUw/Zj+IH7Svh7wDaeAtNtNSn0i8vJrtbq9jttqyRxqhBc88q3Svgv/AIdX/tE/9CvpP/g9tv8AGtIxi1qyW2frX/w198D/APorXg3/AMHUH/xVH/DX3wP/AOit+Df/AAdQf/FV+Sg/4JYftEj/AJlfSf8Awe23+NKf+CWH7RP/AEK2k/8Ag9tv8arlh/MF32P1q/4a++B//RW/Bv8A4OoP/iqltf2tPgpe3McEPxZ8GPNIwVF/tuAZJ6Dlq/I//h1f+0T/ANCvpP8A4Pbb/GpIP+CVn7Q000aSeGtFiRjgvJrluVUepxk4+gNLlj3C77H7gwzR3EUcsTrLFIoZXRgysCMggjqDTnVZUZGAZGBBU8gj0I715p+zR8LtS+CvwH8E+B9Y1KPVtT0TT1tZ7qEsY2bczbULclF3BFyBwo4HSvTKyKPyx/4KhfsSaB4N8PP8X/AWlxaPbx3KReIdLs0CW/71tqXcaDhDvKq6jAO9WwCGz+buhf8AIc03/r7g/wDRq1/QT+2fY2mofsn/ABbivVVoB4avZPm6b0jLofqGVSK/n20Iltc00nqbuD/0YtdNNtxaM5LU/pyf77fWm0r/AH2+tJXMaH53f8FoP+SSfDr/ALGCb/0levyTr9a/+C0H/JJfh1/2H5v/AElevyTrrpfCZS3CiiitiD2z9ig/8ZbfCPv/AMVHbf8As1f0Ij7o+lfz2/sT8/tb/CT/ALGO2/8AZq/oSXkD6VyVdzWOwtfkB/wWZ/5L/wCB/wDsVh/6WTV+v/evx/8A+CzP/JwPgj/sVh/6WTUqfxDlsfAJoo70da7DEKU0UlAB1ooJ4oX3oAKKXj0oouAlKDtpMdzRnNAAKv6Bzrulj/p8g/8ARq1QFWtKuUtNVsZ5CRHDcRSMQMnarqTj8AaT2Gj+nVvvt9aSvjk/8FYf2fySf7T8Qcn/AKAc3+NH/D2H4Af9BTxB/wCCKb/GuCzNrn2NRXxz/wAPYfgB/wBBTxB/4Ipv8aP+HsPwAz/yFPEH/gjm/wAaLMLn2NRXxz/w9i+AH/QU8Qf+CKb/ABo/4ew/AD/oKeIP/BFN/jRZhc+xulFfHP8Aw9h+AB/5iniD/wAEU3+NH/D2H9n/AP6CniD/AMEU3+NFmM+xsZoxXxle/wDBWn4B2kBkjufE14w/5ZQaI6sfxdlH614b8XP+CzKTWNxafDPwJNFcuCseq+J5lxH23C2hJ3Hv80gHqDTUZPZCuj2f/gqx8eNO+Hf7Pd14GgukbxL4zK2qWyN88Vkjq88zDsp2iIZ6lzj7px+M+hndrumn/p7g/wDRq1r/ABF+JPif4ueL77xT4v1m413Xb1gZru5IzgfdRFGAiL0CKAB2FYmlzpaapZTyZEcVxFI2Bn5VdSf0BrqjHljYzbuz+nV/vt9aTFfHLf8ABWH9n8kn+1PEGM5/5AU3+NJ/w9h/Z/HP9qeID/3A5v8AGuSzNDzT/gtB/wAkl+HX/YwTf+kr1+SZr77/AOCj37ZPw2/aZ8AeENI8EXep3N7pmrSXlwt9pz2yrGYGQEFupyRxXwJnmuqkrIzluFBopcZrYg9q/Yn/AOTt/hH/ANjFbf8As1f0JL90V/OZ+zX460r4X/H7wB4t12SWLRtG1iG9u3giMriNc52oOWPPQV+to/4Kwfs/gD/iaeIOn/QCm/xrlqJ3NY7H2OK/H/8A4LM/8nAeCP8AsVh/6WTV9c/8PYf2f/8AoKeIP/BHN/jX57/8FGv2jfBn7S3xY8M6/wCCLi9udOsND+wTte2jWzCX7RJJgK3JG1hzSpp8w29D5QoFFArrMRaKOaSgAIzSHpilIpBnNMA20U6ilcYUhHpQTxS9qBDRU1pGst1AjDKtIikeoLAGoRVix/4/bb/rtH/6GKUtmUt0fp9e/sZfBOxiuJ7nwqlrbwqXklm1a5SONR1LMZcAD1JrBH7N37Ng6x6D/wCFS3/x+vffGOh6b4o8Oa3o+sYGk39tLbXmZvKHksMN8/8ADx37V89j9jn9nsjpCT/2NC//ABdfzPgc0rVYN4vGV0+nK3L77zR+rV8JTg0qNCm152X/ALayx/wzZ+zaefL0LH/Y0t/8fr5A/a08GeC/AvxQtdN8Bi0XRW0qCdxZ3xvE89nkDZcu3OFXjPHHrX1sf2Of2fBziAf9zOP/AIuviXVfhY/iL496v4D8FWwmjfW7iw09fN81EhR2AkaQdUVAWL+imv0HhrEU6mJnWeLqzjCLbVTSNu/xy29D5rNabjSjBUYJydly7/kjvv2Pv2dYfjZ4sutS8QW0sng7SOLlFdo/tlww+SAOuCAB87EHIAUcbhX2E/7FPwXkEsY8JsHVQGEeq3O6PcODgyHB7jIwcdxXoXw/8A6f8HfhxZeHfD1m+oR6bbuyRhlil1C4xud2ZiFVpH7k4UYHRa+e/gt4V+PPhf47ax4t8WaBHcaN4mkEerW8GqW7i2QHEEkSeZnEI+UAclCw6mvmMbnOLziviMTh8X7GEF7keflcreV1q1d+to+a9WhgaOBp06VSjzyk/edr2/Db/gs+NvjX8J9R+CnxF1PwxqDGeOEiWzvdu1bu2bJjlA9cAhh2ZWHar/7OPhDSPH/xw8IeHtetft2kX920VzbiRo96iGRgNykEcqDwe1ffv7WXwHHxt+Hbvp0Kt4r0UPc6Yw4M4IzLbE/7YAK+jqP7xr4b/ZCVk/aZ8AqysrLfyAqwwQRBLkEetff5fnrzXI69ZStWpwlzW0d1F2ku19/J3XQ+bxWX/U8wpwteEpK3pfVH3BP+xJ8HLi2kQeFZbd3Qqs0WqXO9CRwy5cjI6jII9Qa+Kf2h/wBlnxH8Cb175S+t+EJZAkGsxx7fKJ6R3Cj/AFb9gfut2OflH3B+1r8UNe+EPww0zxJ4duEhvoNbtYnSZN8U8TJLuikXupwOhBBAIIIq18Ef2iPCH7Rvh+4sPIgtdaNuw1Lw3flZQ8ZGGMe4Ymh9eMr/ABAcE/AZVm2d4Cgszm3WoN2km27W663cd99uj6H0mMweAxNT6okoVLXVklf/AD/Psfnd+zv4S0rx38bfB/h/W7T7dpWoX3k3Nv5jR718tzjcpDDkDoa+mP2uP2bvh18LvgxPr3hnw+dN1ZdRtYPPN7PLhHL7htdyOcDtXb2n7G0HgD4/eD/G/gqUJ4dttR86/wBIuH+ayUo43QsTl48sPlPzL2LDpq/t88fs63IH/QXsc/nJXt4rP/7QzrAywNaSpy5VKN2teZ3Ule17W7pryOGjlv1bA4hYiC5leztfSy2ZS+E/7Ivwn8TfC3wdq+peFmudRv8AR7W7uZ/7RuU8yV4lZm2iQAZJPAGKuD9mz9m0EgxaFu9D4pb/AOP16p8Dhn4GeAh/1Lln/wCk61+P7iDe3+p6n+761yZNhcwzzE4qLxtSCpy0tKT3cv7ytaxtjquGy+lRaw8Zcy7Lol5eZ+mtj+yb+z94idrXS9PsL25Izs07xHJLKB6hVmY/pXz9+1B+xfb/AAu8OXPi/wAHXl1eaFasv27Tr5hJNaozBRKkgA3oCQGBGVyDkjOPlrQWvo9bsToRlGtCdPsRsP8AX+dkbNm3nduxjFfrx8VSn/CmfGA1jbt/4R27N5jGN/2Vt+P+B9Pwrqx7zLhjG4Z/W5Vo1HZxld6Jq+7e99GramOHWFzahV/cqDitGvn5LsfE37LP7HNv8VdBj8X+MLq6tfD8rsljp9mwjmvAjbXkaQg7I9wKjAyxB5AHP0Nqn7OX7OXg+YWOs2Hh/TrpQD5Wqa/JHPg9CQ04P6CvRPgHtX4B/D7+zwhb/hHbXyR/C0nk9/8AtpnP41+S2vNqD65qDa2ZTrRuJPtxvP8AXefuPmb887t2c5qsF/aHE2PxKli5UoU3ZRi2tLtLZrtq3fV9EKusNlOGpWoqcpLVv5f56H6QWPwK/Zm1u5SzsIPCt1czHbHFbeIWMjH0UCfJP0rzn4//ALB2jWHhrUdf+HZvLW8sImnl0K6lNwtwigl/JdvnVwASFYsGxgEHGfhf91/F5ePfFfr/APs9vq0nwZ+H3/CQeedWOl2xuBd580j+DfnnPl7M559ayzmnmHC3ssXSxk6ibs4ybd+uzb06dGtLMvASw2b89GdBRst1/wAMfJ37F/7Pfw++Lfwv1XWPFWhNquoQ6xJaxzfbJodsQhiYLtRwOrMckZ5r1j4i/sL/AA91fwZqlr4R0U6J4maLfp9299PInmryI3DuRtf7pOMjIPam/sI/Zv8AhW/jX7FgWv8Awlt55IXsnlxbf0xWp4P+PX2H9qPx18MdZuCLa6uop9ElkOdkxtomktgfR+XQf3gw/iFeTmONzaeaYqWDrTSpe/y8ztZON9L20vdra1ztw1DBxwdFVoL3/dvZb69d+mh+aN/YXOl39zZXkElreW0rQzQSrh45FJVlYdiCCPwr6w/Y4/ZT0n4maJf+LvHGnyXegyk2ul2YneHz3Vv3k5KEHapGxecFt/8AdFen/tIfseyfFL4t6B4h0N1srTV5xD4jkTGYAi5+1KO7Oi7CP74Q/wARNegftG/FfTP2avgvFa6BFFZ6lNbHStAskx+4CphpcdxEpByersvqa+kzHiapmmFw+EyttV61r2esLbq/TVPX+VN6XR5OFyqOErVK2LV6cNr9e39d9Dn/AIl/sf8Awk8P/DrxXqth4VaC+sdJu7m3l/tG5bZIkLMrYMhBwQDg8V+bCncqk8nANfr18QnZ/gF4jdnaRm8KTszyHLMTZEkk9yTzmvyEj+4v0H8q7uB8XicVRxH1mpKbUklzNvp5mHEFGlSnT9lFRunsrD6QnBpe+KOlfph8mN3UUuKKLDDoKDml4xTc4NAhaltXWO6gdjhVlRifQBgTUXaik1fQa01P0a+NH7W3wn8V/Cnxro2leKmu9R1HSbm1tof7OuU82R0IVctGAMnuTivzj8pM/wCrT/vgU4nNHWvAybJMPkdKVLDSk1J3fM0/LokeljsfVx8ozqpK2mn/AA7G+VGf+Waf98ivrf8AY6+IHwi+Dei32veJvEqQ+L9RzbrANPuJPsNqD9wMqFS0hAZiCcKFX+9XyV0orrzPLoZphnhas5Ri9+Wyb8tU9P62MMJiZYSqq0Yptd/+HR9p/Fv/AIKDalY+MZLX4d2ul33h6GJF+3apZyl7mXqzou5CqDIUAjJwT3FcX/w8O+Jv/QO8MZ/68Jf/AI9XzBiivKo8LZRRpxp+wUrLd6t+b8zsnm+NnJy9o1fotj7/APgn+3toeuaTqCfEy5tvD+qwSqbWfT7KZoLiIjptXeVdSOpOCGGOQa8x1rx98JdH/a08JfEXw14lQaBcXMl3rUa2Fwn2OfynVpFUoCwlLAkKDht3Yivk6jmuelwrgcPWq1aEpQVSLi4prltJWdk035rXR+WhpPOMRVhCFRKTi003e918z7W/bD/aL+HvxU+EMOieFtfOpammrW1yYDZzxfu0SUM250A4LLxnPNfGmkavfeH9UtdS0y8n0/ULWQSwXVtIUkicdGVhyDVSivYyvKcPlOF+qUW5Rbb96z39Elb5HFi8bUxlX207J+R98fA39vjRtT0Uad8TpjpOrW6fLrNtbPJBegf344wTHJ9Bsbn7p4ON+15+0h8Ofij8GZ9B8MeIW1LVX1G1nW3+xTxZRC+4lnQDjI718QDiivDhwhltLGxx1Hmi4tSUU1y3Xla9vK/pY9B53ip4d4edmmrXe/5n6PfCn9rn4S+GvhX4P0fUvFbW+oWGj2tpcw/2dctskSJVdMiMg4IIyDg0/wD4aG/ZmJJ2+Hsn/qVD/wDGK/N4j3orjlwRgHUlUVWonJ3dpRW//bpus/xKiouEXbun/mfpbp37U37PHhyU3elXum2NyBxJp3huSKU+wKwg/rXgn7T/AO2hbfE7wzceEPBlneWei3TD7fqN8ojmuowQRCkYJ2ISAWJOTgDAGc/J3WkrrwXCGXYPERxLcpyjquZppNbPRLbzMK+d4qvTdJJRT3sv+Cz6x/ZX/bIs/hf4ch8HeM7e7n0O3djYanZp5slmrEs0Tx5BePcSwKnK7iMEYx7/AKp8e/2bvFtx/aGsah4Z1K8kA3TalobvOfTcWgJP4mvzP60ZPrRjeEcBi8TLFRlOnKW/K0rt7vVPfrYeHzrEUKSoySkltdf8E/Siz+Mn7MWl3KXVpP4Pt7iI7kki8PsGU+qn7P1rgfj5+3hoVz4W1DQfh4by/wBQvomt31y4ha3jto2BDGJW+dpMEgMQoXOeSBXwqCfU0YrGhwZl9KtGtWnOo47KTTX4Jfde3cupnuJlTdOEYxv2Wv5n2V+xj+0F4A+E3wt1bR/FWvf2VqE+sSXMUIs55sxGGJQxZEIHKsMZzxXhH7Q/j/TvGHx88R+LPCuoyyWU1zb3Flfxo8Lho4YgHUMAykOhxkdq8sor3MNkeGwuYVcxhKTnUTTTtbVp6K1+nc8+rmFWthoYVpcsdu/Xz8z9H/hn+3P8P9Y8EaVceM9bOieKAnlX9ulhPKjSLwZkKIRtf723OQSR0Ar4m/aE+Md78cviLqWvSiSHTkU2umWTn/j3tlztB/2mJLt/tMewFec96CK58s4bwGVYmeKw6fNLa9mopvaOit21bdvnfXFZriMZSjRqNWX4+p+jHjL9rb4Uap8INZ0S18UtNqdx4eksYof7PuRumNr5YTJjwPm4yTivzmQYVR7AUtAFdOT5Jh8ljOOHlJ87u7tP8kjHG4+rj3F1Uly6af8ADi5xQ3zUbcmg9PevoDzRQBjrRTaKYAeaAMUvehjxSGJSdKXtQKBBR3oooAMUYopaACkNLSGgAo70ClNACcUdKKKACilpKAA0UUUAFLSUtACUUuKSgAoNFFAAKOaKKACilxSUAFFFL1oAM4NFBNJjnNABmil2g0UABxQBmlxhTnk01TxQAUUYo4oAKWiigBKKKKADNFA5ooAKU4pKUUAJijFHWigBaQ0UUABFFFGc0AGaO9GKOtABRSGloABRiiigBaKKKADpQaKTvQAtAoozQAh+97Up9e1IeaAeKBjTRT9tFO4AOetIOtJkilByKBBS4pBxS0gEopaSgAooooAKKKBQAfWjNFHWgAoNFFABSClo7UAFApKXpQAUUdaKAAiiiigA7UCgelFABR29qBRQAdaWkpaYBRRRnNIBD7UDpzS5xSZyfagBfxopMj1oqhAetL0pCOKQVJQtLSCigQUUuKSgApaOlJzQAUd6XFJQAUUUtADTS9qOtGOKACiiigA7UUCigA70UdKKACiiigAzRmjvSUALRRmjvQAtJnmiigBaSlpOtAAaCKOlLnFCAZRT+tFMBB6GgijH50tIYntQDz0oI5oI9KBBmjdg80hFB5IpgKT3o3CkI5pcUgAGg5pRx1pDnFAB2oBoox6UAKORmko6fSjqKBhnJopOg96XHHHWmIKO1Jg+tBORgUgHdqSgfd96Ae5oADxQOaGGT7UowDQAbaQilyaKAE6cUHIpvU07tzQAZwKByKOv0oxzxTAUZNB4pM4NL1pAJwRQOD7UAYoGc0AO4opKKACkboKKKfUYtMPWiil1EFSAcGiijoAwnmgdDRRQgFHSgfeoooQC009aKKaAU/doToaKKB9BtOHSiikxA3ShaKKBiDqaG60UUIQvpS0UUIYUUUUCGnqKeegoooAjP3qeOtFFNgI9LRRSQDWoaiijoAo6UUUUgP/Z"

def keys(row, cls=""):
    return f'<div class="kr {cls}">' + "".join(f'<div class="k" data-k="{c}">{c}</div>' for c in row) + "</div>"
keyboard = ('<div id="sug"><span>Bit</span><span>Fan</span><span>Dom</span></div>' + keys("qwertyuiop") + keys("asdfghjkl", "mid") +
    '<div class="kr"><div class="k fn w">⇧</div>' + "".join(f'<div class="k" data-k="{c}">{c}</div>' for c in "zxcvbnm") + '<div class="k fn w">⌫</div></div>'
    '<div class="kr"><div class="k fn n">123</div><div class="k" data-k=" " id="space">space</div><div class="k fn n">return</div></div>'
    '<div class="bot"><span>☺</span><svg width="44" height="62" viewBox="0 0 22 31" fill="none" stroke="#bbb" stroke-width="2"><rect x="6" y="3" width="10" height="17" rx="5"/><path d="M2 15a9 9 0 0 0 18 0M11 24v5"/></svg></div><div id="home"></div>')

PAGE = '''<meta charset="utf-8"><style>__FONTS__
*{box-sizing:border-box}
body{margin:0;width:1080px;height:1920px;background:#000;color:#fff;font-family:Inter,Arial,sans-serif;position:relative;overflow:hidden;letter-spacing:-.2px}
#status{position:absolute;top:0;left:0;width:100%;height:130px;font-weight:600;font-size:46px}
#clock{position:absolute;left:92px;top:44px}
#island{position:absolute;left:370px;top:30px;width:340px;height:96px;border-radius:50px;background:#0c0c0e;border:2px solid #17171a}
#ic{position:absolute;right:70px;top:52px}
header{position:absolute;top:130px;width:100%;height:232px;background:#111113;border-bottom:2px solid #222225;text-align:center;z-index:3}
#back{position:absolute;left:34px;top:46px;color:#0A84FF;display:flex;align-items:center;gap:6px}
#back span{background:#0A84FF;color:#fff;font-size:30px;font-weight:600;border-radius:30px;padding:2px 18px}
#vid{position:absolute;right:46px;top:66px}
header img{width:130px;height:130px;border-radius:50%;margin-top:14px;object-fit:cover;box-shadow:0 0 0 2px #3a3a40}
header .nmh{font-size:32px;margin-top:12px;color:#fff} header .nmh s{text-decoration:none;color:#77777d;margin-left:8px}
#note{position:absolute;top:362px;width:100%;text-align:center;color:#5d5d63;font-size:21px;padding:10px 0;background:#000;z-index:3}
#chat{position:absolute;top:404px;left:0;width:100%;overflow:hidden}
#roll{position:absolute;top:0;left:34px;right:34px;padding-bottom:18px}
.stamp{text-align:center;color:#8e8e93;font-size:27px;line-height:1.45;padding:8px 0 14px}.stamp b{font-weight:600}
.row{display:none;margin-top:8px}.row.gap{margin-top:24px}.me{justify-content:flex-end}.them{justify-content:flex-start}
.b{position:relative;max-width:770px;padding:20px 34px;border-radius:50px;font-size:44px;line-height:1.27}
.them .b{background:#26252A;transform-origin:0 100%}.me .b{background:#0A84FF;transform-origin:100% 100%;margin-right:8px}
.them .b{margin-left:8px}
.tail .b:not(.card)::before,.tail .b:not(.card)::after{content:"";position:absolute;bottom:0;height:38px}
.tail.me .b:not(.card)::before{right:-13px;width:36px;background:#0A84FF;border-bottom-left-radius:32px 28px}
.tail.me .b:not(.card)::after{right:-36px;width:36px;background:#000;border-bottom-left-radius:18px}
.tail.them .b:not(.card)::before{left:-13px;width:36px;background:#26252A;border-bottom-right-radius:32px 28px}
.tail.them .b:not(.card)::after{left:-36px;width:36px;background:#000;border-bottom-right-radius:18px}
.b.card{width:730px;border-radius:40px;padding:0;overflow:visible}
.card .top{display:flex;justify-content:space-between;align-items:center;padding:22px 34px 0;font-weight:700;font-size:44px}
.card em{font-style:normal;font-size:27px;color:#8e8e93;margin-left:16px;font-weight:600}.pr{color:#F5B642}
.card .s{padding:8px 34px 18px;white-space:nowrap;font-size:29px;color:#c7c7cc}.card .s i{font-style:normal;color:#fff;font-weight:600}.card .s .m,.card .s .m i,.card .s .m b{color:#F5B642;font-weight:700}
.card .u{background:#1c1c1f;border-radius:0 0 40px 40px;padding:12px 34px 16px;font-size:27px;color:#8e8e93}
.tap{display:none;position:absolute;right:-30px;top:-36px;width:82px;height:82px;border-radius:50%;background:#0A84FF;border:5px solid #000;font-size:38px;align-items:center;justify-content:center}
.rc{display:none;text-align:right;color:#8e8e93;font-size:26px;font-weight:600;padding:6px 12px 0}
#dots{display:none;margin-top:24px}#dots .b{display:flex;gap:14px;padding:32px 36px;margin-left:8px}#dots i{width:22px;height:22px;border-radius:50%;background:#8e8e93}
#bar{position:absolute;left:0;width:100%;bottom:660px;background:#000;padding:14px 30px 18px;display:flex;align-items:flex-end;gap:24px;z-index:3}
#plus{width:92px;height:92px;border-radius:50%;background:#26252A;color:#a0a0a6;font-size:60px;line-height:84px;text-align:center;flex:none}
#field{flex:1;min-height:92px;border:3px solid #333338;border-radius:46px;padding:16px 110px 16px 34px;font-size:42px;line-height:1.27;position:relative}
#ph{color:#636368}#cur{display:inline-block;width:4px;height:46px;background:#0A84FF;vertical-align:-8px;margin-left:2px}
#send{position:absolute;right:9px;bottom:9px;width:68px;height:68px;border-radius:50%;background:#0A84FF;display:none;align-items:center;justify-content:center}
#kb{position:absolute;left:0;bottom:0;width:100%;height:660px;background:#1c1c1e;z-index:4}
#sug{display:flex;height:100px;align-items:center}#sug span{flex:1;text-align:center;font-size:40px;border-right:2px solid #333}#sug span:last-child{border:0}
.kr{display:flex;justify-content:center;gap:15px;padding:0 9px;height:104px;margin-bottom:18px}
.k{position:relative;width:92px;border-radius:14px;background:#59595d;display:flex;align-items:center;justify-content:center;font-size:54px;box-shadow:0 3px 0 #0b0b0c}
.k.fn{background:#38383b;font-size:40px}.k.w{width:122px;margin:0 9px}.k.n{width:250px}#space{width:525px;font-size:40px}
.k.on{background:#86868c}
.k.on[data-k]:not(#space)::after{content:attr(data-k);position:absolute;bottom:64px;left:-18px;width:128px;height:150px;border-radius:22px;background:#6e6e73;display:flex;align-items:center;justify-content:center;font-size:84px;z-index:5}
.bot{display:flex;justify-content:space-between;padding:0 80px;font-size:66px;color:#bbb;margin-top:-6px;line-height:66px}
#home{position:absolute;bottom:16px;left:338px;width:404px;height:12px;border-radius:8px;background:#fff}
</style>
<div id="status"><div id="clock">6:00</div><div id="island"></div>
<svg id="ic" width="210" height="36" viewBox="0 0 105 18" fill="#fff"><rect x="0" y="11" width="5" height="6" rx="1"/><rect x="8" y="8" width="5" height="9" rx="1"/><rect x="16" y="4.5" width="5" height="12.5" rx="1"/><rect x="24" y="1" width="5" height="16" rx="1"/>
<path d="M48 17l-4.5-5.2a7 7 0 0 1 9 0zM40 7.8a12.5 12.5 0 0 1 16 0l-2.4 2.8a8.800 8.800 0 0 0-11.200 0zM36.500 3.8a17.500 17.500 0 0 1 23 0l-2.3 2.7a14 14 0 0 0-18.400 0z"/>
<rect x="68" y="1.500" width="31" height="15" rx="4.500" fill="none" stroke="#8e8e93" stroke-width="1.500"/><rect x="70.500" y="4" width="22" height="10" rx="2.500"/><path d="M101 6v6c3-1 3-5 0-6z" fill="#8e8e93"/></svg></div>
<header><div id="back"><svg width="34" height="58" viewBox="0 0 17 29" fill="none" stroke="#0A84FF" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3L3 14.500 14 26"/></svg><span>1976</span></div>
<img src="data:image/jpeg;base64,__ICON__"><div class="nmh">The Expert<s>›</s></div>
<svg id="vid" width="76" height="50" viewBox="0 0 38 25" fill="none" stroke="#0A84FF" stroke-width="2.4" stroke-linejoin="round"><rect x="1.500" y="2" width="24" height="21" rx="5.500"/><path d="M27 10l9-6v17l-9-6"/></svg></header>
<div id="note">In-game currency only · No real money required · Prices can fall</div>
<div id="chat"><div id="roll"><div class="stamp"><b>iMessage</b><br><b>Today</b> 6:00 AM</div>__BODY__<div id="dots" class="row them tail"><div class="b"><i></i><i></i><i></i></div></div></div></div>
<div id="bar"><div id="plus">+</div><div id="field"><span id="txt"></span><span id="cur"></span><span id="ph">iMessage</span><div id="send"><svg width="34" height="40" viewBox="0 0 17 20" fill="none" stroke="#fff" stroke-width="2.800" stroke-linecap="round" stroke-linejoin="round"><path d="M8.500 18V3M2.500 8.500l6-6 6 6"/></svg></div></div></div>
<div id="kb">__KB__</div>
<script>
const M=__M__, TAP=__TAP__;
const $=id=>document.getElementById(id), ease=x=>{x=Math.min(Math.max(x,0),1);return 1-Math.pow(1-x,3)};
let shift=null;
function render(t,snap){
  let field='', key=null, typingHim=false;
  M.forEach((m,i)=>{
    const r=$('r'+i), on=t>=m.at; r.style.display=on?'flex':'none';
    if(on){const k=ease((t-m.at)/0.24), b=r.firstElementChild;
      b.style.transform= m.who==='me'?`translateY(${60*(1-k)}px)`:`scale(${0.6+0.4*k})`; b.style.opacity=Math.min(1,0.2+k);}
    else if(t>=m.start){
      if(m.who==='me'){const ch=Array.from(m.text), n=Math.min(ch.length,Math.floor((t-m.start)/(m.typed-m.start)*ch.length)+1);
        field=ch.slice(0,n).join(''); if(t<m.typed) key=ch[n-1].toLowerCase();}
      else typingHim=true;
    }
  });
  const vis=M.map((m,i)=>i).filter(i=>t>=M[i].at);
  const side=m=>m.who==='me'?'me':'them';
  M.forEach((m,i)=>{const r=$('r'+i), next=M[i+1], prev=M[i-1];
    const last=!(next && t>=next.at && side(next)===side(m)) && !(typingHim && side(m)==='them' && i===vis[vis.length-1]);
    r.classList.toggle('tail',last); r.classList.toggle('gap',!prev||side(prev)!==side(m));});
  const mine=vis.filter(i=>M[i].who==='me').pop();
  M.forEach((m,i)=>{if(m.who!=='me')return; const rc=$('rc'+i), show=i===mine && t>m.at+0.25; rc.style.display=show?'block':'none';
    if(show){const nx=M[i+1]; rc.innerHTML=(nx && t>=nx.start+0.1)?'<b>Read</b> 6:00 AM':'Delivered';}});
  const tap=$('tap'); tap.style.display=t>=TAP?'flex':'none'; if(t>=TAP){const k=(t-TAP)/0.3; tap.style.transform=`scale(${k<1?ease(k)*(1+0.25*Math.sin(Math.PI*k)):1})`;}
  const d=$('dots'); d.style.display=typingHim?'flex':'none';
  [...d.firstElementChild.children].forEach((x,n)=>x.style.opacity=0.35+0.65*Math.max(0,Math.sin(t*8-n*0.9)));
  $('txt').textContent=field; $('ph').style.display=field?'none':'inline'; $('send').style.display=field?'flex':'none';
  $('cur').style.opacity=(field||Math.floor(t*2)%2===0)?1:0;
  document.querySelectorAll('.k').forEach(k=>k.classList.toggle('on',key!==null && k.dataset.k===key));
  const chat=$('chat'), h=1920-404-660-$('bar').offsetHeight; chat.style.height=h+'px';
  const target=Math.min(0,h-$('roll').offsetHeight);
  shift=(snap||shift===null)?target:shift+(target-shift)*0.3; $('roll').style.transform=`translateY(${shift}px)`;
}
</script>'''


def sound(msgs, END, tap, path):
    sr = 48000
    a = np.zeros(int(END * sr), np.float32)
    rng = np.random.default_rng(1)
    def put(at, s):
        i = int(at * sr); a[i:i + len(s)] += s[:len(a) - i].astype(np.float32)
    def tone(f, dur, decay, vol):
        x = np.arange(int(dur * sr)) / sr
        return vol * np.sin(2 * math.pi * f * x) * np.exp(-x * decay) * np.minimum(x / 0.004, 1)
    def blip(f0):                                                # a tight pop: quick drop in pitch, gone in 30ms
        d = np.arange(int(0.03 * sr)) / sr
        f = f0 * (0.55 + 1.1 * np.exp(-d * 190))
        return 0.24 * np.sin(2 * math.pi * np.cumsum(f) / sr) * np.minimum(d / 0.0012, 1) * np.exp(-d * 170)
    for m in msgs:
        if m["who"] == "me":
            n = len(m["text"])
            for j in range(n):                                   # key clicks
                put(m["start"] + j * (m["typed"] - m["start"]) / n, blip(rng.uniform(880, 1080)))
            y = np.arange(int(0.24 * sr)) / sr                   # send swoosh
            f = 350 + 1700 * (y / 0.24) ** 2
            put(m["at"], (0.16 * np.sin(2 * math.pi * np.cumsum(f) / sr) + 0.05 * rng.standard_normal(len(y))) * np.sin(math.pi * y / 0.24) ** 2)
        else:                                                    # received chime
            put(m["at"], tone(988, 0.25, 16, 0.3)); put(m["at"] + 0.09, tone(1319, 0.3, 14, 0.25))
    put(tap, tone(700, 0.15, 30, 0.3))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())


def make(picks, out, cover, stills=None):
    """Film the chat. Returns its length in seconds."""
    msgs, t, tap = [], 0.0, None
    for i, (who, body, typing, read) in enumerate(messages(picks)):
        if who == "me":
            dur = min(max(len(body) / 45, 0.5), 1.3)
            m = dict(who="me", text=body, start=t, typed=t + dur, at=t + dur + 0.25)
        else:
            m = dict(who=who, text=body, start=t, at=t + typing)
        t = m["at"] + read
        if i == 6:                                   # the flame on the third player
            tap = m["at"] + 1.0
            t += 0.4
        msgs.append(m)
    end = t

    def bubble(i, m):
        if m["who"] == "me":
            return f'<div class="row me" id="r{i}"><div class="b">{m["text"]}</div></div><div class="rc" id="rc{i}"></div>'
        cls = "b card" if m["who"] == "card" else "b"
        extra = '<div class="tap" id="tap">🔥</div>' if i == 6 else ""
        return f'<div class="row them" id="r{i}"><div class="{cls}">{m["text"]}{extra}</div></div>'

    data = [{k: v for k, v in m.items() if k != "text" or m["who"] == "me"} for m in msgs]
    html = (PAGE.replace("__FONTS__", fonts()).replace("__ICON__", ICON)
            .replace("__BODY__", "".join(bubble(i, m) for i, m in enumerate(msgs)))
            .replace("__KB__", keyboard).replace("__M__", json.dumps(data)).replace("__TAP__", str(tap)))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        view = browser.new_page(viewport={"width": 1080, "height": 1920})
        view.set_content(html)
        view.evaluate("document.fonts.ready")
        view.wait_for_timeout(500)
        view.evaluate(f"render({tap + 0.6}, true)")
        view.screenshot(path=str(cover), type="jpeg", quality=92)
        if stills is not None:                       # a few frames to check by eye
            for n, at in enumerate(stills(msgs, tap, end)):
                view.evaluate(f"render({at}, true)")
                view.screenshot(path=f"still{n}.jpg", type="jpeg", quality=85)
        view.evaluate("shift = null")
        audio = out.with_suffix(".wav")
        sound(msgs, end, tap, audio)
        ffmpeg = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", "30", "-i", "-",
                                   "-i", str(audio), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                                   "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)],
                                  stdin=subprocess.PIPE)
        for i in range(int(end * 30)):
            view.evaluate(f"render({i / 30})")
            ffmpeg.stdin.write(view.screenshot(type="jpeg", quality=92))
        ffmpeg.stdin.close()
        if ffmpeg.wait():
            raise SystemExit("The video could not be encoded")
        audio.unlink()
        browser.close()
    return end


# ---------- running ----------

def load_history():
    return json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []


def output(**values):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.writelines(f"{k}={v}\n" for k, v in values.items())


def build():
    import reels                  # its NBA injury report and name matching
    import reel_sports
    output(ready="false", post="false")
    preview = bool(os.environ.get("PREVIEW"))
    now = datetime.now(timezone.utc)
    today = now.astimezone(MELBOURNE).date()
    history = load_history()
    if not preview and any(x["at"] == today.isoformat() for x in history):
        print("This week's Tuesday Targets has already been posted")
        return
    resting = {i for x in history if 0 < (today - date.fromisoformat(x["at"])).days < 13 for i in x["ids"]}

    pools = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for sport in LIVE:
            if today < START[sport] and not preview:
                continue
            players, teams, matches, stats = fetch(browser, sport, today)
            if not next_games(matches, teams, now):
                print(f"{sport}: no games in the next week, so it's left out")
                continue
            if sport == "bithoops":
                names = reels.injured()
                hurt = lambda name, names=names: reels.plain(name) in names
            else:
                hurt = reel_sports.injured(browser, sport, reels.plain)
            pool = candidates(sport, players, teams, matches, stats, hurt, now)
            if len(pool) >= 3:
                pools[sport] = pool
                print(f"{sport}: {len(pool)} players to pick from")
        browser.close()
    if not pools:
        print("No sport is in season, so there's nothing to post")
        return

    picks = choose(pools, resting)
    OUT.mkdir(exist_ok=True)
    seconds = make(picks, OUT / "reel.mp4", OUT / "cover.jpg")
    (OUT / "caption.txt").write_text(caption(picks), encoding="utf-8")
    info = {"at": today.isoformat(), "ids": [p["id"] for p in picks], "names": [p["name"] for p in picks],
            "format": "story",                       # so the YouTube title is the caption's first line
            "picks": picks}
    (OUT / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    print(caption(picks))
    print(f"{seconds:.0f} seconds" + (" (preview only)" if preview else ""))
    output(ready="true", post="false" if preview else "true")


def publish():
    import post_story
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
        "share_to_feed": "false",                    # Reels tab only, like the other Reels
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
    record = load_history()
    record.append({k: info[k] for k in ("at", "ids", "names")})
    HISTORY.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        post_story.call(f"{user}/media_publish", token, data={"creation_id": container})
    except SystemExit:
        record.pop()
        HISTORY.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        raise
    print("Posted Tuesday Targets")


if __name__ == "__main__":
    {"build": build, "publish": publish}[sys.argv[1]]()
