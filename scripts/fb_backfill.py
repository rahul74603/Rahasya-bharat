#!/usr/bin/env python3
"""Purani Rahasya Bharat videos ko Facebook Page par Reel bankar dobara dalo.

22 Dec 2026 ko pata chala ki purani 106 videos purane /videos raaste se
upload hui thi aur Page par ek bhi visible nahi thi. Eric ka faisla:
roz 5 purani videos (nayi 2 ke saath kul 7/day) YouTube se lekar asal
Reels API se dobara dalo, sabse purani pehle.

Har video ke baad backfill_state.json me record banta hai — jo ho gayi
woh dobara nahi jayegi. Publish publish_fb.publish() se hota hai jo
status verify karke hi success deta hai; ID milna kaafi nahi.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish_fb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "state.json")
TOPICS = os.path.join(ROOT, "topics.json")
BACKFILL = os.path.join(ROOT, "backfill_state.json")


def load(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def save_backfill(data):
    with open(BACKFILL, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def caption(topics, topic):
    outro = topics["outro_line"].replace("सब्सक्राइब कीजिए", "फॉलो कीजिए")
    slot_tag = "#ItihaasKiKahani" if topic["slot"] == "morning" else "#Rahasya"
    tags = ["#RahasyaBharat", "#HindiFacts", slot_tag]
    return f"{topic['hook']}\n\n{topic['desc_extra']}\n\n{outro}\n{' '.join(tags)}"


def download_youtube(yt_id, dest):
    url = f"https://www.youtube.com/shorts/{yt_id}"
    subprocess.run(
        [sys.executable, "-m", "yt_dlp",
         "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
         "--extractor-args",
         "youtube:player_client=android_vr,ios,web_safari,tv",
         "--merge-output-format", "mp4", "-o", dest, url],
        check=True, timeout=600)
    if not os.path.exists(dest) or os.path.getsize(dest) == 0:
        raise RuntimeError(f"download failed for {yt_id}")


def duration_seconds(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        capture_output=True, text=True, timeout=60)
    return float(out.stdout.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    args = ap.parse_args()

    state = load(STATE, {"posted": {}})
    topics = load(TOPICS, {"topics": []})
    by_id = {t["id"]: t for t in topics["topics"]}
    backfill = load(BACKFILL, {"done": {}, "skipped": {}})

    candidates = []
    for topic_id, entry in state["posted"].items():
        if topic_id in backfill["done"] or topic_id in backfill["skipped"]:
            continue
        yt = (entry.get("results") or {}).get("youtube") or {}
        yt_id = yt.get("id") if isinstance(yt, dict) else yt
        if not yt_id or topic_id not in by_id:
            continue
        candidates.append((entry.get("at", ""), topic_id, yt_id))
    candidates.sort()
    print(f"Backfill bachi hui videos: {len(candidates)} "
          f"(ho gayi: {len(backfill['done'])}, skip: {len(backfill['skipped'])})")

    done_now = 0
    for at, topic_id, yt_id in candidates:
        if done_now >= args.count:
            break
        topic = by_id[topic_id]
        print(f"[{topic_id}] YouTube {yt_id} se le raha hu...")
        with tempfile.TemporaryDirectory() as td:
            video = os.path.join(td, f"{topic_id}.mp4")
            download_youtube(yt_id, video)
            dur = duration_seconds(video)
            print(f"[{topic_id}] duration {dur:.1f}s, size {os.path.getsize(video)}B")
            if dur > 90:
                print(f"[{topic_id}] SKIP: 90s se lambi, Reel nahi banegi")
                backfill["skipped"][topic_id] = {
                    "reason": f"duration {dur:.1f}s > 90s",
                    "at": datetime.now(timezone.utc).isoformat()}
                save_backfill(backfill)
                continue
            reel_id = publish_fb.publish(video, caption(topics, topic))
        backfill["done"][topic_id] = {
            "fb_reel_id": reel_id,
            "youtube_id": yt_id,
            "at": datetime.now(timezone.utc).isoformat()}
        save_backfill(backfill)
        done_now += 1
        print(f"[{topic_id}] DONE: https://www.facebook.com/reel/{reel_id}")

    print(f"Is run me {done_now} video gayi. "
          f"Kul ho gayi: {len(backfill['done'])}, bachi: {len(candidates) - done_now}")


if __name__ == "__main__":
    main()
