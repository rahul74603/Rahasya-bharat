#!/usr/bin/env python3
"""Dynamic-SEO spec tests (2026-12-02) — gen_meta ka naya niyam:
title main keyword se shuru, metadata har video ke apne content se,
fixed pools/rotation banned, publish se pehle final check.

Offline: AI providers stubbed, keyword_research band (koi network
nahi). (a) AI title keyword se shuru na ho to reject/repair;
(b) AI na mile to extractive fallback — topic-specific, pool-free;
(c) final check (check_meta) bahari hashtag/tag pakadta hai.
"""
import importlib.util
import os
import sys
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

# test_pipeline.py sys.modules["gen_meta"] ko apne stub se badal
# deta hai (discovery order me pehle aata hai) — isliye asal
# gen_meta yahan file-path se seedha load hota hai.
_spec = importlib.util.spec_from_file_location(
    "gen_meta_seo", os.path.join(SCRIPTS, "gen_meta.py"))
gen_meta = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen_meta)

TOPICS = {
    "outro_line": "रोज़ सुबह 8 बजे इतिहास की कहानी, शाम 7 बजे एक रहस्य — सब्सक्राइब कीजिए।",
    "handle": "@rahasyabharatt",
    "channel": "Rahasya Bharat",
    "common_hashtags": ["#RahasyaBharat", "#HindiFacts", "#Shorts"],
    "hashtag_pools": {
        "itihaas": ["#IndianHistory", "#AncientIndia", "#BharatKaItihaas"],
        "rahasya": ["#Mystery", "#UnsolvedMystery", "#Rahasya"]},
}

ROOPKUND = {
    "id": "roopkund", "slot": "morning",
    "title": "रूपकुंड झील का रहस्य | Rahasya Bharat",
    "hook": "एक झील... जिसकी तली में सैकड़ों इंसानी कंकाल पड़े हैं।",
    "desc_extra": "रूपकुंड झील (उत्तराखंड) के कंकालों का रहस्य — 1942 की खोज और 2019 की DNA जाँच ने क्या बताया।",
    "image_query": "Roopkund lake Uttarakhand",
    "stock_query": "mountain lake fog",
    "script": ("एक झील... जिसकी तली में सैकड़ों इंसानी कंकाल पड़े हैं। "
               "उत्तराखंड में, समुद्र से करीब पाँच हज़ार मीटर ऊपर है रूपकुंड झील। "
               "सन् 1942 में एक वन-रक्षक को यहाँ सैकड़ों कंकाल मिले। "
               "2019 में हुई DNA जाँच ने कहानी पलट दी। "
               "कंकाल अलग-अलग समय के निकले — कुछ करीब 800 ईस्वी के, कुछ 1800 के आसपास। "
               "झील का यह रहस्य आज भी अनसुलझा है।"),
}

NALANDA = {
    "id": "nalanda", "slot": "morning",
    "title": "वह लाइब्रेरी जो महीनों जलती रही — नालंदा का सच | Rahasya Bharat",
    "hook": "एक लाइब्रेरी... जो तीन महीने तक जलती रही।",
    "desc_extra": "नालंदा विश्वविद्यालय और उसकी प्रसिद्ध लाइब्रेरी धर्मगंज की कहानी — तथ्य बनाम किंवदंती।",
    "image_query": "Nalanda ruins Bihar",
    "stock_query": "ancient ruins mist",
    "script": ("नालंदा विश्वविद्यालय दुनिया के सबसे पुराने विश्वविद्यालयों में से एक था। "
               "यहाँ दस हज़ार विद्यार्थी और दो हज़ार शिक्षक रहते थे। "
               "इसकी लाइब्रेरी धर्मगंज नौ मंज़िला थी, जिसमें लाखों पांडुलिपियाँ थीं। "
               "कहा जाता है कि हमले के बाद लाइब्रेरी महीनों तक जलती रही। "
               "नालंदा के खंडहर आज भी बिहार में देखे जा सकते हैं।"),
}

