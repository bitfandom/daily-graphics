"""Build the weekly carousel, then post it to Instagram once the run is approved.

    python weekly_post.py build bithoops      make the slides (if due)
    python weekly_post.py summary bithoops    show them on the GitHub run page
    python weekly_post.py publish bithoops    post them
Set PREVIEW=1 to build whatever the date, without recording or posting anything.
"""
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import post_story
import weekly_picks

STATE = Path("weekly.json")          # weeks already posted, per sport


def today():
    return datetime.now(ZoneInfo("Australia/Melbourne")).date()


def this_week():
    return (today() - timedelta(days=today().weekday())).isoformat()


def state():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def preview():
    return bool(os.environ.get("PREVIEW"))


def folder_for(site):
    return Path("weekly") / site / (this_week() + ("-preview" if preview() else ""))


def output(**values):
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a") as f:
            f.writelines(f"{k}={v}\n" for k, v in values.items())


def due(site):
    """Why nothing should be made, or None if a post is due."""
    launch = weekly_picks.LAUNCH.get(site)
    if launch and today() < launch:
        return f"posting starts {launch:%d %B %Y}"
    if not weekly_picks.month_open(site, today()):
        return "off season"
    if this_week() in state().get(site, []):
        return "already posted this week"
    return None


def build(site):
    output(ready="false")
    folder = folder_for(site)
    if not preview():
        reason = due(site)
        if reason:
            print(f"{site}: {reason}, nothing to do")
            return
        os.environ["SEASON_CHECK"] = "1"
        if (folder / "caption.txt").exists():
            print(f"{site}: this week's slides are already made")
            output(ready="true")
            return
    sys.argv = ["weekly_picks.py", site]
    if not weekly_picks.main():
        print(f"{site}: the season has finished, nothing to do")
        return
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.jpg"):        # an earlier run's slides can have other names
        old.unlink()
    for slide in sorted(Path(".").glob(f"{site}_slide*.jpg")):
        shutil.move(str(slide), folder / slide.name)
    shutil.move(f"caption_{site}.txt", folder / "caption.txt")
    Path(f"picks_{site}.json").unlink(missing_ok=True)
    output(ready="true")


def slides(site):
    found = sorted(folder_for(site).glob("*_slide*.jpg"))
    if len(found) != 7:
        sys.exit(f"Expected 7 slides in {folder_for(site)}, found {len(found)}")
    return found


def links(site):
    base = os.environ.get("IMAGE_BASE") or (
        f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY']}/{post_story.commit()}")
    return [f"{base}/{slide.as_posix()}" for slide in slides(site)]


def summary(site):
    images = " ".join(f'<img src="{url}" width="250">' for url in links(site))
    caption = (folder_for(site) / "caption.txt").read_text(encoding="utf-8")
    title = "Preview only, will not post" if preview() else "This week's carousel"
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write(f"## {site}: {title}\n\n{images}\n\n### Caption\n\n```\n{caption}\n```\n")


def wait_until_ready(container, token):
    for _ in range(30):
        status = post_story.call(container, token, params={"fields": "status_code,status"})
        if status.get("status_code") == "FINISHED":
            return
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            sys.exit(f"Instagram could not process an image: {status.get('status')}")
        time.sleep(3)
    sys.exit("Instagram was still processing. Nothing was posted.")


def publish(site):
    if preview():
        sys.exit("A preview is never posted")
    reason = due(site)                     # a late approval must not post twice or out of season
    if reason:
        print(f"{site}: {reason}, not posting")
        return
    token = os.environ.get("IG_TOKEN", "").strip()
    user = os.environ.get("IG_USER_ID", "").strip()
    if not token or not user:
        sys.exit("IG_TOKEN or IG_USER_ID is missing from your repository secrets")

    urls = links(site)                     # last week's folder is never picked up here
    for url in urls:
        try:
            urllib.request.urlopen(url, timeout=60).close()
        except urllib.error.URLError:
            sys.exit("A slide link doesn't open. Is the repository public?")

    children = []
    for url in urls:
        item = post_story.call(f"{user}/media", token,
                               data={"image_url": url, "is_carousel_item": "true"})["id"]
        wait_until_ready(item, token)
        children.append(item)
    caption = (folder_for(site) / "caption.txt").read_text(encoding="utf-8")
    carousel = post_story.call(f"{user}/media", token, data={
        "media_type": "CAROUSEL", "children": ",".join(children), "caption": caption})["id"]
    wait_until_ready(carousel, token)

    # Record first: if the connection drops mid-publish, skip rather than double post
    record = state()
    record.setdefault(site, []).append(this_week())
    before = record.get("first")          # so the next post leads with the other side
    record["first"] = "buy" if "_slide1_buy" in slides(site)[0].name else "sell"
    STATE.write_text(json.dumps(record, indent=2))
    try:
        post_story.call(f"{user}/media_publish", token, data={"creation_id": carousel})
    except SystemExit:
        record[site].pop()                 # Instagram rejected it, so allow a retry
        record["first"] = before
        STATE.write_text(json.dumps(record, indent=2))
        raise
    print(f"{site}: carousel posted")


if __name__ == "__main__":
    {"build": build, "summary": summary, "publish": publish}[sys.argv[1]](sys.argv[2])
