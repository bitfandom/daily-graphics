"""Scrape the Top Movers tables from all BitFandom sites into data.json.

Setup (once):  pip install playwright && playwright install chromium
Run:           python scrape_all.py
"""
import json
import re
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

SITES = {
    "bithoops": "https://bithoops.com",
    "bitfutbol": "https://bitfutbol.com",
    "bitfooty": "https://bitfooty.com",
}
TABLES = {
    "net risers": "net_risers",
    "% risers": "pct_risers",
    "net fallers": "net_fallers",
    "% fallers": "pct_fallers",
    "top performers": "top_performers",
}
VALUE = re.compile(r"^[+\-\u2212]?\$?\d[\d,]*(\.\d+)?%?$")
TEAM = re.compile(r"^[A-Z]{2,4}$")


def latest_fixture(text):
    """Newest fixture date on screen that isn't in the future, or None."""
    today = datetime.now(ZoneInfo("Australia/Melbourne")).date()
    found = []
    for d, m, y in re.findall(r"\b(\d{2})-(\d{2})-(\d{2})\b", text):
        try:
            found.append(datetime(2000 + int(y), int(m), int(d)).date())
        except ValueError:
            continue
    past = [day for day in found if day <= today]
    return max(past).isoformat() if past else None


def parse(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    heading = re.search(r"Top Movers\W+([^\n]+)", text, re.I)
    data = {"date": heading.group(1).strip() if heading else None}
    data["played"] = latest_fixture(text)
    for i, line in enumerate(lines):
        key = TABLES.get(line.lower())
        if not key:
            continue
        rows, j = [], i + 1
        while j + 2 < len(lines) and len(rows) < 5:
            name, team, value = lines[j:j + 3]
            if not (TEAM.match(team) and VALUE.match(value)):
                break
            rows.append({"name": name, "team": team, "value": value})
            j += 3
        data[key] = rows
    return data


def complete(data):
    return bool(data["date"]) and all(len(data.get(k, [])) == 5 for k in TABLES.values())


# BitFooty season order, oldest first
AFL_ORDER = [f"R{i}" for i in range(25)] + ["WC", "F1", "SF", "PF", "GF"]


def earlier_tabs(label):
    """Tab labels to try if the default view has no results."""
    if label in AFL_ORDER:
        i = AFL_ORDER.index(label)
        return AFL_ORDER[max(i - 3, 0):i][::-1]
    week = re.match(r"(MW|Round |R)(\d+)$", label or "")
    if week:
        prefix, n = week.group(1), int(week.group(2))
        return [f"{prefix}{i}" for i in range(n - 1, max(n - 4, 0), -1)]
    today = datetime.now(ZoneInfo("America/New_York")).date()
    days = (today - timedelta(days=i) for i in range(5))
    return [f"{d.day} {d:%b}" for d in days]


def wait_for_results(page, seconds):
    """Re-read the page each second until every table is full, or time runs out."""
    data = parse(page.inner_text("body"))
    for _ in range(seconds):
        if complete(data):
            break
        page.wait_for_timeout(1000)
        data = parse(page.inner_text("body"))
    return data


def latest_results(page):
    # The date / round tabs only appear once the site's data has arrived
    tabs = re.compile(r"^\s*(\d{1,2} [A-Z][a-z]{2}|MW\d+|R\d+|WC|F1|SF|PF|GF)\s*$")
    page.get_by_text(tabs).first.wait_for(timeout=60000)
    data = wait_for_results(page, 20)
    for label in earlier_tabs(data["date"]):
        if complete(data):
            break
        tab = page.get_by_text(label, exact=True)
        if tab.count():
            tab.first.click()
            page.wait_for_timeout(2000)
            data = wait_for_results(page, 15)
    return data


def scrape(browser, name, url):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    try:
        page.goto(url, wait_until="domcontentloaded")
        # Hide the first-visit "guided tour" pop-up, which blocks clicks
        page.add_style_tag(content='div.fixed.inset-0[class*="z-[200]"] { display: none !important; }')
        page.get_by_text(re.compile("top performers", re.I)).first.wait_for(timeout=45000)
        page.wait_for_timeout(3000)
        return latest_results(page)
    finally:
        page.screenshot(path=f"{name}.png", full_page=True)
        page.close()


def main(*urls):
    sites = dict(zip(SITES, urls)) if urls else SITES
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, url in sites.items():
            try:
                data = scrape(browser, name, url)
                if complete(data):
                    results[name] = data
                    print(f"{name}: OK ({data['date']})")
                else:
                    print(f"{name}: incomplete ({data['date']}). Check {name}.png")
            except Exception as error:
                print(f"{name}: failed ({str(error).splitlines()[0]}). Check {name}.png")
        browser.close()

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main(*sys.argv[1:])
