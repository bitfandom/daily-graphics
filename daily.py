"""Scrape all sites, then make graphics only for sports with new results."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SITES = ["bithoops", "bitfutbol", "bitfooty"]


def run(script):
    subprocess.run([sys.executable, script], check=True)


def fingerprint(d):
    """Identifies what the graphic shows, so hidden data changes don't count."""
    shown = [d["date"], d["top_performers"], d["pct_risers"][:3], d["pct_fallers"][:3]]
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def main():
    Path("data.json").unlink(missing_ok=True)
    run("scrape_all.py")
    results = json.loads(Path("data.json").read_text(encoding="utf-8"))

    # A scheduled run covers one sport; a manual run covers all three
    sport = os.environ.get("SPORT")
    wanted = [sport] if sport else SITES
    results = {s: d for s, d in results.items() if s in wanted}

    played = {s: d.pop("played", None) for s, d in results.items()}

    record, stories = Path("posted.json"), Path("stories.json")
    posted, history = load(record), load(stories)
    hashes = {s: hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()
              for s, d in results.items()}
    for s, d in results.items():
        # Images made before this tracking existed count as already posted
        if s not in history:
            history[s] = [fingerprint(d)] if posted.get(s) == hashes[s] else []
    stories.write_text(json.dumps(history, indent=2))
    fresh = {s: d for s, d in results.items() if fingerprint(d) not in history[s]}

    if fresh:
        Path("data.json").write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
        run("make_graphics.py")
        folder = Path("graphics") / datetime.now(ZoneInfo("Australia/Melbourne")).date().isoformat()
        folder.mkdir(parents=True, exist_ok=True)
        for site in fresh:
            shutil.move(f"{site}_graphic.jpg", folder / f"{site}.jpg")
            (folder / f"{site}.id").write_text(fingerprint(fresh[site]))
            (folder / f"{site}.played").write_text(played[site] or "")
            posted[site] = hashes[site]
        record.write_text(json.dumps(posted, indent=2))
    else:
        print("No new results")

    # Fail the run (GitHub emails you) if any site could not be scraped
    missing = [s for s in wanted if s not in results]
    if missing:
        sys.exit(f"Could not scrape: {', '.join(missing)}")


if __name__ == "__main__":
    main()
