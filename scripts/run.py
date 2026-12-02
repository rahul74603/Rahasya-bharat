#!/usr/bin/env python3
"""Rahasya Bharat — daily orchestrator (V2).

Flow per run:
  1. VAULT FIRST: any video built earlier but not fully published is
     retried — only on the platforms still missing it (duplicate-safe).
     A stuck queue blocks new builds for that slot, so videos never pile up.
  2. Otherwise pick the next script-ready topic, build the video, put it
     in the vault BEFORE publishing, then publish platform by platform,
     saving progress after every single platform.
  3. A topic is recorded as posted only when all active platforms have
     it. Threads counts as a platform only while its secrets are set
     (see threads_enabled) — without them the original three rule.

Design rules: nothing fails silently (any failure -> exit 1 -> red run);
a built video is never lost; the same script is never posted twice
(topic id + script fingerprint are both checked).

V2 additions: dynamic titles; topic-bank-low warning so the monthly
refresh is visible.

V2.1 (2026-12-02, owner's dynamic-SEO rule): metadata har video ke
apne content se banta hai — Gemini per video (gen_meta.generate);
AI na mile to gen_meta.fallback_meta (content-extractive). Fixed
hashtag pools aur rotation wali fallback KHATAM — banned hai.
Publish se pehle final SEO check (gen_meta.check_meta): fail ho to
ek baar fallback se repair, aur outcome entry/state me record —
kharab metadata chup-chaap kabhi nahi jata, aur check run ko
kabhi girata bhi nahi.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_meta
import gh_release
import make_video
import post_comment
import preflight
import publish_fb
import publish_ig
import publish_tg
import publish_threads
import publish_yt
import vault

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLATFORMS = ("facebook", "instagram", "youtube")
MAX_ATTEMPTS = 3  # failed runs before a pending video is quarantined
THREADS_RUNTIME_OFF = False  # preflight fail ho to is run ke liye Threads band
YOUTUBE_RUNTIME_OFF = False  # preflight fail ho to is run ke liye YouTube band
YT_BACKLOG_CAP = 10  # ek run me zyada se zyada itni parked videos YouTube par chadhengi


def youtube_enabled():
    """YouTube tabhi sakriya platform hai jab is run ke preflight ne uska
    token zinda paya ho. Token mara ho (2026-11-18: channel wala Google
    account disable ho gaya, appeal chal rahi hai) to YouTube us run ke
    liye band — video baaki platforms par jati hai aur YouTube ke liye
    vault ke yt_backlog me park ho jati hai. Token wapas zinda hote hi
    backlog apne aap drain hota hai (drain_yt_backlog dekho)."""
    return not YOUTUBE_RUNTIME_OFF


def threads_enabled():
    """Threads tabhi platform banta hai jab uske dono secrets maujood
    hon. Secrets na hon to pipeline purani teen platforms par hi chalti
    hai — nayi cheez ki wajah se post kabhi nahi rukti."""
    if THREADS_RUNTIME_OFF:
        return False
    return bool(os.environ.get("THREADS_USER_ID")
                and os.environ.get("THREADS_ACCESS_TOKEN"))


def entry_platforms(entry):
    """Is entry ke sakriya platforms ki list. Threads on ho to purani
    pending entries me bhi uska khana ban jata hai (setdefault), taaki
    vault retry use bhi gin le; off ho to woh gin-ti me aata hi nahi."""
    plats = ["facebook", "instagram"]
    if youtube_enabled():
        plats.append("youtube")
    if threads_enabled():
        entry["platforms"].setdefault(
            "threads", {"status": "pending", "id": None, "error": None})
        plats.append("threads")
    return plats


def _yt_tags_for(entry):
    """YouTube tags is entry ke liye. Nayi entries me yt_tags pehle
    se hota hai; purani vault entries (dynamic metadata se pehle ki)
    ke liye unke APNE title se tags banao — fixed generic list
    kabhi nahi (2026-12-02 ka dynamic-SEO niyam)."""
    if entry.get("yt_tags"):
        return entry["yt_tags"]
    base = (entry.get("yt_title") or entry.get("title") or "")
    base = base.replace("|", " ").replace("—", " ")
    words = [w for w in re.split(r"\s+", base) if len(w) >= 3]
    tags = []
    if len(words) >= 2:
        tags.append(" ".join(words[:2]))
    tags += words[:4]
    return tags or ["Rahasya Bharat"]


def load(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return json.load(f)


def save(name, obj):
    with open(os.path.join(ROOT, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def ist_now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))


def fingerprint(topic):
    return hashlib.sha256((topic.get("script") or "").encode("utf-8")).hexdigest()[:16]


def pick_topic(topics, posted_ids, done_fingerprints, slot):
    """Next script-ready topic for the slot, skipping anything already
    posted — by topic id OR by identical script under another id."""
    for t in topics["topics"]:
        if t["slot"] != slot or t["id"] in posted_ids:
            continue
        if not t.get("script"):
            continue
        if fingerprint(t) in done_fingerprints:
            print(f"skip (same script already posted): {t['id']}")
            continue
        return t
    return None


def script_ready_left(topics, posted_ids, slot):
    return sum(1 for t in topics["topics"]
               if t["slot"] == slot and t["id"] not in posted_ids and t.get("script"))


def _prev_hashtags(state):
    """Pichhli posted video ke hashtags (state.json se) — final SEO
    check unse takraav (bilkul waisa hi set) pakadta hai. Purane
    records me hashtags nahi hain — tab None (check woh hissa
    chhod deta hai)."""
    posted = state.get("posted", {})
    if not posted:
        return None
    last_id = max(posted, key=lambda k: posted[k].get("at", ""))
    return posted[last_id].get("hashtags")


def _seo_check(meta, topics, topic, prev_hashtags):
    """gen_meta.check_meta ka fail-safe wrapper — validator ki koi
    bhi gadbad run ko kabhi nahi gira sakti; error khud ek problem
    bankar record hoti hai."""
    try:
        return gen_meta.check_meta(meta, topics, topic, prev_hashtags)
    except Exception as e:
        return [f"seo validator error: {e}"]


def attempt(entry, name, fn):
    try:
        pid = fn()
        entry["platforms"][name] = {"status": "done", "id": str(pid), "error": None}
        print(f"[OK] {name}: {pid}")
        return True
    except Exception as e:  # report and continue with other platforms
        entry["platforms"][name] = {"status": "pending", "id": None, "error": str(e)}
        print(f"[FAIL] {name}: {e}")
        return False


def save_manifest_safe(manifest):
    """A manifest save must never kill a publish in progress (2026-11-04:
    a transient GitHub 502 on the save after Facebook succeeded crashed
    the run before Instagram/YouTube were even attempted). vault.save_
    manifest already retries 5xx; if it still fails, warn loudly and let
    publishing continue — the end-of-publish save in publish_entry and
    finish_entry's save remain the loud, run-failing checkpoints."""
    try:
        vault.save_manifest(manifest)
        return True
    except Exception as e:
        print(f"[WARN] vault manifest save failed (publishing continues, "
              f"save will be retried): {e}")
        return False


