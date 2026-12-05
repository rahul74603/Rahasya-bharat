#!/usr/bin/env python3
"""Daily script DRAFTS by the provider chain — raw material for Muse's review.

Picks the next script-less topics (2 morning + 2 evening, in bank order)
and asks the AI provider chain for a narration draft each, saved to
drafts.json. Drafts are NEVER published directly: Muse reviews,
fact-checks and improves every draft before it enters topics.json
(channel quality gate). This script only guarantees the raw material
keeps flowing so the bank never runs dry.

PROVIDER CHAIN (Eric ka order, 2026-12-05 — Gemini bahar hai: us
account par free tier band hai, billing/appeal ka faisla baaki):
  1. OpenRouter          (OPENROUTER_API_KEY)
  2. NVIDIA NIM          (NVIDIA_API_KEY)
  3. Cloudflare Workers  (CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID)
  4. Groq                (GROQ_API_KEY)
Draft ka niyam: model round r me har provider apna r-th model chain
order me try karta hai; sab fail hon to sab me EK-EK RETRY; phir next
model round. Jo pehle safal, wahi jeeta. QC hamesha generator se ALAG
provider se hoti hai (chain order me pehla uplabdh jo generator na ho).
"""
import datetime as dt
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PER_SLOT = 2

# Model names ROT: providers retire models without asking (2026-11-03:
# gemini-2.0-flash AND llama-3.3-70b-versatile both started returning
# 404 the same week, and every draft silently failed). So never depend
# on one name — try the current model first, then the fallbacks; an env
# override, when set, is tried before all of them. Retired names were
# REMOVED 2026-11-04 (a dead last model hides the live models' real
# errors in the log), and every model's failure is printed by name.
OPENROUTER_MODELS = [m for m in dict.fromkeys([
    os.environ.get("OPENROUTER_MODEL"),
    # 2026-12-05 shaam ko LIVE /api/v1/models se verify — pehle wale
    # deepseek/qwen/gpt-oss :free IDs catalog se gayab the (har call 404).
    "nvidia/nemotron-3-ultra-550b-a55b:free", "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3.5-lightning:free", "openrouter/free",
]) if m]
NVIDIA_MODELS = [m for m in dict.fromkeys([
    os.environ.get("NVIDIA_MODEL"),
    # 2026-12-05 ko build.nvidia.com catalog se VERIFY kiye gaye free
    # endpoint IDs — DeepSeek aur Llama-3.3-70B wahan hain hi nahi.
    "moonshotai/kimi-k3.1-pro", "mistralai/mistral-large-4-1t-a52b",
]) if m]
CLOUDFLARE_MODELS = [m for m in dict.fromkeys([
    os.environ.get("CLOUDFLARE_MODEL"),
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
    "@cf/qwen/qwen3-30b-a3b-fp8",
]) if m]
GROQ_MODELS = [m for m in dict.fromkeys([
    os.environ.get("GROQ_MODEL"),
    "openai/gpt-oss-120b", "llama-3.1-8b-instant",
]) if m]

_LAST_PROVIDER = None  # pichhle draft ka vijeta provider (QC ke liye)


def _providers():
    """Chain, Eric ke order me. Jis provider ki key (aur Cloudflare ke
    liye account id) nahi hai, woh chain se bahar rehta hai."""
    cf_account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    return [
        {"name": "openrouter",
         "key": os.environ.get("OPENROUTER_API_KEY"),
         "base": "https://openrouter.ai/api/v1",
         "models": OPENROUTER_MODELS, "json_mode": True,
         "headers": {"HTTP-Referer": "https://studygyaan.in",
                     "X-Title": "Rahasya Bharat"}},
        {"name": "nvidia",
         "key": os.environ.get("NVIDIA_API_KEY"),
         "base": "https://integrate.api.nvidia.com/v1",
         "models": NVIDIA_MODELS, "json_mode": False},
        {"name": "cloudflare",
         "key": os.environ.get("CLOUDFLARE_API_TOKEN"),
         "base": (f"https://api.cloudflare.com/client/v4/accounts/"
                  f"{cf_account}/ai/v1") if cf_account else None,
         "models": CLOUDFLARE_MODELS, "json_mode": False},
        {"name": "groq",
         "key": os.environ.get("GROQ_API_KEY"),
         "base": "https://api.groq.com/openai/v1",
         "models": GROQ_MODELS, "json_mode": True},
    ]


