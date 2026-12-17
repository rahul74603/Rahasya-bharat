#!/usr/bin/env python3
"""Dynamic metadata — title, caption, description, tags, hashtags —
generated per video by Gemini, from the video's own script.

Why: fixed pools rotate blindly; metadata written FOR this story (its
places, names, questions) is what search and suggestions actually match.
A best-effort look at YouTube's most-popular Education titles in India
is passed as flavour — never copied, and ignored when unavailable.

Safety rails (channel rules): the prompt forbids claims that are not in
the script and forbids clickbait lies; the output is validated in code
(lengths, counts, shapes). ANY failure — no GEMINI_API_KEY, API error,
bad JSON, failed validation — returns None and the caller uses
fallback_meta() below: metadata extracted from the topic's OWN words.
Fixed hashtag pools / rotation are banned (2026-12-02, owner's
dynamic-SEO rule) — har video ka metadata usi ke content se banta
hai, chahe AI mile ya na mile. Metadata can never block a post.
"""
import json
import os
import re

API = "https://generativelanguage.googleapis.com/v1beta/models"
GROQ_API = "https://api.groq.com/openai/v1/chat/completions"

# Model names ROT: providers retire models without asking (2026-11-03:
# gemini-2.0-flash AND llama-3.3-70b-versatile both started returning
# 404 the same week, silently disabling every AI feature). Never depend
# on one name — env override first, then current models. Retired names
# were REMOVED 2026-11-04: keeping gemini-2.0-flash last in the chain
# made its 404 the only error the log showed, hiding why the live
# models had failed. Every model's failure is now printed by name.
# 2026-11-10 rot: Google retired the whole gemini-2.5 family for newer
# keys (404 "no longer available to new users" — Google's own error names
# gemini-3.8-flash, and gemini-3.6-flash is verified on this same
# generateContent call). Groq retired llama-3.1-8b-instant (404);
# openai/gpt-oss-20b is its named replacement. Groq calls no longer send
# response_format either: gpt-oss models reject it (400) — the prompts
# demand JSON and replies are fence-stripped before parsing.
GEMINI_MODELS = [m for m in dict.fromkeys([
    os.environ.get("GEMINI_MODEL"),
    "gemini-3.6-flash", "gemini-3.8-flash",
    "gemini-flash-latest", "gemini-3.5-flash-lite",
]) if m]
GROQ_MODELS = [m for m in dict.fromkeys([
    os.environ.get("GROQ_MODEL"),
    "openai/gpt-oss-120b", "openai/gpt-oss-20b",
]) if m]


def _groq_json(prompt):
    """Groq (free tier) — the backup brain when Gemini is unavailable."""
    import requests
    last = None
    for model in GROQ_MODELS:
        try:
            r = requests.post(GROQ_API,
                              headers={"Authorization":
                                       f"Bearer {os.environ['GROQ_API_KEY']}"},
                              json={"model": model,
                                    "messages": [{"role": "user",
                                                  "content": prompt}],
                                    "temperature": 0.7},
                              timeout=60)
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
            text = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                          flags=re.M).strip()
            return json.loads(text)
        except Exception as e:
            resp = getattr(e, "response", None)
            print(f"gen_meta: groq model {model} failed: {e}",
                  (resp.text[:200] if resp is not None else ""))
            last = e
    raise last


def _gemini_json(prompt):
    import requests
    key = os.environ["GEMINI_API_KEY"]
    last = None
    for model in GEMINI_MODELS:
        try:
            r = requests.post(f"{API}/{model}:generateContent",
                              params={"key": key},
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {
                                        "temperature": 0.7,
                                        "responseMimeType": "application/json"}},
                              timeout=60)
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            text = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                          flags=re.M).strip()
            return json.loads(text)
        except Exception as e:
            resp = getattr(e, "response", None)
            print(f"gen_meta: gemini model {model} failed: {e}",
                  (resp.text[:200] if resp is not None else ""))
            last = e
    raise last


