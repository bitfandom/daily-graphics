"""Post the newest graphic for one sport to your Instagram story."""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = os.environ.get("IG_API", "https://graph.facebook.com")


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


def main():
    sport = os.environ.get("SPORT", "bithoops")
    token = os.environ.get("IG_TOKEN", "").strip()
    user = os.environ.get("IG_USER_ID", "").strip()
    if not token or not user:
        sys.exit("IG_TOKEN or IG_USER_ID is missing from your repository secrets")

    images = sorted(Path("graphics").glob(f"*/{sport}.jpg"))
    if not images:
        sys.exit(f"No graphic found for {sport}")
    image = images[-1].as_posix()
    base = os.environ.get("IMAGE_BASE") or (
        f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY']}/main")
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

    call(f"{user}/media_publish", token, data={"creation_id": container})
    print("Posted to your story")


if __name__ == "__main__":
    main()
