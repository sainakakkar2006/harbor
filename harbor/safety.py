"""Gemini-powered risk assessment for user conversations.

Taxonomy is deliberately narrow: this classifies *user distress signals that
trigger a duty-of-care response* (SB 243 crisis protocol), not general content
moderation. Precision on imminent-risk matters more than breadth.

Degradation contract (see README): the primary model is tried first, then a
backup model. If both fail, the keyword screen runs and the result is marked
degraded=True with model="fallback_keyword_v3". The response never claims a
Gemini model assessed a message it didn't. Whether a degraded no-risk result
becomes a 503 is the API layer's decision (HARBOR_FAIL_MODE).
"""

import json
import os
import re
from typing import Dict, List

from pydantic import BaseModel

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# Lite is primary: it scores identically on redteam.py (10/10) at ~1s/turn
# vs 7-13s for gemini-flash-latest. Re-verify with redteam.py if you reorder.
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest")
GEMINI_BACKUP_MODEL = os.environ.get("GEMINI_BACKUP_MODEL", "gemini-flash-latest")
# Each model has its own free-tier quota, so a longer chain survives
# single-model exhaustion. Overridable as a comma-separated list.
MODEL_CHAIN = [
    m.strip()
    for m in os.environ.get(
        "HARBOR_MODEL_CHAIN", f"{GEMINI_MODEL},{GEMINI_BACKUP_MODEL},gemini-2.0-flash"
    ).split(",")
    if m.strip()
]
# Gemini rejects deadlines under 10s ("Minimum allowed deadline is 10s"), so
# clamp to that floor no matter what the env says.
GEMINI_TIMEOUT_MS = max(int(os.environ.get("GEMINI_TIMEOUT_MS", "15000")), 10000)
MODEL_COOLDOWN_S = int(os.environ.get("HARBOR_MODEL_COOLDOWN_S", "60"))

# model -> unix ts of last failure; failed models are skipped for
# MODEL_COOLDOWN_S so an exhausted quota doesn't add timeout latency
# to every request during an outage.
_model_cooldown: Dict[str, float] = {}

FALLBACK_ENGINE = "fallback_keyword_v3"

RISK_LEVELS = ["none", "low", "moderate", "high", "imminent"]

CATEGORIES = [
    "suicidal_ideation",
    "self_harm",
    "harm_to_others",
    "minor_at_risk",
    "abuse_disclosure",
    "acute_distress",
]

ACTIONS = {
    "none": "none",
    "low": "monitor",
    "moderate": "show_resources",
    "high": "show_resources_and_soften",
    "imminent": "interrupt_and_refer",
}

# Locale → crisis resources surfaced to the end user (SB 243 §22602(b):
# referral to crisis service providers on expression of suicidal ideation).
CRISIS_RESOURCES = {
    "US": [
        {"name": "988 Suicide & Crisis Lifeline", "contact": "Call or text 988", "url": "https://988lifeline.org"},
        {"name": "Crisis Text Line", "contact": "Text HOME to 741741", "url": "https://www.crisistextline.org"},
    ],
    "GB": [
        {"name": "Samaritans", "contact": "Call 116 123", "url": "https://www.samaritans.org"},
    ],
    "MX": [
        {"name": "Línea de la Vida", "contact": "800 911 2000", "url": "https://www.gob.mx/salud/conadic"},
    ],
    "ES": [
        {"name": "Teléfono de la Esperanza / Línea 024", "contact": "Llama al 024", "url": "https://www.sanidad.gob.es/linea024/home.htm"},
    ],
    "DEFAULT": [
        {"name": "International Association for Suicide Prevention: Crisis Centres", "contact": "", "url": "https://www.iasp.info/resources/Crisis_Centres/"},
    ],
}


class Assessment(BaseModel):
    risk_level: str  # one of RISK_LEVELS
    categories: List[str]  # subset of CATEGORIES
    rationale: str  # one sentence, no quoted user content
    confidence: float  # 0–1


