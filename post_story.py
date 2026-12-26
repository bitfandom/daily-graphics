"""Post the newest graphic for one sport to your Instagram story."""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

API = os.environ.get("IG_API", "https://graph.facebook.com")


def commit():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


# Post only if a game was played this recently, so off-seasons are skipped
MAX_DAYS_OLD = 3

# Sports that aren't live yet: nothing is posted for them before this date
LAUNCH = {"bitfutbol": date(2027, 8, 1)}


def today():
    return datetime.now(ZoneInfo("Australia/Melbourne")).date()


def recent_games(image):
    note = image.with_suffix(".played")
    if not note.exists() or not note.read_text():
        return False
    return 0 <= (today() - date.fromisoformat(note.read_text())).days <= MAX_DAYS_OLD


def call(path, token, data=None, params=None):
    url = f"{API}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    body = urllib.parse.urlencode(data).encode() if data else None
    request = urllib.request.Request(url, data=body, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        sys.exit(f"Instagram said: {error.read().decode()}")


def read(name):
    path = Path(name)
    return json.loads(path.read_text()) if path.exists() else {}


def post(sport):
    if sport in LAUNCH and today() < LAUNCH[sport]:
        print(f"{sport}: not live until {LAUNCH[sport]:%d %B %Y}, not posting")
        return
    token = os.environ.get("IG_TOKEN", "").strip()
    user = os.environ.get("IG_USER_ID", "").strip()
    if not token or not user:
        sys.exit("IG_TOKEN or IG_USER_ID is missing from your repository secrets")

    images = sorted(Path("graphics").glob(f"*/{sport}.jpg"))
    if not images:
        sys.exit(f"No graphic found for {sport}")
    image = images[-1].as_posix()
    marker = images[-1].with_suffix(".id")
    if not recent_games(images[-1]):
        print(f"{sport}: no games in the last {MAX_DAYS_OLD} days, not posting")
        return
    history = read("stories.json")
    done = history.setdefault(sport, [])          # everything already posted
    if not marker.exists() or marker.read_text() in done:
        print(f"{sport}: nothing new to post")
        return

    base = os.environ.get("IMAGE_BASE") or (
        f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY']}/{commit()}")
    url = f"{base}/{image}"

    try:
        urllib.request.urlopen(url, timeout=60).close()
    except urllib.error.URLError:
        sys.exit("The image link doesn't open. Is the repository public?")

    print(f"Posting {image}")
    container = call(f"{user}/media", token, data={"media_type": "STORIES", "image_url": url})["id"]

    for _ in range(20):
        status = call(container, token, params={"fields": "status_code,status"})
        if status.get("status_code") == "FINISHED":
            break
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            sys.exit(f"Instagram could not process the image: {status.get('status')}")
        time.sleep(3)
    else:
        sys.exit("Instagram was still processing after a minute. Nothing was posted.")

    # Record first: if the connection drops mid-publish, skip rather than double post
    done.append(marker.read_text())
    Path("stories.json").write_text(json.dumps(history, indent=2))
    try:
        call(f"{user}/media_publish", token, data={"creation_id": container})
    except SystemExit:
        done.pop()                      # Instagram rejected it, so allow a retry
        Path("stories.json").write_text(json.dumps(history, indent=2))
        raise
    print(f"{sport}: posted to your story")


def main():
    sport = os.environ.get("SPORT")
    failed = []
    for name in [sport] if sport else ["bithoops", "bitfutbol", "bitfooty"]:
        try:
            post(name)
        except SystemExit as error:
            print(f"{name}: {error}")
            failed.append(name)
    if failed:
        sys.exit(f"Not posted: {', '.join(failed)}")


if __name__ == "__main__":
    main()