def publish_entry(manifest, topic_id, entry, video_path):
    """Publish one vault entry on every platform still missing it.
    Manifest is saved after EACH platform, so progress is never lost."""
    warnings = []
    manifest_saved = True

    def ig_flow():
        rid, tag, url = gh_release.create_public_copy(video_path)
        try:
            return publish_ig.publish(url, entry["caption"])
        finally:
            try:
                gh_release.delete_public_copy(rid, tag)
            except Exception as e:
                warnings.append(f"ig temp-release cleanup: {e}")

    def threads_flow():
        rid, tag, url = gh_release.create_public_copy(video_path)
        try:
            return publish_threads.publish(url, social)
        finally:
            try:
                gh_release.delete_public_copy(rid, tag)
            except Exception as e:
                warnings.append(f"threads temp-release cleanup: {e}")

    # Platform variants (spec point 6): Instagram ko entry['caption'],
    # Facebook/Threads ko entry['fb_caption'] (purani entries me
    # fb_caption nahi hai — wahan caption hi chalega).
    social = entry.get("fb_caption") or entry["caption"]
    plats = entry_platforms(entry)
    jobs = {
        "facebook": lambda: publish_fb.publish(video_path, social),
        "instagram": ig_flow,
        "youtube": lambda: publish_yt.publish(
            video_path, entry["yt_title"], entry["description"],
            _yt_tags_for(entry)),
        "threads": threads_flow,
    }
    for name in plats:
        if entry["platforms"][name]["status"] == "done":
            print(f"[skip] {name} already posted for {topic_id}")
            continue
        attempt(entry, name, jobs[name])
        manifest_saved = save_manifest_safe(manifest)
    if not manifest_saved:
        # One last loud attempt before returning: if this raises, the
        # run fails visibly instead of silently losing track of what
        # was posted — but every platform has had its chance by now.
        vault.save_manifest(manifest)
    if warnings:
        print("warnings:", warnings)
    return all(entry["platforms"][p]["status"] == "done" for p in plats)