def _trending_hint():
    """Best-effort: titles of today's most-popular IN Education videos.
    Returns '' on any problem — flavour only, never a dependency."""
    try:
        import requests
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["YT_CLIENT_ID"],
            "client_secret": os.environ["YT_CLIENT_SECRET"],
            "refresh_token": os.environ["YT_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        }, timeout=30)
        r.raise_for_status()
        access = r.json()["access_token"]
        r = requests.get("https://www.googleapis.com/youtube/v3/videos",
                         params={"part": "snippet", "chart": "mostPopular",
                                 "regionCode": "IN", "videoCategoryId": "27",
                                 "maxResults": "10"},
                         headers={"Authorization": f"Bearer {access}"},
                         timeout=30)
        r.raise_for_status()
        titles = [it["snippet"]["title"] for it in r.json().get("items", [])]
        return " / ".join(titles)
    except Exception:
        return ""


def _prompt(topics, topic, trending, keywords=None):
    slot_hi = "इतिहास की कहानी" if topic["slot"] == "morning" else "रहस्य/अनोखी जगह"
    trend_line = (f"\nAaj India me Education category ke popular titles (sirf andaz ke liye, copy bilkul mat karna): {trending}"
                  if trending else "")
    kw_line = (f"\nLog YouTube/Google/Bing par asal me ye khojte hain (asal search data, keyword_research se): {' | '.join(keywords)} — inme se jo is kahani par sach me fit baithe unhe tags/hashtags me swabhavik roop se istemal karo; jo fit na baithe use zabardasti mat ghusedo, aur in shabdon se script se bahar ka koi dawa mat banao."
               if keywords else "")
    return f"""Tum ek Hindi YouTube channel "Rahasya Bharat" ke SEO expert ho. Neeche ek Shorts video ki script di hai ({slot_hi} series). Isi video ke liye metadata banao.

Hook: {topic['hook']}
Draft title: {topic['title']}
Description extra: {topic['desc_extra']}
Script: {topic['script']}{trend_line}{kw_line}

SIRF ek JSON object do (koi extra text nahi):
{{"main_keyword": "...", "keywords": ["...", ...], "yt_title": "...", "caption": "...", "fb_caption": "...", "description": "...", "tags": ["...", ...], "hashtags": ["#...", ...], "question": "..."}}

NIYAM (lazmi):
- main_keyword: is video ka mukhya keyword — woh sthan/vishay (Devanagari me) jisse log is kahani ko khojenge. yt_title, caption, fb_caption aur description — chaaron ki SHURUAAT isi main_keyword se honi chahiye.
- keywords: 6-10 — main keyword + usse jude related keywords + audience ke asal search terms. Sirf is kahani se jude hon; akele generic shabd (jaise sirf "history" ya "facts") mat do.
- yt_title: main_keyword se shuru karo, phir kahani ki sabse dilchasp baat. Devanagari Hindi me, 90 characters se kam, script ke sach par based — jo baat script me nahi hai woh title me daalna MANA hai, jhootha clickbait MANA hai. Ant me "| Rahasya Bharat" jodo.
- tags: 15-20 search phrases — is kahani ke sthan, naam, prashn par. Upar diye asal search shabdon ko pehle prathmikta do. Devanagari Hindi + Hinglish + English ka mix.
- hashtags: 5-8, pehla #RahasyaBharat ho, baaki sab is kahani ke sthan/vishay ke English-Hinglish naam se bane hon (jaise #RamappaTemple #Telangana) — akele Hindi shabd wale hashtags (#पानी #ईंटें type) bilkul mat do, generic ya doosri videos wale hashtags bhi mat do.
- caption: Instagram ke liye. Pehli line main_keyword, dusri line hook wali, phir 2-3 chhoti lines, ant me ye line bilkul aisi: "{_follow_line(topics.get('outro_line'))}" aur phir hashtags. Instagram par "subscribe" shabd bilkul mat likho, "follow" hi chalega.
- fb_caption: Facebook ke liye ALAG se likho — caption ki copy bilkul nahi. main_keyword se shuru, kahani ka saar 2-3 lines me, phir ek sawal jo comment ke liye uksaye, phir ye line: "{_follow_line(topics.get('outro_line'))}", ant me 4-5 hashtags. Facebook par bhi "subscribe" mat likho.
- description: YouTube ke liye. Pehli line main_keyword se shuru ho — 3-5 lines, kahani ka saar aur ek sawal jo comment ke liye uksaye, ant me ye line: "{topics['outro_line']}" aur phir hashtags.
- question: ek chhota sawal (1 line) jo is video par pehle comment ke roop me lagega aur logon ko jawab dene par uksayega — is kahani se juda ho, "?" par khatm ho."""


def _clean_tags(raw):
    tags, seen = [], set()
    for t in raw or []:
        t = str(t).strip().lstrip("#")
        if t and t.lower() not in seen:
            seen.add(t.lower())
            tags.append(t)
    while tags and len(", ".join(tags)) > 480:
        tags.pop()
    return tags


def _follow_line(outro):
    """Instagram/Facebook/Threads ke liye outro — wahan 'subscribe'
    nahi, 'follow' chalta hai (2026-12-17 fix). YouTube description
    me asal outro_line (subscribe wali) hi rehti hai."""
    line = str(outro or "").strip()
    line = line.replace("सब्सक्राइब कीजिए", "फॉलो कीजिए")
    line = line.replace("सब्सक्राइब करें", "फॉलो करें")
    line = line.replace("सब्सक्राइब", "फॉलो")
    line = re.sub(r"(?i)\bsubscribe\b", "follow", line)
    return line


def _is_broken_hashtag(tag):
    """Toota hashtag: akele Hindi shabd wala (#पानी #ईंटें #डूबती).
    Jude hue lambe sthan-naam (#रामप्पामंदिर) aur English-Hinglish
    naam theek hain. Kasauti: shudh Devanagari aur chhota (< 9
    akshar) = akela shabd, hatao."""
    body = str(tag or "").lstrip("#")
    return bool(re.fullmatch(r"[\u0900-\u097F]+", body)) and len(body) < 9


def _clean_hashtags(raw):
    tags, seen = [], set()
    for t in raw or []:
        t = "#" + str(t).strip().lstrip("#").replace(" ", "")
        if _is_broken_hashtag(t):
            continue
        if re.fullmatch(r"#[\w\u0900-\u097F]+", t, flags=re.UNICODE) and t.lower() not in seen:
            seen.add(t.lower())
            tags.append(t)
    if "#RahasyaBharat" not in tags:
        tags.insert(0, "#RahasyaBharat")
    return tags[:8]


def _strip_hashtags(text):
    """Caption/description ke andar ghuse hashtags hatao — ant me
    sirf _clean_hashtags wali saaf list lagegi, taaki AI ke toote
    hashtags text ke beech me chhup kar na reh jayein."""
    text = re.sub(r"#[\w\u0900-\u097F]+", "", str(text or ""))
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _supplement_hashtags(hashtags, topic, mk):
    """Saaf list 5 se kam reh jaye to topic ke apne English naam
    (image_query) se jagah/vishay wale hashtags jodo — koi bahari
    ya generic shabd nahi, isliye SEO check bhi pass rahega."""
    tags = list(hashtags or [])
    have = {t.lower() for t in tags}
    candidates = []
    mk_en = derive_main_keyword_en(topic)
    if mk_en:
        candidates.append("#" + mk_en.replace(" ", ""))
    iq = [w for w in str(topic.get("image_query") or "").split()
          if len(w) >= 4]
    if len(iq) >= 2:
        candidates.append("#" + "".join(w.capitalize() for w in iq[:2]))
    for w in iq:
        candidates.append("#" + w.capitalize())
    sq = [w for w in str(topic.get("stock_query") or "").split()
          if len(w) >= 4]
    for w in sq[:2]:
        candidates.append("#" + w.capitalize())
    if mk and not _is_broken_hashtag("#" + mk.replace(" ", "")):
        candidates.append("#" + mk.replace(" ", ""))
    for c in candidates:
        if len(tags) >= 6:
            break
        if c.lower() not in have and not _is_broken_hashtag(c):
            have.add(c.lower())
            tags.append(c)
    return tags[:8]


# ------------------------------------------------------------------
# Content-extractive SEO helpers (2026-12-02, dynamic-SEO niyam).
# Kaam: main keyword topic ke apne shabdon se nikaalna, AI output ko
# usi kasauti par parkhna, aur AI na mile to poora metadata khud
# banana — bina kisi fixed pool ke.
# ------------------------------------------------------------------

# Hindi ke woh shabd jo akele koi vishay nahi batate (function words).
_STOP_DEV = {"का", "की", "के", "में", "है", "हैं", "था", "थी", "एक",
             "यह", "वह", "और", "को", "से", "पर", "ने", "भी", "ही",
             "तो", "क्या", "नहीं", "हुए", "हुई", "गया", "गई", "बाद",
             "लिए", "साथ", "जब", "तब", "अब", "कर", "हो", "जो", "कि",
             "इस", "उस", "इन", "उन", "अपने", "अपनी", "जैसे", "लेकिन",
             "फिर", "बहुत", "आज", "कल", "यहाँ", "वहाँ", "कहाँ", "कैसे",
             "क्यों", "रहा", "रही", "रहे", "गए", "हुआ", "होता",
             "उसके", "उसकी", "उसका", "इसके", "इसकी", "इसका", "वाले",
             "वाला", "वाली", "द्वारा", "बारे", "प्रति", "बिना",
             "जिसकी", "जिसके", "जिसका", "जिनकी", "तली", "कुछ", "लोग",
             "बार", "तरह", "पहले", "बीच", "ऊपर", "नीचे", "अंदर", "बाहर",
             "सिर्फ़", "सिर्फ", "शायद", "ऐसे", "वैसे", "इतने", "उतने",
             "लोगों", "सैकड़ों", "करीब", "पड़े", "पड़ा", "पड़ी",
             "सिर्फ़", "दौरान", "अंदर", "बाहर"}
# Naam ki kataar yahin rukti hai (desc_extra ke lead ke liye).
_BOUNDARY_DEV = {"के", "की", "का", "में", "और", "पर", "से", "को",
                 "ने", "है", "हैं", "जो", "बिना"}
# Generic shabd — in akele shabdon se hashtag nahi bante (ye har
# video me ek jaise honge, jo spec ko manzoor nahi).
_GENERIC_DEV = {"रहस्य", "इतिहास", "कहानी", "वीडियो", "भारत",
                "रहस्यमयी", "अनोखी", "जगह", "सच", "तथ्य"}


def _dev_words(text):
    # Danda (।) Devanagari range ke andar aata hai — token ke
    # kinaron se hatao, warna "हैं।" stop-list se bach jata hai.
    out = []
    for w in re.findall(r"[\u0900-\u097F]+", str(text or "")):
        w = w.strip("।॥")
        if w:
            out.append(w)
    return out


def _lat_words(text):
    return re.findall(r"[A-Za-z]+", str(text or "").lower())


def _corpus(topic):
    return " ".join(str(topic.get(k) or "") for k in
                    ("title", "hook", "desc_extra", "script",
                     "image_query", "stock_query"))


def _corpus_tokens(topic, extra=()):
    toks = {w.lower() for w in _dev_words(_corpus(topic)) if len(w) >= 3}
    toks |= {w for w in _lat_words(_corpus(topic)) if len(w) >= 3}
    for e in extra or ():
        toks |= {w.lower() for w in _dev_words(e) if len(w) >= 3}
        toks |= {w for w in _lat_words(e) if len(w) >= 3}
    return toks


def _mk_traceable(mk, topic):
    """Kya ye keyword/phrase topic ke content se sach me juda hai?
    Ya to poora phrase corpus me mile, ya uske saare bade shabd."""
    m = " ".join(str(mk or "").lower().split())
    if not m:
        return False
    if m in " ".join(_corpus(topic).lower().split()):
        return True
    toks = [t for t in re.split(r"\s+", m) if len(t) >= 3]
    known = _corpus_tokens(topic)
    return bool(toks) and all(t in known for t in toks)


def _lead_name(text, max_words=3):
    """Text ke shuru ke naam-wale shabd: boundary shabd (के/की/का...)
    aate hi ruk jao. 'रूपकुंड झील (उत्तराखंड) के...' -> 'रूपकुंड झील'.
    Koshthak wale hisse pehle hata diye jate hain."""
    text = re.sub(r"\([^)]*\)", " ", str(text or ""))
    out = []
    for w in _dev_words(text):
        if w in _BOUNDARY_DEV and out:
            break
        if len(w) < 2:
            continue
        out.append(w)
        if len(out) >= max_words:
            break
    return " ".join(out)


def derive_main_keyword(topic):
    """Topic ka main keyword (sthan/vishay ka naam) — usi ke data se:
    1) title ka '—' se pehle wala hissa, agar woh naam jaisa chhota
       hai (zyadaatar titles 'Naam — hook' wale hain);
    2) desc_extra ki shuruaat (wahaan naam hamesha pehle aata hai);
    3) title ka '—' ke baad wala hissa; 4) hook ki shuruaat;
    5) Latin: image_query/title ke pehle do shabd.
    Kuch na mile to '' (caller bina keyword ke aage badhta hai)."""
    title = re.sub(r"\|\s*Rahasya Bharat\s*$", "",
                   str(topic.get("title") or "")).strip()
    if "—" in title:
        bw = [w for w in _dev_words(title.split("—", 1)[0]) if len(w) >= 2]
        if 1 <= len(bw) <= 4:
            return " ".join(bw)
    name = _lead_name(topic.get("desc_extra"))
    if name:
        return name
    if "—" in title:
        name = _lead_name(title.split("—", 1)[1])
        if name:
            return name
    name = _lead_name(topic.get("hook"))
    if name:
        return name
    iq = [w for w in _lat_words(topic.get("image_query") or "")
          if len(w) >= 3]
    if iq:
        return " ".join(w.capitalize() for w in iq[:2])
    lat = [w for w in _lat_words(title) if len(w) >= 3]
    if lat:
        return " ".join(w.capitalize() for w in lat[:2])
    return ""


def derive_main_keyword_en(topic):
    """English roop — image_query se (woh pehle se Latin me hai:
    'Roopkund lake Uttarakhand' -> 'Roopkund Lake'). Transliteration
    ke liye koi library nahi li gayi — topics ka apna data kaafi hai."""
    iq = str(topic.get("image_query") or "").split()
    if iq:
        return " ".join(w.capitalize() for w in iq[:2])
    return ""


def _script_terms(topic, limit=8):
    """Script/desc/hook me sabse zyada aane wale arthpoorn
    Devanagari shabd (frequency ke kram me, barabari par pehle
    aane wala pehle)."""
    text = " ".join(str(topic.get(k) or "")
                    for k in ("script", "desc_extra", "hook"))
    counts, first = {}, {}
    for i, w in enumerate(_dev_words(text)):
        if len(w) < 3 or w in _STOP_DEV:
            continue
        counts[w] = counts.get(w, 0) + 1
        first.setdefault(w, i)
    ranked = sorted(counts, key=lambda w: (-counts[w], first[w]))
    return ranked[:limit]


def _starts_with_mk(text, mk):
    t = str(text or "").lstrip(" \t\"'“”‘’").lower()
    return bool(mk) and t.startswith(str(mk).lower())


def _force_title_start(title, mk):
    """Title main keyword se shuru ho — spec ki pehli shart.
    Shuru me hai to theek; beech me hai to reject (naam dohrana
    kharab lagega — dusra provider/fallback sambhalega); hai hi
    nahi to aage jod do, 100-char budget ke andar. (title, ok)."""
    t = str(title or "").lstrip(" \t\"'“”‘’")
    if t.lower().startswith(mk.lower()):
        return title, True
    if mk.lower() in t.lower():
        return title, False
    new = f"{mk} — {t}"
    if len(new) > 100:
        return title, False
    return new, True


def _fb_text(topics, topic, mk, hashtags, question=None):
    """Facebook variant — caption ki copy NAHI: desc_extra aage,
    phir hook, phir comment-sawal, ant me kam hashtags. Threads aur
    Telegram bhi yahi variant istemal karte hain (run.py dekho)."""
    lead = mk or re.sub(r"\|\s*Rahasya Bharat\s*$", "",
                        str(topic.get("title") or "")).strip()
    desc_extra = str(topic.get("desc_extra") or "").strip()
    hook = str(topic.get("hook") or "").strip()
    q = question or (f"आपको {lead} की ये कहानी कैसी लगी? "
                     "Comment में अपनी राय बताइए 👇")
    parts = [f"{lead} — {desc_extra}" if desc_extra else lead,
             hook, q, _follow_line(topics.get("outro_line")),
             " ".join(hashtags[:5])]
    return "\n\n".join(p for p in parts if p)


def _term_traceable(term, known):
    """Ek hashtag/tag is video se juda hai ya nahi: uske arthpoorn
    tukde (CamelCase/spaces todkar) topic ke shabdon me milne
    chahiye. Channel ka brand hashtag hamesha chalega — woh har
    title me maujood pehchan hai, kisi pool ka hissa nahi."""
    t = str(term or "").strip().lstrip("#")
    if not t:
        return False
    if t.replace(" ", "").lower() == "rahasyabharat":
        return True
    camel = re.sub(r"([a-z])([A-Z])", r"\1 \2", t)
    toks = {w for w in _lat_words(camel) if len(w) >= 3}
    if toks & known:
        return True
    dev = "".join(_dev_words(t))
    if dev:
        if dev in known:
            return True
        # '#रूपकुंडझील' jaise jude hue Devanagari hashtag: andar
        # koi jaana-mana shabd chhupa ho to juda mana jayega.
        if any(k in dev for k in known
               if len(k) >= 3 and not re.search(r"[A-Za-z]", k)):
            return True
    return False


def _validate(raw, topics, topic, keywords=None):
    if not isinstance(raw, dict):
        return None
    # Main keyword (spec point 1/2): AI wala tabhi maano jab woh
    # topic ke content se sach me juda ho; warna extractor se nikalo.
    # Title isi keyword se SHURU hoga — ye sifarish nahi, shart hai.
    mk = str(raw.get("main_keyword") or "").strip()
    if mk and not _mk_traceable(mk, topic):
        print(f"gen_meta: AI main_keyword '{mk}' is topic se nahi "
              "judta — extractive keyword lagega")
        mk = ""
    if not mk:
        mk = derive_main_keyword(topic)
    title = str(raw.get("yt_title") or "").strip()
    if not (10 <= len(title) <= 100):
        return None
    if "Rahasya Bharat" not in title and len(title) <= 84:
        title += " | Rahasya Bharat"
    if mk:
        title, ok = _force_title_start(title, mk)
        if not ok:
            return None
    tags = _clean_tags(raw.get("tags"))
    if len(tags) < 5:
        return None
    hashtags = _supplement_hashtags(
        _clean_hashtags(raw.get("hashtags")), topic, mk)
    if len(hashtags) < 3:
        return None
    caption = str(raw.get("caption") or "").strip()
    description = str(raw.get("description") or "").strip()
    if len(caption) < 40 or len(description) < 40:
        return None
    # Platform line pakki karo (2026-12-17): Instagram caption me
    # subscribe ki jagah follow; YouTube description jaisi hai waisi.
    # Caption/description ke andar ke hashtags hata kar ant me sirf
    # saaf list lagao — toote Hindi hashtags kahin na bachein.
    caption = _follow_line(_strip_hashtags(caption))
    description = _strip_hashtags(description)
    # Description/caption bhi main keyword se shuru (spec point 5) —
    # na ho to aage jodkar repair; shabdon ka content AI ka hi hai.
    if mk and not _starts_with_mk(description, mk):
        description = f"{mk} — {description}"
    if mk and not _starts_with_mk(caption, mk):
        caption = f"{mk}\n{caption}"
    caption += "\n" + " ".join(hashtags)
    description += "\n" + " ".join(hashtags)
    q = str(raw.get("question") or "").strip()
    question = q if 10 <= len(q) <= 160 else None
    # Facebook variant (spec point 6): AI de to wohi (keyword-start
    # repair ke saath), na de to topic ke shabdon se derived.
    fb_caption = _follow_line(
        _strip_hashtags(str(raw.get("fb_caption") or "").strip()))
    if len(fb_caption) < 40:
        fb_caption = _fb_text(topics, topic, mk, hashtags, question)
    else:
        if mk and not _starts_with_mk(fb_caption, mk):
            fb_caption = f"{mk} — {fb_caption}"
        fb_caption += "\n" + " ".join(hashtags[:5])
    # Keywords (spec point 2): AI ke + asal search phrases — sirf
    # wahi jo topic se jude hon; main keyword sabse pehle.
    kw = []
    for k in list(raw.get("keywords") or []) + list(keywords or []):
        k = " ".join(str(k).split()).strip()
        if k and k.lower() not in {x.lower() for x in kw} \
                and _mk_traceable(k, topic):
            kw.append(k)
    if mk and mk.lower() not in {x.lower() for x in kw}:
        kw.insert(0, mk)
    meta = {"yt_title": title, "caption": caption,
            "fb_caption": fb_caption,
            "description": description, "yt_tags": tags,
            "hashtags": hashtags, "main_keyword": mk,
            "keywords": kw[:12]}
    if question:
        meta["question"] = question
    return meta


def _keyword_hint(topic):
    """Real searched phrases for this topic (keyword_research) —
    data for the prompt, [] on any problem. Never raises."""
    try:
        import keyword_research
        found = keyword_research.research(topic)
        if found:
            print(f"gen_meta: keyword hints {len(found)} mile")
        return found
    except Exception:
        return []


def _ensure_keywords(meta, keywords):
    """Safety net: agar AI ne asal search phrases me se koi istemal hi
    nahi kiya, to video ke title/description se milte-julte 1-2 phrase
    tags me jod do (480-char budget ke andar, _clean_tags se). Tags
    search phrases hote hain — ye koi naya dawa nahi banata. Kuch fit
    na ho to meta jaisa hai waisa rehta hai."""
    if not keywords:
        return meta
    text = (meta.get("yt_title", "") + " "
            + meta.get("description", "")).lower()
    tags = list(meta.get("yt_tags") or [])
    have = " | ".join(tags).lower()
    # Galat-iraade wale shabd: log in shabdon se film/gaana dhundte
    # hain — itihaas ki kahani ke tags me inka kaam nahi (AI khud
    # chaahe to prompt me manaahi pehle se hai; ye sirf safety-net ki
    # kasauti hai).
    wrong_intent = {"मूवी", "फिल्म", "एपिसोड", "गाना", "movie", "film",
                    "episode", "song", "download", "डाउनलोड"}
    added = 0
    for kw in keywords:
        if added >= 2:
            break
        k = str(kw).strip()
        if not k or k.lower() in have:
            continue
        if wrong_intent & set(k.lower().split()):
            continue
        toks = [t for t in re.split(r"\s+", k.lower()) if len(t) >= 3]
        if toks and sum(1 for t in toks if t in text) \
                >= max(1, len(toks) // 2):
            tags.append(k)
            have += " | " + k.lower()
            added += 1
    if added:
        meta["yt_tags"] = _clean_tags(tags)
        print(f"gen_meta: {added} asal search phrase tags me jude")
    return meta


def fallback_meta(topics, topic):
    """AI-free dynamic metadata — SIRF topic ke apne content se.

    Fixed hashtag pools, common_hashtags aur din ke hisaab wali
    rotation — teeno banned hain (2026-12-02, spec point 7/8). Yahan
    har cheez — main keyword, title, description, tags, hashtags —
    topic ke title/hook/desc_extra/script/image_query/stock_query
    aur asal search phrases (keyword_research, best-effort) se banti
    hai. Isiliye do alag topics ka metadata hamesha alag hoga.
    Shape generate() jaisa hi."""
    research = _keyword_hint(topic)
    mk = derive_main_keyword(topic)
    mk_en = derive_main_keyword_en(topic)
    terms = _script_terms(topic)
    morning = topic.get("slot") == "morning"
    slot_word = "इतिहास" if morning else "रहस्य"
    slot_word_en = "history" if morning else "mystery"
    title_clean = re.sub(r"\|\s*Rahasya Bharat\s*$", "",
                         str(topic.get("title") or "")).strip()
    hook = str(topic.get("hook") or "").strip()
    desc_extra = str(topic.get("desc_extra") or "").strip()
    script = str(topic.get("script") or "").strip()
    outro = str(topics.get("outro_line") or "").strip()
    handle = str(topics.get("handle") or "").strip()
    lead = mk or title_clean or hook

    # Keywords (spec point 2): main + related + search terms.
    keywords = []

    def _add_kw(k):
        k = " ".join(str(k or "").split()).strip()
        if k and k.lower() not in {x.lower() for x in keywords}:
            keywords.append(k)

    _add_kw(mk)
    _add_kw(mk_en)
    for k in research:
        _add_kw(k)
    _add_kw(topic.get("image_query"))
    for t in terms[:4]:
        _add_kw(t)
    _add_kw(topic.get("stock_query"))

    # Hashtags — topic ke shabdon se; sirf channel ka brand hashtag
    # sthir hai (woh pehchan hai, pool nahi).
    raw_tags = []
    if mk_en:
        raw_tags.append("#" + mk_en.replace(" ", ""))
    if mk:
        raw_tags.append("#" + mk.replace(" ", ""))
    iq_words = str(topic.get("image_query") or "").split()
    if len(iq_words) >= 3 and len(iq_words[-1]) >= 4:
        raw_tags.append("#" + iq_words[-1])  # kshetra/rajya
    mk_words = set(mk.split())
    for t in terms:
        if len(raw_tags) >= 7:
            break
        if t in _GENERIC_DEV or t in mk_words:
            continue
        raw_tags.append("#" + t)
    hashtags = _supplement_hashtags(_clean_hashtags(raw_tags),
                                    topic, mk)

    # YouTube tags — keyword phrases, _clean_tags ke 480 budget me.
    tags = []

    def _add_tag(t):
        t = " ".join(str(t or "").split()).strip()
        if t and t.lower() not in {x.lower() for x in tags}:
            tags.append(t)

    _add_tag(mk)
    _add_tag(mk_en)
    if mk:
        _add_tag(f"{mk} {slot_word}")
    if mk_en:
        _add_tag(f"{mk_en} {slot_word_en}")
    for k in research:
        _add_tag(k)
    _add_tag(topic.get("image_query"))
    for t in terms:
        _add_tag(t)
    _add_tag(topic.get("stock_query"))
    tags = _clean_tags(tags)

    # Title — main keyword se shuru (spec point 1). Stored title
    # pehle se keyword se shuru ho to wohi; warna hook se banaya.
    if mk and _starts_with_mk(title_clean, mk):
        yt_title = title_clean
    elif mk and hook:
        hook_part = hook.rstrip("।.!? ")
        if len(hook_part) > 72:
            hook_part = hook_part[:72].rsplit(" ", 1)[0]
        yt_title = f"{mk} — {hook_part}"
    else:
        yt_title = title_clean or lead
    if "Rahasya Bharat" not in yt_title and len(yt_title) <= 84:
        yt_title += " | Rahasya Bharat"
    yt_title = yt_title[:100].rstrip()

    question = (f"आपको {lead} की ये कहानी कैसी लगी? "
                "Comment में अपनी राय बताइए 👇")
    # YouTube description — main keyword se shuru (spec point 5).
    description = (f"{lead} — {desc_extra}\n\n{script[:240]}...\n\n"
                   f"{outro}\nचैनल: {handle} (YouTube / Instagram / Facebook)\n"
                   f"{' '.join(hashtags)}")
    # Instagram caption — pehli line main keyword, phir hook.
    # Yahan subscribe nahi, follow wali line (YouTube description
    # me upar subscribe wali outro hi gayi hai).
    caption = (f"{lead}\n{hook}\n\n{desc_extra}\n\n"
               f"{_follow_line(outro)}\n{' '.join(hashtags)}")
    # Facebook variant — alag banawat (spec point 6).
    fb_caption = _fb_text(topics, topic, mk, hashtags, question)
    return {"main_keyword": mk, "keywords": keywords[:12],
            "yt_title": yt_title, "caption": caption,
            "fb_caption": fb_caption, "description": description,
            "yt_tags": tags, "hashtags": hashtags,
            "question": question}


def check_meta(meta, topics, topic, prev_hashtags=None):
    """FINAL SEO CHECK (spec point 10) — publish se pehle run.py
    chalata hai, chahe metadata AI se aaya ho ya fallback se.
    Problems ki list lautata hai; khaali list = pass. Kabhi raise
    nahi karta (koi bhi gadbad ek problem bankar laut-ti hai).

    Kasautiyan:
      * title main keyword se shuru hota hai
      * description main keyword se shuru hoti hai
      * har hashtag/tag is video ke apne shabdon (topic content +
        iske keywords) se juda hai — bahari shabd = problem
      * hashtag set pichhli video ke set se alag hai
    """
    problems = []
    try:
        mk = str((meta or {}).get("main_keyword") or "").strip()
        title = str((meta or {}).get("yt_title") or "").strip()
        if mk and not _starts_with_mk(title, mk):
            problems.append(
                f"title main keyword '{mk}' se shuru nahi hota")
        desc = str((meta or {}).get("description") or "").strip()
        if mk and not _starts_with_mk(desc, mk):
            problems.append("description main keyword se shuru nahi hoti")
        known = _corpus_tokens(topic, (meta or {}).get("keywords") or [])
        for h in (meta or {}).get("hashtags") or []:
            if _is_broken_hashtag(h):
                problems.append(f"toota akela-Hindi hashtag: {h}")
            elif not _term_traceable(h, known):
                problems.append(f"unrelated hashtag: {h}")
        for field in ("caption", "fb_caption"):
            text = str((meta or {}).get(field) or "")
            if "सब्सक्राइब" in text or re.search(
                    r"(?i)\bsubscribe\b", text):
                problems.append(
                    f"{field} me subscribe hai — follow hona chahiye")
        for t in (meta or {}).get("yt_tags") or []:
            if not _term_traceable(t, known):
                problems.append(f"unrelated tag: {t}")
        if prev_hashtags:
            cur = {str(h).lower()
                   for h in (meta or {}).get("hashtags") or []}
            prev = {str(h).lower() for h in prev_hashtags}
            if cur and cur == prev:
                problems.append("hashtag set pichhli video jaisa hi hai")
    except Exception as e:  # validator khud kabhi rukawat nahi
        problems.append(f"seo check error: {e}")
    return problems


def generate(topics, topic):
    """Returns {main_keyword, keywords, yt_title, caption, fb_caption,
    description, yt_tags, hashtags, question?} or None.
    Provider chain: Gemini, then Groq (both free), then None —
    the caller uses fallback_meta (content-extractive). Never raises."""
    keywords = _keyword_hint(topic)
    prompt = _prompt(topics, topic, _trending_hint(), keywords)
    providers = []
    if os.environ.get("GEMINI_API_KEY"):
        providers.append(("Gemini", _gemini_json))
    if os.environ.get("GROQ_API_KEY"):
        providers.append(("Groq", _groq_json))
    if not providers:
        print("gen_meta: no AI key set — fallback metadata")
        return None
    for name, fn in providers:
        try:
            meta = _validate(fn(prompt), topics, topic, keywords)
            if meta is not None:
                print(f"gen_meta: {name} metadata ready")
                return _ensure_keywords(meta, keywords)
            print(f"gen_meta: {name} output failed validation")
        except Exception as e:
            print(f"gen_meta: {name} failed ({e})")
    print("gen_meta: all providers failed — fallback metadata")
    return None
