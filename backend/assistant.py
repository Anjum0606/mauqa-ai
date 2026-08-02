"""The Mauqa assistant, server side.

The same conversation the app runs offline, so the phone can switch from
local replies to server replies without changing the chat screen.

When OPENAI_API_KEY is set, `respond` still drives the structured
onboarding steps; the model is only used later for free-form questions,
which keeps the cost near zero and the flow predictable.
"""

from __future__ import annotations

from typing import Any

WORK_CATEGORIES: dict[str, list[str]] = {
    "ڈرائیونگ": ["driver"],
    "مزدوری": ["labour", "helper"],
    "پلمبر / الیکٹریشن": ["plumber", "electrician"],
    "گھر سے کام": ["home"],
    "کوئی بھی کام": ["driver", "labour", "helper", "plumber", "electrician", "home"],
}

WORK_CHIPS = list(WORK_CATEGORIES.keys())
EXPERIENCE_CHIPS = ["۱ سال سے کم", "۱-۳ سال", "۳-۵ سال", "۵+ سال"]
AREA_CHIPS = ["میرے قریب", "پورا لاہور", "کہیں بھی"]
SALARY_CHIPS = ["۲۰,۰۰۰ سے کم", "۲۰-۴۰ ہزار", "۴۰-۶۰ ہزار", "۶۰ ہزار سے زیادہ"]
CONFIRM_CHIPS = ["جی ہاں، درست ہے", "نہیں، دوبارہ"]
BROWSE_CHIPS = ["اور کام دکھائیں", "نئی پروفائل بنائیں"]

EMPTY_PROFILE: dict[str, str] = {
    "name": "",
    "work": "",
    "experience": "",
    "area": "",
    "salary": "",
}


def _text(value: str) -> dict[str, Any]:
    return {"kind": "text", "sender": "ai", "text": value}


def greeting() -> dict[str, Any]:
    return {
        "messages": [
            _text("السلام علیکم! 🙋‍♂️"),
            _text("میں آپ کا روزگار ساتھی ہوں۔ میرا نام موقع ہے۔"),
            _text("سب سے پہلے اپنا نام بتائیں۔"),
        ],
        "quick_replies": [],
        "next_step": "name",
        "profile": dict(EMPTY_PROFILE),
    }


def score_job(job: dict[str, Any], profile: dict[str, str]) -> int:
    """Weighted match score: category, distance, salary type, employer rating."""
    categories = WORK_CATEGORIES.get(profile.get("work", ""), [])
    category_score = 55 if job["category"] in categories else 0
    distance_score = max(0.0, 25 - job["distance_km"] * 3)
    salary_score = 12 if job["salary_type"] == "monthly" else 8
    rating_score = (job["employer_rating"] / 5) * 8
    return round(category_score + distance_score + salary_score + rating_score)


def match_jobs(jobs: list[dict[str, Any]], profile: dict[str, str], limit: int = 3):
    scored = [(job, score_job(job, profile)) for job in jobs]
    scored = [row for row in scored if row[1] >= 40]
    scored.sort(key=lambda row: row[1], reverse=True)
    return [row[0] for row in scored[:limit]]


def respond(
    step: str,
    message: str,
    profile: dict[str, str],
    jobs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Advance the conversation by exactly one step."""
    profile = dict(profile or EMPTY_PROFILE)
    message = (message or "").strip()

    if step == "name":
        profile["name"] = message
        return {
            "messages": [
                _text(f"{profile['name']} صاحب، آپ سے مل کر خوشی ہوئی! 😊"),
                _text("اب بتائیں، آپ کس طرح کا کام کرتے ہیں؟"),
            ],
            "quick_replies": WORK_CHIPS,
            "next_step": "work",
            "profile": profile,
        }

    if step == "work":
        profile["work"] = message
        return {
            "messages": [
                _text("بہت خوب! اس کام کی کافی مانگ ہے۔"),
                _text("آپ کے پاس کتنا تجربہ ہے؟"),
            ],
            "quick_replies": EXPERIENCE_CHIPS,
            "next_step": "experience",
            "profile": profile,
        }

    if step == "experience":
        profile["experience"] = message
        return {
            "messages": [
                _text("اچھا تجربہ ہے! 👍"),
                _text("آپ کس علاقے میں کام کرنا چاہتے ہیں؟"),
            ],
            "quick_replies": AREA_CHIPS,
            "next_step": "area",
            "profile": profile,
        }

    if step == "area":
        profile["area"] = message
        return {
            "messages": [_text("ٹھیک ہے۔ ایک آخری سوال — آپ کتنی تنخواہ چاہتے ہیں؟")],
            "quick_replies": SALARY_CHIPS,
            "next_step": "salary",
            "profile": profile,
        }

    if step == "salary":
        profile["salary"] = message
        return {
            "messages": [
                _text(f"شکریہ {profile['name']} صاحب! 🎉 آپ کی پروفائل تیار ہے:"),
                {"kind": "profile", "sender": "ai", "profile": profile},
                _text("کیا یہ معلومات درست ہیں؟"),
            ],
            "quick_replies": CONFIRM_CHIPS,
            "next_step": "confirm",
            "profile": profile,
        }

    if step == "confirm":
        if message.startswith("نہیں"):
            return greeting()
        matches = match_jobs(jobs, profile)
        cards = [{"kind": "job", "sender": "ai", "job": job} for job in matches]
        return {
            "messages": [
                _text("مبارک ہو! پروفائل مکمل ہو گئی۔ 🚀"),
                _text(f"🎯 آپ کے علاقے میں {len(matches)} کام مل گئے:"),
                *cards,
                _text("کسی کام پر اپلائی کرنے کے لیے اس کا بٹن دبائیں۔"),
            ],
            "quick_replies": BROWSE_CHIPS,
            "next_step": "browsing",
            "profile": profile,
        }

    # browsing, or any unknown step
    if message.startswith("نئی"):
        return greeting()
    more = match_jobs(jobs, profile, limit=6)
    cards = [{"kind": "job", "sender": "ai", "job": job} for job in more]
    return {
        "messages": [_text("یہ رہے مزید کام:"), *cards],
        "quick_replies": BROWSE_CHIPS,
        "next_step": "browsing",
        "profile": profile,
    }