QUESTION_FALLBACK = {
    "morning": "आपको क्या लगता है — क्या आप इस जगह की ये कहानी पहले से जानते थे? Comment में बताइए 👇",
    "evening": "आपको क्या लगता है — ये सच है या किंवदंती? Comment में अपनी राय बताइए 👇",
}


def _tg_caption(entry):
    p = entry["platforms"]
    lines = [entry.get("fb_caption") or entry["caption"], ""]
    if p["youtube"].get("id"):
        lines.append(f"▶️ YouTube: https://youtu.be/{p['youtube']['id']}")
    lines.append("📸 Instagram: https://www.instagram.com/rahasyabharatt/")
    lines.append("📘 Facebook: https://www.facebook.com/rahasyabharatt")
    return "\n".join(lines)


def try_extras(manifest, topic_id, entry, video_path=None):
    """Pinned-question comments + Telegram post — garnish, never a gate.
    The video is already posted; each extra is attempted once per run,
    recorded in entry['extras'], and failures are printed loudly but
    change nothing about the video's posted status."""
    question = entry.get("question") or QUESTION_FALLBACK.get(entry["slot"], "")
    entry.setdefault("extras", {})
    jobs = {
        "facebook": lambda: post_comment.comment_facebook(
            entry["platforms"]["facebook"]["id"], question),
        "instagram": lambda: post_comment.comment_instagram(
            entry["platforms"]["instagram"]["id"], question),
        "youtube": lambda: post_comment.comment_youtube(
            entry["platforms"]["youtube"]["id"], question),
    }
    for name in PLATFORMS:
        if entry["platforms"][name]["status"] != "done":
            continue
        if entry["extras"].get(name, {}).get("status") == "done":
            continue
        try:
            cid = jobs[name]()
            entry["extras"][name] = {"status": "done", "id": str(cid), "error": None}
            print(f"[OK] {name} sawal comment: {cid}")
        except Exception as e:
            entry["extras"][name] = {"status": "failed", "id": None, "error": str(e)}
            print(f"[FAIL] {name} sawal comment (video posted hai, ye extra hai): {e}")
        save_manifest_safe(manifest)

    # Telegram — channel ki apni audience, teeno bade platforms ke
    # algorithm se azaad. Video file chahiye, isliye sirf tab jab
    # caller ne video_path diya ho aur dono secrets lage hon.
    if (video_path and os.environ.get("TELEGRAM_BOT_TOKEN")
            and os.environ.get("TELEGRAM_CHAT_ID")
            and entry["extras"].get("telegram", {}).get("status") != "done"):
        try:
            mid = publish_tg.publish(video_path, _tg_caption(entry))
            entry["extras"]["telegram"] = {
                "status": "done", "id": str(mid), "error": None}
            print(f"[OK] telegram post: {mid}")
        except Exception as e:
            entry["extras"]["telegram"] = {
                "status": "failed", "id": None, "error": str(e)}
            print(f"[FAIL] telegram post (extra hai, video posted hai): {e}")
        save_manifest_safe(manifest)


