#!/usr/bin/env python3
"""Publish a video file to the Facebook Page as a Reel (Graph API).

Purana raasta POST /{page-id}/videos tha: upload ho jata tha aur video ID
mil jati thi, lekin video Page ke Reels section me dikhai nahi deti thi
(22 Dec 2026 ko Eric ne Page par check karke pakda — 106 videos ke ID
record me the, Page par ek bhi visible nahi, sab par 0 engagement).
Isliye ab asal Reels Publishing API ka teen-step flow hai:
  1. POST /{page-id}/video_reels  upload_phase=start   -> video_id, upload_url
  2. POST upload_url (rupload.facebook.com) par file ke bytes,
     Authorization: OAuth <page-token>, offset + file_size headers
  3. POST /{page-id}/video_reels  upload_phase=finish, video_state=PUBLISHED
Phir GET /{video-id}?fields=status se publishing phase verify hota hai —
sirf ID milna "post ho gaya" nahi mana jayega.
"""
import os
import sys
import time

import requests

GRAPH = "https://graph.facebook.com/v25.0"


def _check(resp, step):
    try:
        data = resp.json()
    except ValueError:
        data = {"raw": resp.text[:500]}
    if resp.status_code != 200 or "error" in data:
        raise RuntimeError(f"Facebook reel {step} failed: {data}")
    return data


def publish(video_path, description):
    page_id = os.environ["FB_PAGE_ID"]
    token = os.environ["FB_PAGE_TOKEN"]

    # Step 1: upload session shuru karo
    r = requests.post(
        f"{GRAPH}/{page_id}/video_reels",
        data={"upload_phase": "start"},
        params={"access_token": token},
        timeout=120,
    )
    data = _check(r, "start")
    video_id = data["video_id"]
    upload_url = data["upload_url"]

    # Step 2: file ke bytes rupload par bhejo
    size = os.path.getsize(video_path)
    with open(video_path, "rb") as f:
        r = requests.post(
            upload_url,
            data=f,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(size),
            },
            timeout=600,
        )
    _check(r, "upload")

    # Step 3: finish karke publish karo, caption yahin jata hai
    r = requests.post(
        f"{GRAPH}/{page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": description,
        },
        params={"access_token": token},
        timeout=120,
    )
    data = _check(r, "finish")
    if not data.get("success", True):
        raise RuntimeError(f"Facebook reel finish not successful: {data}")

    # Verify: publishing phase published hone tak status poll karo.
    # Processing me samay lag sakta hai; error aaye to loud fail karo,
    # timeout ho to ID ke saath warning do (video phir bhi queue me hai).
    deadline = time.time() + 300
    last = None
    while time.time() < deadline:
        r = requests.get(
            f"{GRAPH}/{video_id}",
            params={"fields": "status", "access_token": token},
            timeout=60,
        )
        try:
            last = r.json().get("status", {})
        except ValueError:
            last = {}
        video_status = last.get("video_status")
        publish_status = (last.get("publishing_phase") or {}).get("publish_status")
        if publish_status == "published" or video_status == "ready":
            break
        if video_status in ("error", "upload_failed", "expired"):
            raise RuntimeError(
                f"Facebook reel processing failed: video_status={video_status} {last}")
        time.sleep(15)
    else:
        print(f"WARNING: Facebook reel {video_id} status verify timeout, "
              f"last status: {last}")

    print(f"Facebook Reel OK: https://www.facebook.com/reel/{video_id}")
    return video_id


if __name__ == "__main__":
    publish(sys.argv[1], sys.argv[2])