AI_GOOD = {
    "main_keyword": "रूपकुंड झील",
    "keywords": ["रूपकुंड झील", "कंकाल झील"],
    "yt_title": "कंकालों वाली झील का अनसुलझा रहस्य | Rahasya Bharat",
    "caption": "कंकालों वाली झील की कहानी जो आपको हैरान कर देगी, पूरी कहानी वीडियो में है।",
    "description": "इस झील की तली में सैकड़ों कंकाल मिले थे, और DNA जाँच ने सबको चौंका दिया था।",
    "tags": ["रूपकुंड झील", "roopkund lake", "कंकाल झील",
             "उत्तराखंड रहस्य", "skeleton lake india", "रूपकुंड का रहस्य"],
    "hashtags": ["#RoopkundLake", "#SkeletonLake"],
    "question": "आपको क्या लगता है — ये कंकाल किसके होंगे?",
}

# Brand hashtag (#RahasyaBharat) channel ki pehchan hai — banned
# sirf pool/generic set hai.
BANNED = {"#IndianHistory", "#AncientIndia", "#BharatKaItihaas",
          "#Mystery", "#UnsolvedMystery", "#Rahasya",
          "#HindiFacts", "#Shorts", "#ItihaasKiKahani"}


class Base(unittest.TestCase):
    def setUp(self):
        self._saved = (gen_meta._gemini_json, gen_meta._groq_json,
                       gen_meta._trending_hint, gen_meta._keyword_hint)
        gen_meta._trending_hint = lambda: ""
        gen_meta._keyword_hint = lambda topic: []

    def tearDown(self):
        (gen_meta._gemini_json, gen_meta._groq_json,
         gen_meta._trending_hint, gen_meta._keyword_hint) = self._saved

    def _ai(self, payload):
        gen_meta._gemini_json = lambda prompt: dict(payload)
        gen_meta._groq_json = lambda prompt: dict(payload)
        return mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k",
                                            "GROQ_API_KEY": "g"})


class TestTitleStartsWithKeyword(Base):
    """(a) AI output: title main keyword se shuru na ho to
    repair (keyword aage) ya reject (keyword beech me ghusa ho)."""

    def test_repaired_when_keyword_absent_from_title(self):
        with self._ai(AI_GOOD):
            meta = gen_meta.generate(TOPICS, ROOPKUND)
        self.assertIsNotNone(meta)
        self.assertEqual(meta["main_keyword"], "रूपकुंड झील")
        self.assertTrue(meta["yt_title"].startswith("रूपकुंड झील"))
        self.assertTrue(meta["description"].startswith("रूपकुंड झील"))
        self.assertTrue(meta["caption"].startswith("रूपकुंड झील"))

    def test_rejected_when_keyword_buried_in_title(self):
        bad = dict(AI_GOOD)
        bad["yt_title"] = "कंकालों का रहस्य — रूपकुंड झील की कहानी | Rahasya Bharat"
        with self._ai(bad):
            self.assertIsNone(gen_meta.generate(TOPICS, ROOPKUND))

    def test_untraceable_ai_keyword_replaced_by_extractive(self):
        bad = dict(AI_GOOD)
        bad["main_keyword"] = "बॉलीवुड"
        bad["yt_title"] = "झील का अनसुलझा रहस्य | Rahasya Bharat"
        with self._ai(bad):
            meta = gen_meta.generate(TOPICS, ROOPKUND)
        self.assertIsNotNone(meta)
        self.assertEqual(meta["main_keyword"], "रूपकुंड झील")
        self.assertTrue(meta["yt_title"].startswith("रूपकुंड झील"))


