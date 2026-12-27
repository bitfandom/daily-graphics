"""Send the finished Reel to TikTok and YouTube Shorts through Buffer.

A preview run saves drafts in Buffer (nothing goes public). A scheduled or
non-preview run posts straight away.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

API = "https://api.buffer.com"
SERVICES = ("youtube",)     # TikTok paused after a removal. To switch it back on: ("tiktok", "youtube")
OUT = Path("reel_out")

CREATE = """mutation Create($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id } }
    ... on MutationError { message }
  }
}"""


def ask(query, variables=None):
    request = urllib.request.Request(
        API, data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "bitfandom-reels",
                 "Authorization": f"Bearer {os.environ['BUFFER_KEY'].strip()}"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        sys.exit(f"Buffer said: {error.code} {error.read().decode()[:400]}")
    if body.get("errors"):
        sys.exit(f"Buffer said: {body['errors'][0].get('message')}")
    return body["data"]


def channels():
    """{'tiktok': id, 'youtube': id} for whatever is connected."""
    found = {}
    for org in ask("query { account { organizations { id } } }")["account"]["organizations"]:
        rows = ask("query C($id: OrganizationId!) { channels(input: {organizationId: $id}) "
                   "{ id service isDisconnected } }", {"id": org["id"]})["channels"]
        for c in rows:
            if c["service"] in SERVICES and not c["isDisconnected"]:
                found.setdefault(c["service"], c["id"])
    return found


def youtube_title(caption):
    """The caption's first line never names the mystery player."""
    first = caption.strip().split("\n")[0].replace("<", "").replace(">", "")
    title = f"Buy, sell or hold? {first}"
    if len(title) > 100:
        title = title[:100].rsplit(" ", 1)[0]
    return title


def post(service, channel, caption, video, draft):
    data = {"channelId": channel, "text": caption, "schedulingType": "automatic",
            "mode": "addToQueue" if draft else "shareNow", "assets": [{"video": {"url": video}}]}
    if draft:
        data["saveToDraft"] = True
    if service == "tiktok":     # cover: the frame the Instagram cover is taken from (2.5s, see reel_video.make)
        data["assets"][0]["video"]["metadata"] = {"thumbnailOffset": 2500}
    if service == "youtube":
        data["metadata"] = {"youtube": {"title": youtube_title(caption), "categoryId": "17"}}   # Sports
    else:
        data["metadata"] = {"tiktok": {"isAiGenerated": True}}      # the voice is AI, so say so
    result = ask(CREATE, {"input": data})["createPost"]
    if not result.get("post"):
        sys.exit(f"Buffer said: {result.get('message')}")


def main():
    draft = bool(os.environ.get("PREVIEW"))
    if not os.environ.get("BUFFER_KEY", "").strip():
        if draft:
            sys.exit("BUFFER_KEY is missing from your repository secrets")
        print("No BUFFER_KEY, so nothing sent to TikTok or YouTube")
        return
    # Buffer's free plan allows one YouTube Short per 24 hours, so only the evening Reel goes there
    if not draft and datetime.now(ZoneInfo("Australia/Melbourne")).hour < 14:
        print("youtube: morning Reel skipped (one Short a day), the evening one goes")
        return
    video = f"{os.environ['MEDIA_BASE']}/reel.mp4"
    for _ in range(10):
        try:
            urllib.request.urlopen(video, timeout=60).close()
            break
        except urllib.error.URLError:
            time.sleep(10)
    else:
        sys.exit("The video isn't online yet")
    caption = (OUT / "caption.txt").read_text(encoding="utf-8")
    found, failed = channels(), []
    for service in SERVICES:
        if service not in found:
            print(f"{service}: not connected in Buffer")
            failed.append(service)
            continue
        try:
            post(service, found[service], caption, video, draft)
            print(f"{service}: {'saved as a draft in Buffer' if draft else 'sent to post now'}")
        except SystemExit as error:
            print(f"{service}: {error}")
            failed.append(service)
    if failed:
        sys.exit(f"Not sent: {', '.join(failed)}")


if __name__ == "__main__":
    main()