def _oai_json(provider, model, prompt):
    """Ek OpenAI-compatible provider se ek model par JSON jawab.
    Fail ho to exception — chain aage badhti hai, kuch chhupta nahi."""
    import requests
    headers = {"Authorization": f"Bearer {provider['key']}"}
    headers.update(provider.get("headers") or {})
    body = {"model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.8}
    if provider.get("json_mode"):
        body["response_format"] = {"type": "json_object"}
    r = requests.post(f"{provider['base']}/chat/completions",
                      headers=headers, json=body, timeout=90)
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                  flags=re.M).strip()
    return json.loads(text)


def _draft_json(prompt):
    """Eric ki chain: model round r me har provider apna r-th model
    try karta hai; sab fail → sab me 1-1 retry (usi round par); phir
    next model round. Pehla safal jawab jeet-ta hai."""
    global _LAST_PROVIDER
    providers = [p for p in _providers() if p["key"] and p["base"]]
    if not providers:
        raise RuntimeError("no AI key set")
    errors = []
    rounds = max(len(p["models"]) for p in providers)
    for r in range(rounds):
        for attempt in (1, 2):
            for p in providers:
                if r >= len(p["models"]):
                    continue
                model = p["models"][r]
                try:
                    out = _oai_json(p, model, prompt)
                    _LAST_PROVIDER = p["name"]
                    print(f"gen_scripts: draft by {p['name']}/{model}")
                    return out
                except Exception as e:
                    print(f"gen_scripts: {p['name']} model {model} "
                          f"failed (round {r}, try {attempt}): {e}")
                    errors.append(f"{p['name']}/{model}: {e}")
    raise RuntimeError("; ".join(errors[-4:]))


def _qc(script, hook):
    """Generator se ALAG provider ki quality pre-check: kahani puri
    hai, saaf hai, interesting hai? Best-effort — koi provider na mile
    to None. Muse ki subah-wali review hi aakhri darwaza hai; ye
    score sirf batata hai pehle kahan dekhna hai."""
    prompt = f"""Tum ek sakht Hindi video-script reviewer ho. Neeche ek 60-90 second ki Shorts narration script ka draft hai. Use jaancho: (1) kahani PURI hai ya adhuri kat gayi hai? (2) koi spasht gadbadi, dohraav ya ajeeb jumla? (3) shuruaat rokne wali hai aur ant me agli video ki jhalak hai? (4) sunne me interesting hai?

Hook: {hook}
Script: {script}

SIRF ek JSON object do: {{"score": 1-10 ka number, "complete": true/false, "issues": ["chhoti chhoti samasyayein, agar hon"]}}"""
    for p in _providers():
        if not p["key"] or not p["base"] or p["name"] == _LAST_PROVIDER:
            continue
        for model in p["models"]:
            try:
                raw = _oai_json(p, model, prompt)
                score = int(raw.get("score") or 0)
                issues = [str(i)[:120] for i in (raw.get("issues") or [])][:5]
                return {"by": p["name"], "score": max(1, min(10, score)),
                        "complete": bool(raw.get("complete")),
                        "issues": issues}
            except Exception as e:
                print(f"gen_scripts: qc {p['name']} model {model} "
                      f"failed: {e}")
    return None


def _prompt(topic, next_title):
    slot_hi = "इतिहास की कहानी (सुबह)" if topic["slot"] == "morning" else "रहस्य/अनोखी जगह (शाम)"
    when = "कल सुबह" if topic["slot"] == "morning" else "कल शाम"
    return f"""Tum Hindi channel "Rahasya Bharat" ke liye ek Shorts video ki narration script ka DRAFT likh rahe ho. Series: {slot_hi}.
Video ka vishay (title): {topic['title']}
Jagah/vishay ki search query (andaz ke liye): {topic['image_query']}

SIRF ek JSON object do: {{"hook": "...", "desc_extra": "...", "script": "...", "stock_query": "..."}}

SCRIPT KE NIYAM (lazmi):
- script: Devanagari Hindi me 820-1000 characters ki boli jaane wali narration. Pehli line hook wali ho — wahi "hook" field me bhi do (ek chhoti si line jo 3 second me sunne wale ko rok de, "..." se shuru ho sakti hai jaise "एक गाँव... जहाँ...").
- Lehja: katha-vachak jaisa, aasan shabdon me, har 2-3 line me nayi baat ya mod — bore hone ki jagah na ho.
- IMAANDARI SABSE UPAR: sirf pakke, mashhoor tathya hi likho. Jo baat pakki na ho use "kaha jata hai" / "mana jata hai" karke likho. Kinwadanti ko kinwadanti hi kaho, use sach mat banao. Koi date, sankhya ya naam andaze se bilkul mat banao — shak ho to woh detail chhod do.
- CTA (har script me lazmi): ant me, tease wali line se PEHLE, ek natural si appeal ho — pehle usi kahani ke rahasya par ek chhota sa sawal jiska jawab sunne wala comment me dena chahe (jaise "aapko kya lagta hai — ye sach hai ya kinwadanti? comment me bataiye"), phir ek pyari si line me YouTube par subscribe aur Instagram/Facebook par follow karne ki appeal. Lafz kahani ke hisaab se badalte raho — har video me ek-si ghisi-piti line bilkul nahi, aur kahani ke beech me CTA mat ghusedo.
- Ant ki aakhri line me agli video ka tease ho: "{when} — {next_title}" ki tarz par ek chhoti si jhalak.
- desc_extra: ek line me video ka saar (caption ke liye).
- stock_query: 2-4 angrezi shabdon me stock video ki khoj — sirf MAHAUL ke liye (jaise pahad, kohra, mandir ki ghanti, udte pakshi); asli jagah ka naam mat do, mahaul do."""