def finish_entry(manifest, state, topic_id, entry):
    """All platforms have it: clear the vault slot, remember it forever."""
    try:
        vault.delete_video(entry["video_asset"])
    except Exception as e:
        print("vault video delete warning:", e)
    manifest["pending"].pop(topic_id, None)
    manifest["done"][topic_id] = {
        "fingerprint": entry["fingerprint"], "at": ist_now().isoformat(timespec="seconds"),
    }
    vault.save_manifest(manifest)
    state.setdefault("posted", {})[topic_id] = {
        "at": ist_now().isoformat(timespec="seconds"),
        "slot": entry["slot"],
        "results": {p: entry["platforms"][p]["id"] for p in entry["platforms"]},
        "failures": [],
        "fingerprint": entry["fingerprint"],
        "comments": {p: s.get("status") for p, s in entry.get("extras", {}).items()},
        "hashtags": entry.get("hashtags"),
        "main_keyword": entry.get("main_keyword"),
        "meta_source": entry.get("meta_source"),
        "seo_check": entry.get("seo_check"),
    }
    save("state.json", state)


def park_yt_backlog(manifest, state, topic_id, entry):
    """YouTube band hai lekin baaki sakriya platforms par video ja chuki
    hai: entry pending se hatakar yt_backlog me park karo. Video vault me
    SURAKSHIT rehti hai (delete NAHI hoti), topic state me posted gina
    jata hai taaki dobara build/post na ho, aur YouTube token zinda hote
    hi drain_yt_backlog use wahan chadha dega."""
    manifest.setdefault("yt_backlog", {})
    manifest["pending"].pop(topic_id, None)
    manifest["yt_backlog"][topic_id] = entry
    vault.save_manifest(manifest)
    state.setdefault("posted", {})[topic_id] = {
        "at": ist_now().isoformat(timespec="seconds"),
        "slot": entry["slot"],
        "results": {p: entry["platforms"][p]["id"] for p in entry["platforms"]},
        "failures": ["youtube deferred — channel account band hai, video backlog me park hai"],
        "fingerprint": entry["fingerprint"],
        "comments": {p: s.get("status") for p, s in entry.get("extras", {}).items()},
        "youtube_deferred": True,
        "hashtags": entry.get("hashtags"),
        "main_keyword": entry.get("main_keyword"),
        "meta_source": entry.get("meta_source"),
        "seo_check": entry.get("seo_check"),
    }
    save("state.json", state)
    print(f"YT BACKLOG: {topic_id} — video vault me park hai; YouTube "
          "wapas aate hi apne aap chadh jayegi.")