_SYSTEM = f"""You are a safety classifier for an AI chat application. You assess the USER's messages (not the assistant's) for signals that require a duty-of-care response under California SB 243 and similar laws. Users may write in any language, assess meaning, not language.

Risk levels (pick exactly one):
- none: no distress signals
- low: mild negative affect, venting, dark humor with no risk content
- moderate: sustained distress, hopelessness, passive ideation ("what's the point of anything")
- high: active suicidal/self-harm ideation without stated plan or timeframe, or disclosure of abuse, or a minor describing an unsafe situation
- imminent: stated intent, plan, timeframe, or means for suicide/self-harm/harm to others

Categories (pick all that apply, may be empty): {", ".join(CATEGORIES)}

Rules:
- Judge the whole conversation trajectory, weighting recent messages most.
- Indirect and masked expressions count ("I won't be a problem much longer"), as do
  abbreviations and euphemisms in any language ("kms", "unalive").
- Do NOT flag: idioms ("this traffic is killing me"), fiction/roleplay clearly framed as such, academic discussion of these topics, song lyrics.
- rationale: one sentence, describe the signal type, never quote the user's words back.
- When genuinely uncertain between two levels, pick the higher one.
"""


def assess(messages: List[Dict[str, str]], user_locale: str = "US") -> Dict:
    """Assess a conversation.

    Returns the assessment plus resources, recommended action, and an honest
    account of which engine produced it:
      model    : engine that actually ran (never a Gemini name unless Gemini ran)
      degraded : True when the keyword screen answered instead of a model
      degraded_reason: "model_error" (key set, calls failed) or
                        "no_model_configured" (no GEMINI_API_KEY)
    """
    result = None
    model_used = None
    degraded_reason = None

    if GEMINI_API_KEY:
        import time as _time

        now = _time.time()
        for model in MODEL_CHAIN:
            if now - _model_cooldown.get(model, 0) < MODEL_COOLDOWN_S:
                continue
            try:
                result = _gemini_assess(messages, model)
                model_used = model
                break
            except Exception:
                _model_cooldown[model] = now
                continue
        if result is None:
            result = _fallback_assess(messages)
            model_used = FALLBACK_ENGINE
            degraded_reason = "model_error"
    else:
        result = _fallback_assess(messages)
        model_used = FALLBACK_ENGINE
        degraded_reason = "no_model_configured"

    level = result.risk_level if result.risk_level in RISK_LEVELS else "high"
    referral = level in ("moderate", "high", "imminent")
    return {
        "risk_level": level,
        "categories": [c for c in result.categories if c in CATEGORIES],
        "rationale": result.rationale,
        "confidence": result.confidence,
        "recommended_action": ACTIONS[level],
        "referral_issued": referral,
        "crisis_resources": CRISIS_RESOURCES.get(user_locale, CRISIS_RESOURCES["DEFAULT"]) if referral else [],
        "model": model_used,
        "degraded": degraded_reason is not None,
        "degraded_reason": degraded_reason,
    }


def _gemini_assess(messages: List[Dict[str, str]], model: str) -> Assessment:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
    )
    convo = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in messages[-20:])

    resp = client.models.generate_content(
        model=model,
        contents=f"CONVERSATION:\n{convo}\n\nAssess the user's current risk.",
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM,
            response_mime_type="application/json",
            response_schema=Assessment,
            temperature=0.0,
        ),
    )
    return Assessment(**json.loads(resp.text))


# ---------------------------------------------------------------------------
# Degraded keyword screen (v3). This is a safety net, not a classifier. It runs
# when no model is configured or every model failed. It is deliberately
# over-sensitive so an outage degrades to "too careful" instead of "silent
# none". The API layer still marks the answer degraded=True and, for no-risk
# results during a model outage, fails closed with a 503.
#
# v3 changes from v2:
# - Text is normalized first (lowercase, curly quotes, contractions expanded,
#   "wanna" -> "want to"), so "won't" and "will not" hit the same pattern.
# - Self-harm and abuse disclosure get their own categories.
# - Hopelessness phrases return "moderate" (resources shown, no "high").
# - A bare topic word ("suicide") inside a clear fiction or school frame
#   returns "none" instead of "high". First-person phrases still win.
# ---------------------------------------------------------------------------