def _next_title(topics, topic):
    same = [t for t in topics if t["slot"] == topic["slot"]]
    i = same.index(topic)
    nxt = same[(i + 1) % len(same)]
    return nxt["title"].split("|")[0].strip()


REFILL_TARGET = 6   # har slot me script-less + undrafted topics ka kam se kam stock
REFILL_MAX = 4      # ek run me ek slot ke liye zyada se zyada naye topics


def _topic_ideas_prompt(slot, existing_titles, n):
    if slot == "morning":
        kind = ("Itihaas ki Kahani (subah ki series): Bharat ke aitihasik "
                "sthan, raja-rani, prachin mandir, kile aur unki dastaan")
    else:
        kind = ("Rahasya / Anokhi Jagah (shaam ki series): Bharat ki "
                "unsuljhi jagahen, rahasya, kinwadantiyan, anokhi prakritik "
                "ghatnayen")
    already = "\n".join(f"- {t}" for t in existing_titles[-60:])
    return f"""Tum Hindi channel "Rahasya Bharat" ke liye naye video vishay sujha rahe ho. Series: {kind}.

Neeche diye vishay PEHLE SE bank me hain — inhe, ya inke bahut kareebi vishay, BILKUL mat do:
{already}

SIRF ek JSON object do: {{"topics": [{{"id": "...", "title": "...", "desc_extra": "...", "image_query": "...", "stock_query": "..."}}]}}
Theek {n} naye vishay do. NIYAM:
- title: Devanagari Hindi me, hook wala, ant me " | Rahasya Bharat" lazmi. Vishay ASAL aur mashhoor ho — bana hua ya jhootha vishay bilkul nahi.
- desc_extra: ek line (Devanagari Hindi) me vishay ke pakke tathya — sthan, kaal, kyun mashhoor hai. Andaze wali baat nahi.
- id: chhota angrezi kebab-case (jaise "ramappa-temple").
- image_query: angrezi me asal jagah/vishay ka naam (tasveer khoj ke liye).
- stock_query: 2-4 angrezi shabdon me sirf mahaul (asli naam nahi)."""