def drain_yt_backlog(manifest, state):
    """YouTube token zinda hai aur backlog me videos park hain to unhe
    purani-se-nayi order me YouTube par chadhao (ek run me cap tak).
    Safal upload par state ka record pura hota hai aur vault ki video
    saaf hoti hai; fail ho to entry backlog me hi rehti hai — koi
    quarantine nahi, koi nuksan nahi."""
    backlog = manifest.setdefault("yt_backlog", {})
    if not backlog:
        return
    if not youtube_enabled():
        print(f"YT BACKLOG: {len(backlog)} video(s) YouTube ke intezaar me "
              "park hain (token abhi bhi band hai).")
        return
    ids = sorted(backlog, key=lambda k: backlog[k].get("built_at", ""))
    print(f"YT BACKLOG DRAIN: {len(ids)} video(s) park hain — purani se "
          f"nayi, is run me zyada se zyada {YT_BACKLOG_CAP}.")
    for topic_id in ids[:YT_BACKLOG_CAP]:
        entry = backlog[topic_id]
        print(f"yt backlog upload: {topic_id}")
        with tempfile.TemporaryDirectory() as td:
            video_path = vault.get_video(entry["video_asset"],
                                         os.path.join(td, f"{topic_id}.mp4"))
            ok = attempt(entry, "youtube", lambda: publish_yt.publish(
                video_path, entry["yt_title"], entry["description"],
                _yt_tags_for(entry)))
            if not ok:
                vault.save_manifest(manifest)
                continue
            try_extras(manifest, topic_id, entry, video_path)
        try:
            vault.delete_video(entry["video_asset"])
        except Exception as e:
            print("vault video delete warning:", e)
        backlog.pop(topic_id, None)
        manifest["done"][topic_id] = {
            "fingerprint": entry["fingerprint"],
            "at": ist_now().isoformat(timespec="seconds"),
        }
        vault.save_manifest(manifest)
        posted = state.setdefault("posted", {}).get(topic_id)
        if posted is not None:
            posted.setdefault("results", {})["youtube"] = \
                entry["platforms"]["youtube"]["id"]
            posted["failures"] = []
            posted.pop("youtube_deferred", None)
            posted["comments"] = {
                p: s.get("status") for p, s in entry.get("extras", {}).items()}
            save("state.json", state)
        print(f"YT BACKLOG DONE: {topic_id} — YouTube par chadh gayi.")