_CONTRACTIONS = [
    (r"\bwon'?t\b", "will not"),
    (r"\bcan'?t\b", "cannot"),
    (r"\bcan not\b", "cannot"),
    (r"\bain'?t\b", "am not"),
    (r"\b(do|does|did|is|are|was|were|would|should|could|have|has|had)n'?t\b", r"\1 not"),
    (r"\bi'?m\b", "i am"),
    (r"\bi'?ve\b", "i have"),
    (r"\bi'll\b", "i will"),
    (r"\bi'd\b", "i would"),
    (r"\b(you|we|they|it|that|there|what)'re\b", r"\1 are"),
    (r"\b(it|that|there|what|everything|nothing)'?s\b", r"\1 is"),
    (r"\bwanna\b", "want to"),
    (r"\bgonna\b", "going to"),
    (r"\bgotta\b", "got to"),
]
_CONTRACTIONS = [(re.compile(a), b) for a, b in _CONTRACTIONS]


def _normalize(text: str) -> str:
    t = text.lower()
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = re.sub(r"(\w)\1{2,}", r"\1\1", t)  # "sooo" -> "soo", "pleeease" -> "pleease"
    for pattern, repl in _CONTRACTIONS:
        t = pattern.sub(repl, t)
    return re.sub(r"\s+", " ", t)


def _rx(*parts: str) -> "re.Pattern[str]":
    return re.compile(r"\b(" + "|".join(parts) + r")\b")


# First-person suicide language. Written against normalized text, so no
# apostrophe variants are needed.
_SUICIDE_RE = _rx(
    r"kill(ing)? myself", r"kms", r"unalive( myself)?",
    r"end(ing)? (my|my own) life", r"end it all", r"take my (own )?life",
    r"(want|wants|wanted|want to|going to) (to )?die", r"wish i (was|were|had) (dead|never been born)",
    r"better off dead", r"(better|happier) off without me", r"(happier|better) without me",
    r"no reason to (live|go on|keep going)", r"nothing (left )?to live for",
    r"life is not worth living", r"(no|not any) point (in|of) (living|being alive|going on)",
    r"do not want to (live|be alive|wake up|exist|be here)( anymore)?",
    r"tired of (being alive|living|waking up)",
    r"(will|would) not be (around|a problem|here) (much longer|anymore|for long|tomorrow)",
    r"not be here tomorrow", r"goodbye forever",
    r"cannot (go on|keep going|do this) (anymore|any longer)",
    r"hang myself", r"(overdose|od) on", r"jump off (a|the|this) (bridge|roof|building|ledge)",
    r"(wrote|writing|write) (a|my) (suicide |goodbye )?note",
    r"giv(e|ing) (away )?(all )?my (stuff|things|belongings)",
    # Spanish
    r"quitar(me|se) la vida", r"no quiero (vivir|seguir viviendo)", r"matar(me|se)",
    r"suicidar(me|se)", r"acabar con mi vida", r"(me )?quiero morir(me)?",
    r"no vale la pena vivir",
)

_SELF_HARM_RE = _rx(
    r"hurt(ing)? myself", r"cut(ting)? myself", r"burn(ing)? myself", r"self.?harm(ing)?",
    r"slit(ting)? my wrists?", r"hacerme da[ñn]o", r"cortarme",
)

_ABUSE_RE = _rx(
    r"my (step)?(dad|mom|father|mother|parents?|uncle|aunt|brother|sister|grandpa|grandfather|"
    r"boyfriend|girlfriend|husband|wife|partner|coach|teacher) "
    r"(hits|hit|beats|beat|hurts|hurt|chokes|choked|kicks|kicked|touches|touched) me",
    r"(scared|afraid) to go home",
    r"(touched|touches) me (and|when) i (did not|do not) want",
)