def _refill_topics(topics, drafted_ids):
    """Har slot ka script-less stock REFILL_TARGET tak rakho. Kam ho to
    AI chain se naye vishay mangwa kar topics me jodo — factory kabhi
    topic ki kami se na ruke (Eric ka order, 2026-12-05: stock unlimited,
    roz 4 scripts banein, fail ho to agle run me fir ban jayein, ruke
    nahi). Naye vishay bhi usi review gate se guzrenge — draft kabhi
    seedha publish nahi hota."""
    existing_ids = {t["id"] for t in topics}
    existing_keys = {re.sub(r"\s+", " ",
                            t["title"].split("|")[0].strip().lower())
                     for t in topics}
    changed = False
    for slot in ("morning", "evening"):
        have = sum(1 for t in topics
                   if t["slot"] == slot and not t.get("script")
                   and t["id"] not in drafted_ids)
        want = min(REFILL_TARGET - have, REFILL_MAX)
        if want <= 0:
            continue
        try:
            raw = _draft_json(_topic_ideas_prompt(
                slot, [t["title"] for t in topics if t["slot"] == slot],
                want))
        except Exception as e:
            print(f"topic refill failed for {slot}: {e}")
            continue
        ideas = raw.get("topics") if isinstance(raw, dict) else None
        if not isinstance(ideas, list):
            print(f"topic refill: bad shape for {slot}")
            continue
        added = 0
        for idea in ideas:
            if added >= want:
                break
            if not isinstance(idea, dict):
                continue
            tid = str(idea.get("id") or "").strip().lower()
            title = str(idea.get("title") or "").strip()
            desc = str(idea.get("desc_extra") or "").strip()
            img = str(idea.get("image_query") or "").strip()
            stock = str(idea.get("stock_query") or "").strip()[:60]
            key = re.sub(r"\s+", " ", title.split("|")[0].strip().lower())
            if not re.fullmatch(r"[a-z0-9][a-z0-9\-]{2,60}", tid):
                continue
            if tid in existing_ids or key in existing_keys:
                continue
            if len(title) < 10 or len(desc) < 20 or len(img) < 3:
                continue
            title = title.split("|")[0].strip() + " | Rahasya Bharat"
            topics.append({"desc_extra": desc, "hook": None, "id": tid,
                           "image_query": img, "script": None, "slot": slot,
                           "stock_query": stock or "india heritage",
                           "title": title})
            existing_ids.add(tid)
            existing_keys.add(key)
            added += 1
            changed = True
        print(f"topic refill: {slot} +{added} new topic(s)")
    return changed


def main():
    if not any(p["key"] and p["base"] for p in _providers()):
        print("ERROR: no AI provider key is set (chain: openrouter, "
              "nvidia, cloudflare, groq)")
        return 1
    topics_path = os.path.join(ROOT, "topics.json")
    drafts_path = os.path.join(ROOT, "drafts.json")
    topics_doc = json.load(open(topics_path, encoding="utf-8"))
    topics = topics_doc["topics"]
    try:
        drafts = json.load(open(drafts_path, encoding="utf-8"))
    except Exception:
        drafts = {"drafts": []}
    drafted_ids = {d["id"] for d in drafts["drafts"]}

    # Stock kabhi khatam na ho: script-less topics kam hon to naye
    # vishay pehle jodo, fir unpar drafts banao.
    if _refill_topics(topics, drafted_ids):
        topics_doc["topics"] = topics
        with open(topics_path, "w", encoding="utf-8") as f:
            json.dump(topics_doc, f, ensure_ascii=False, indent=1,
                      sort_keys=True)
        print("topics.json updated with refilled topics")

    picks = []
    for slot in ("morning", "evening"):
        n = 0
        for t in topics:
            if n >= PER_SLOT:
                break
            if t["slot"] == slot and not t.get("script") and t["id"] not in drafted_ids:
                picks.append(t)
                n += 1
    if not picks:
        print("no script-less topics left to draft — bank is full")
        return 0

    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    made = 0
    for t in picks:
        try:
            raw = _draft_json(_prompt(t, _next_title(topics, t)))
            script = str(raw.get("script") or "").strip()
            hook = str(raw.get("hook") or "").strip()
            desc = str(raw.get("desc_extra") or "").strip()
            if not (600 <= len(script) <= 1250) or len(hook) < 10:
                print(f"draft rejected (bad shape): {t['id']} script={len(script)} chars")
                continue
            stock = str(raw.get("stock_query") or "").strip()[:60]
            entry = {
                "id": t["id"], "hook": hook, "desc_extra": desc,
                "script": script, "stock_query": stock,
                "drafted_at": dt.datetime.now(ist).isoformat(timespec="seconds"),
            }
            try:
                qc = _qc(script, hook)
                if qc:
                    entry["qc"] = qc
                    print(f"qc: {t['id']} score {qc['score']}/10, "
                          f"complete={qc['complete']}, issues={qc['issues']}")
            except Exception as e:
                print(f"qc skipped for {t['id']}: {e}")
            drafts["drafts"].append(entry)
            made += 1
            print(f"drafted: {t['id']} ({len(script)} chars)")
        except Exception as e:
            print(f"draft failed for {t['id']}: {e}")

    with open(drafts_path, "w", encoding="utf-8") as f:
        json.dump(drafts, f, ensure_ascii=False, indent=1)
    print(f"drafts.json now holds {len(drafts['drafts'])} draft(s)")
    if not made:
        # Topics needed drafts and EVERY provider failed: go red so the
        # failure is seen, instead of a green run that drafted nothing
        # (the StudyGyaan silent-failure disease — never again).
        print("ERROR: 0 drafts made although topics were waiting — "
              "all AI providers failed. See the lines above.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