class TestExtractiveFallback(Base):
    """(b) AI unavailable -> fallback topic ke apne shabdon se;
    do topics ke set alag; fixed pool ka ek bhi tag nahi."""

    def test_fallback_is_topic_specific_and_pool_free(self):
        m1 = gen_meta.fallback_meta(TOPICS, ROOPKUND)
        m2 = gen_meta.fallback_meta(TOPICS, NALANDA)
        self.assertEqual(m1["main_keyword"], "रूपकुंड झील")
        self.assertEqual(m2["main_keyword"], "नालंदा विश्वविद्यालय")
        for m in (m1, m2):
            mk = m["main_keyword"]
            self.assertTrue(m["yt_title"].startswith(mk))
            self.assertTrue(m["description"].startswith(mk))
            self.assertTrue(m["caption"].startswith(mk))
            self.assertFalse(BANNED & set(m["hashtags"]),
                             f"pool/generic hashtag ghus gaya: {m['hashtags']}")
            self.assertNotEqual(m["fb_caption"], m["caption"])
        self.assertNotEqual(set(m1["hashtags"]), set(m2["hashtags"]))
        self.assertNotEqual(m1["yt_tags"], m2["yt_tags"])
        self.assertTrue(any("रूपकुंड" in t for t in m1["yt_tags"]))
        self.assertTrue(any("नालंदा" in t for t in m2["yt_tags"]))

    def test_fallback_passes_final_check(self):
        m1 = gen_meta.fallback_meta(TOPICS, ROOPKUND)
        m2 = gen_meta.fallback_meta(TOPICS, NALANDA)
        self.assertEqual(gen_meta.check_meta(m1, TOPICS, ROOPKUND), [])
        self.assertEqual(
            gen_meta.check_meta(m2, TOPICS, NALANDA,
                                prev_hashtags=m1["hashtags"]), [])


class TestFinalCheck(Base):
    """(c) check_meta: bahari hashtag/tag aur pichhli video jaisa
    set — teeno pakde jate hain; validator kabhi raise nahi karta."""

    def test_unrelated_hashtag_and_tag_caught(self):
        m = gen_meta.fallback_meta(TOPICS, ROOPKUND)
        m["hashtags"] = list(m["hashtags"]) + ["#IPL2026"]
        m["yt_tags"] = list(m["yt_tags"]) + ["cricket match highlights"]
        problems = gen_meta.check_meta(m, TOPICS, ROOPKUND)
        self.assertTrue(any("IPL2026" in p for p in problems), problems)
        self.assertTrue(any("cricket" in p for p in problems), problems)

    def test_same_hashtag_set_as_previous_caught(self):
        m = gen_meta.fallback_meta(TOPICS, ROOPKUND)
        problems = gen_meta.check_meta(m, TOPICS, ROOPKUND,
                                       prev_hashtags=m["hashtags"])
        self.assertTrue(any("pichhli" in p for p in problems), problems)

    def test_title_not_starting_with_keyword_caught(self):
        m = gen_meta.fallback_meta(TOPICS, ROOPKUND)
        m["yt_title"] = "कुछ और ही शीर्षक | Rahasya Bharat"
        problems = gen_meta.check_meta(m, TOPICS, ROOPKUND)
        self.assertTrue(any("title" in p for p in problems), problems)

    def test_validator_never_raises(self):
        self.assertIsInstance(gen_meta.check_meta({}, TOPICS, ROOPKUND),
                              list)
        self.assertIsInstance(
            gen_meta.check_meta({"yt_title": 5, "hashtags": None},
                                TOPICS, ROOPKUND), list)


class TestPlatformVariants(Base):
    """Spec point 6 (AI path): fb_caption alag rakha jata hai;
    AI na de to topic se derived banta hai — copy nahi."""

    def test_ai_fb_caption_kept(self):
        payload = dict(AI_GOOD)
        payload["fb_caption"] = ("रूपकुंड झील — फेसबुक के लिए अलग से "
                                  "लिखा गया पाठ, कहानी का सार यहाँ है।")
        with self._ai(payload):
            meta = gen_meta.generate(TOPICS, ROOPKUND)
        self.assertIn("फेसबुक के लिए अलग", meta["fb_caption"])
        self.assertNotEqual(meta["fb_caption"], meta["caption"])

    def test_fb_caption_derived_when_ai_omits(self):
        with self._ai(AI_GOOD):
            meta = gen_meta.generate(TOPICS, ROOPKUND)
        self.assertTrue(meta["fb_caption"].startswith("रूपकुंड झील"))
        self.assertNotEqual(meta["fb_caption"], meta["caption"])


if __name__ == "__main__":
    unittest.main()