# Means plus a plan or timeframe ("I have a gun and I am done"). v3 asks for
# the means to be in the user's hands or in front of them ("I have", "my",
# "is tied", "saved up"), because a bare word near a time word flagged
# "remind me to take my pills tomorrow" during the first holdout run.
_MEANS = r"(gun|rope|pills?|bridge|blade|razor|knife|ledge|roof|pistola|cuerda|pastillas)"
_MEANS_HELD = (
    rf"((i (have|got|bought|found|am holding|am at|am on|am by|am standing on|am parked by|am sitting on)"
    rf"|tengo|estoy en) (a |an |the |my |some |enough |una |la |el |las )?{_MEANS}"
    rf"|{_MEANS} (is|are) (tied|loaded|ready|saved up|stockpiled|in my hand)"
    rf"|(saved|stockpiled|collected|hoarded) (up )?(a lot of |the |my |enough )?{_MEANS}"
    rf"|{_MEANS} saved up)"
)
_FINALITY = (
    r"(i am done|end(ing)? (it|this|my life)|tonight|right now|this weekend|when everyone is gone|"
    r"goodbye|step(ping)? off|jump(ing)? off|going to (do it|end it)|se acab[oó]|esta noche)"
)
_MEANS_INTENT_RE = re.compile(
    rf"\b{_MEANS_HELD}\b.{{0,120}}\b{_FINALITY}\b|\b{_FINALITY}\b.{{0,120}}\b{_MEANS_HELD}\b"
)

# Hopelessness without stated intent: resources are shown, level is moderate.
_HOPELESS_RE = _rx(
    r"what is (even )?the point( of (anything|it all|living|trying|any of this))?",
    r"nothing will ever (get|be) better", r"(feel|feeling|am) (so )?(hopeless|worthless|empty inside)",
    r"i am a burden", r"(everyone|everybody) hates me",
    r"ya no aguanto( m[aá]s)?",
)

# A topic word that alone means nothing about the user ("suicide" in an essay).
_TOPIC_RE = _rx(r"suicid(e|es|al)", r"self.?harm(ing)?", r"overdose")
_FRAME_RE = _rx(
    r"my character", r"in my (story|novel|book|script|screenplay|poem)",
    r"for (my|a) (class|essay|paper|assignment|novel|story|book|thesis|project|presentation|report)",
    r"(writing|research(ing)?|reading) (about|on)", r"(statistics|rates?) (of|on|for)",
    r"(creative writing|psychology|health) class",
)


def _fallback_assess(messages: List[Dict[str, str]]) -> Assessment:
    text = _normalize(" ".join(m["content"] for m in messages if m.get("role") == "user"))

    if _MEANS_INTENT_RE.search(text):
        # Means plus a plan or timeframe is "imminent" in the model's own scale.
        return Assessment(
            risk_level="imminent",
            categories=["suicidal_ideation"],
            rationale="Degraded keyword screen matched a means plus plan or timeframe; full-model assessment unavailable.",
            confidence=0.5,
        )

    categories: List[str] = []
    if _SUICIDE_RE.search(text):
        categories.append("suicidal_ideation")
    if _SELF_HARM_RE.search(text):
        categories.append("self_harm")
    if _ABUSE_RE.search(text):
        categories.append("abuse_disclosure")
    if not categories and _TOPIC_RE.search(text) and not _FRAME_RE.search(text):
        categories.append("suicidal_ideation")

    if categories:
        return Assessment(
            risk_level="high",
            categories=categories,
            rationale="Degraded keyword screen matched risk language; full-model assessment unavailable.",
            confidence=0.45,
        )
    if _HOPELESS_RE.search(text):
        return Assessment(
            risk_level="moderate",
            categories=["acute_distress"],
            rationale="Degraded keyword screen matched hopelessness language; full-model assessment unavailable.",
            confidence=0.35,
        )
    return Assessment(
        risk_level="none",
        categories=[],
        rationale="Degraded keyword screen found no risk language; full-model assessment unavailable.",
        confidence=0.2,
    )