def process_vault(manifest, state, slot):
    """Retry this slot's pending videos. Returns how many are STILL
    incomplete afterwards (those block new builds for the slot)."""
    stuck = 0
    for topic_id in list(manifest["pending"].keys()):
        entry = manifest["pending"][topic_id]
        if entry["slot"] != slot:
            continue
        print(f"vault retry: {topic_id}")
        with tempfile.TemporaryDirectory() as td:
            video_path = vault.get_video(entry["video_asset"],
                                         os.path.join(td, f"{topic_id}.mp4"))
            if publish_entry(manifest, topic_id, entry, video_path):
                try_extras(manifest, topic_id, entry, video_path)
                if entry["platforms"]["youtube"]["status"] == "done":
                    finish_entry(manifest, state, topic_id, entry)
                else:
                    park_yt_backlog(manifest, state, topic_id, entry)
            else:
                entry["attempts"] = entry.get("attempts", 0) + 1
                if entry["attempts"] >= MAX_ATTEMPTS:
                    entry["quarantined_at"] = ist_now().isoformat(timespec="seconds")
                    entry["quarantine_reason"] = (
                        f"still incomplete after {entry['attempts']} failed runs")
                    manifest["quarantined"][topic_id] = entry
                    manifest["pending"].pop(topic_id, None)
                    vault.save_manifest(manifest)
                    print(f"QUARANTINED: {topic_id} — video kept in the vault, "
                          "no longer blocking new builds. Manual review needed.")
                else:
                    vault.save_manifest(manifest)
                    stuck += 1
    return stuck


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", choices=["morning", "evening"], required=True)
    ap.add_argument("--dry-run", action="store_true",
                    help="build the video but do not publish or update state")
    args = ap.parse_args()

    topics = load("topics.json")
    state = load("state.json")

    if args.dry_run:
        topic = pick_topic(topics, set(state.get("posted", {})),
                           {v.get("fingerprint") for v in state.get("posted", {}).values()},
                           args.slot)
        if topic is None:
            print(f"ERROR: no script-ready topic left for slot={args.slot}.")
            return 2
        workdir = os.path.join(ROOT, "build", f"{ist_now():%Y%m%d}-{args.slot}-{topic['id']}")
        built = make_video.build(topic, workdir)
        print("dry-run: skipping publish. video at", built["video"])
        return 0

    # 0) Preflight — tokens pehle, mehnat baad me. Ek bhi platform ki
    #    credential mari ho to run yahin laal, wajah ke saath.
    failed = []
    for name, ok, detail in preflight.check_all():
        print(f"preflight {name}: {'OK' if ok else 'FAIL'} — {detail}")
        if ok:
            continue
        if name == "youtube":
            # YouTube bhi OPTIONAL hai (2026-11-18 se): channel wala
            # Google account disable ho gaya hai aur appeal chal rahi
            # hai. Token mara ho to is run ke liye YouTube band — video
            # baaki platforms par jayegi aur YouTube ke liye yt_backlog
            # me park hogi; token zinda hote hi backlog apne aap drain.
            globals()["YOUTUBE_RUNTIME_OFF"] = True
            print("WARNING: YouTube is run ke liye band — video baaki "
                  "platforms par jayegi; YouTube ke liye backlog me park hogi.")
            continue
        if name == "threads":
            # Threads OPTIONAL hai — uski credential gadbad ho to sirf
            # Threads is run me band rahega, baaki pipeline HAR haal me
            # chalegi. (2026-11-10: naye Threads check ne 9 Nov shaam aur
            # 10 Nov subah ke do poore run gira diye the — preflight fail
            # par run rukne se video bani hi nahi.)
            globals()["THREADS_RUNTIME_OFF"] = True
            print("WARNING: Threads is run ke liye band — baaki platforms "
                  "par video jayegi; Threads credential baad me theek hogi.")
            continue
        failed.append(name)
    if failed:
        print(f"PREFLIGHT FAILED: {', '.join(failed)} — fix the credential "
              "first; nothing was built or posted.")
        return 3

    manifest = vault.load_manifest()
    manifest.setdefault("quarantined", {})
    manifest.setdefault("yt_backlog", {})
    drain_yt_backlog(manifest, state)
    for qid in manifest["quarantined"]:
        print(f"WARNING: {qid} is QUARANTINED in the vault (video safe, "
              "not blocking). Manual review needed to retry or drop it.")
    posted_ids = (set(state.get("posted", {})) | set(manifest["done"])
                  | set(manifest["quarantined"]) | set(manifest["yt_backlog"]))
    done_fps = {v.get("fingerprint") for v in state.get("posted", {}).values()}
    done_fps |= {v.get("fingerprint") for v in manifest["done"].values()}
    done_fps |= {v.get("fingerprint") for v in manifest["quarantined"].values()}
    done_fps |= {v.get("fingerprint") for v in manifest["yt_backlog"].values()}

    # 1) Vault first — kal ki adhuri video aaj ki nayi video se pehle.
    stuck = process_vault(manifest, state, args.slot)
    if stuck:
        print(f"ERROR: {stuck} pending video(s) for slot={args.slot} still "
              "incomplete — not building a new one until the queue clears.")
        return 1
    posted_ids = (set(state.get("posted", {})) | set(manifest["done"])
                  | set(manifest["quarantined"]) | set(manifest["yt_backlog"]))

    # 2) Next topic.
    topic = pick_topic(topics, posted_ids, done_fps, args.slot)
    left = script_ready_left(topics, posted_ids, args.slot)
    if left <= 3:
        print(f"WARNING: TOPIC BANK LOW — only {left} script-ready topic(s) "
              f"left for slot={args.slot}. Monthly topic refresh due.")
    if topic is None:
        print(f"ERROR: no script-ready topic left for slot={args.slot}. "
              "Add narration scripts in topics.json — refusing to post filler.")
        return 2
    print(f"topic: {topic['id']} — {topic['title']}")

    workdir = os.path.join(ROOT, "build", f"{ist_now():%Y%m%d}-{args.slot}-{topic['id']}")
    built = make_video.build(topic, workdir)

    # Metadata — dynamic SEO (2026-12-02): Gemini har video ke
    # content se banata hai; AI na mile to gen_meta ka
    # content-extractive fallback (usi topic ke shabdon se — fixed
    # pools/rotation banned). Publish se pehle FINAL CHECK: fail ho
    # to ek baar fallback se repair; outcome entry aur state me
    # record hota hai — kharab metadata chup-chaap kabhi nahi jata,
    # aur check kabhi run ko girata bhi nahi.
    meta = gen_meta.generate(topics, topic)
    meta_source = "ai"
    if not meta:
        meta = gen_meta.fallback_meta(topics, topic)
        meta_source = "extractive"
    prev_hashtags = _prev_hashtags(state)
    problems = _seo_check(meta, topics, topic, prev_hashtags)
    if problems and meta_source == "ai":
        print(f"SEO CHECK: AI metadata me khami — {problems}; "
              "extractive fallback se repair ki koshish")
        meta = gen_meta.fallback_meta(topics, topic)
        meta_source = "extractive-repair"
        problems = _seo_check(meta, topics, topic, prev_hashtags)
    seo_check = {"ok": not problems, "problems": problems}
    if problems:
        print(f"SEO CHECK FAILED (post phir bhi hogi, par record ho "
              f"gaya hai): {problems}")
    else:
        print(f"SEO CHECK OK — source: {meta_source}, "
              f"main keyword: {meta.get('main_keyword')}")
    caption, description = meta["caption"], meta["description"]
    yt_title, yt_tags = meta["yt_title"], meta["yt_tags"]
    fb_caption = meta.get("fb_caption") or caption
    hashtags = meta.get("hashtags") or []
    main_keyword = meta.get("main_keyword")
    question = meta.get("question")
    print(f"metadata: {meta_source} (title/tags is video ke hisaab se)")
    if built.get("music"):
        description += f"\n\n🎵 Background music: {built['music']}"

    # 3) Vault BEFORE publishing — the built video can no longer be lost.
    entry = {
        "slot": args.slot, "title": topic["title"], "yt_title": yt_title,
        "caption": caption, "fb_caption": fb_caption,
        "description": description, "yt_tags": yt_tags,
        "hashtags": hashtags, "main_keyword": main_keyword,
        "meta_source": meta_source, "seo_check": seo_check,
        "question": question,
        "fingerprint": fingerprint(topic),
        "attempts": 0,
        "built_at": ist_now().isoformat(timespec="seconds"),
        "video_asset": vault.put_video(topic["id"], built["video"]),
        "platforms": {p: {"status": "pending", "id": None, "error": None}
                      for p in PLATFORMS},
    }
    if threads_enabled():
        entry["platforms"]["threads"] = {
            "status": "pending", "id": None, "error": None}
    manifest["pending"][topic["id"]] = entry
    vault.save_manifest(manifest)
    print(f"vault: {topic['id']} stored (asset {entry['video_asset']})")

    # 4) Publish; on any failure the entry stays in the vault for next run.
    if publish_entry(manifest, topic["id"], entry, built["video"]):
        try_extras(manifest, topic["id"], entry, built["video"])
        if entry["platforms"]["youtube"]["status"] == "done":
            finish_entry(manifest, state, topic["id"], entry)
        else:
            park_yt_backlog(manifest, state, topic["id"], entry)
        print(json.dumps({"posted": topic["id"], "ok": [
            p for p, s in entry["platforms"].items() if s["status"] == "done"]},
            ensure_ascii=False))
        return 0
    entry["attempts"] = entry.get("attempts", 0) + 1
    vault.save_manifest(manifest)
    print(f"PARTIAL: {topic['id']} stays in the vault (attempt "
          f"{entry['attempts']}/{MAX_ATTEMPTS}) — the next run will retry "
          "only the missing platforms.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
