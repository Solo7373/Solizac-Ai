"""Permissioned public-facts lookup for the Solizac prototype.

This module is the only place the prototype talks to the internet. It is a real
network call, but it only ever sends a short, public fact question to a
Wikipedia API endpoint. No messages, contacts, uploads, browser data or other
personal data are ever included in a query.

The function fails closed: it raises :class:`WebLookupError` when the lookup
cannot be completed, so the reply is "I couldn't reach Wikipedia" rather than a
guessed fact. A cached public answer may be reused (marked as saved) when the
network is unavailable.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from urllib.parse import quote

import httpx

from .. import config, db


WIKI_BASE_URL = "https://en.wikipedia.org/w/api.php"
WIKI_HOST = "en.wikipedia.org"
USER_AGENT = "SolizacAI/0.1 (local educational prototype; +https://localhost/solizac)"

_MAX_QUERY_CHARS = 140
_MAX_SEARCH_RESULTS = 3


class WebLookupError(RuntimeError):
    """Raised when a public-fact lookup cannot be completed honestly."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"web_lookup_{code}")
        self.code = code
        self.detail = detail


def _clean_text(value: str) -> str:
    cleaned = value or ""
    cleaned = re.sub(r"<!--.*?-->", "", cleaned, flags=re.S)
    cleaned = re.sub(r"<ref[^>]*>.*?</ref>", "", cleaned, flags=re.S | re.I)
    cleaned = re.sub(r"<ref[^>]*/>", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\{\{[^}]*\}\}", "", cleaned)
    cleaned = re.sub(r"\[\[(?:[^|\]]*\|)?([^|\]]+)\]\]", r"\1", cleaned)
    cleaned = re.sub(r"''+", "", cleaned)
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    cleaned = re.sub(r"[ \t\r\n]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.;:-")
    # Drop translation glosses like "(Jiji kuu la Nairobi, in Swahili)" so the
    # student-facing answer stays clean.
    cleaned = re.sub(r"\([^)]*?(swahili|kiswahili|luganda|english|kiingereza|yoruba|latin)[^)]*\)", "", cleaned, flags=re.I)
    return cleaned


def _clean_wikitext(value: str) -> str:
    """Clean wikitext without destroying infobox pipes (| key = value)."""
    cleaned = value or ""
    cleaned = re.sub(r"<!--.*?-->", "", cleaned, flags=re.S)
    cleaned = re.sub(r"<ref[^>]*>.*?</ref>", "", cleaned, flags=re.S | re.I)
    cleaned = re.sub(r"<ref[^>]*/>", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\[\[(?:[^|\]]*\|)?([^|\]]+)\]\]", r"\1", cleaned)
    cleaned = re.sub(r"''+", "", cleaned)
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    return cleaned


def _infobox_raw(wikitext: str, field: str) -> str:
    """Return an infobox field value without stripping its templates."""
    match = re.search(rf"\|\s*{re.escape(field)}\s*=\s*([^\n]+)", wikitext or "", re.I)
    return match.group(1).strip() if match else ""


_MONTH_PATTERN = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|"
    r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_birth_date(value: str) -> date | None:
    """Parse the common Wikipedia ``birth_date`` infobox formats."""
    text = value or ""
    template = re.search(
        r"\{\{\s*birth[-_ ]date(?:\s+and\s+age)?\s*\|\s*(\d{4})\s*\|\s*"
        r"(\d{1,2})\s*\|\s*(\d{1,2})",
        text,
        re.I,
    )
    if template:
        year, month, day = (int(part) for part in template.groups())
        return _safe_date(year, month, day)

    iso = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text)
    if iso:
        year, month, day = (int(part) for part in iso.groups())
        found = _safe_date(year, month, day)
        if found:
            return found

    day_first = re.search(
        rf"\b(\d{{1,2}})\s+({_MONTH_PATTERN})\.?,?\s+(\d{{4}})\b", text, re.I
    )
    if day_first:
        day = int(day_first.group(1))
        month = _MONTHS.get(day_first.group(2).lower()[:3])
        if month:
            return _safe_date(int(day_first.group(3)), month, day)

    month_first = re.search(
        rf"\b({_MONTH_PATTERN})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b", text, re.I
    )
    if month_first:
        month = _MONTHS.get(month_first.group(1).lower()[:3])
        if month:
            return _safe_date(
                int(month_first.group(3)), month, int(month_first.group(2))
            )
    return None


def _age_on(birth: date, today: date | None = None) -> int:
    today = today or date.today()
    return today.year - birth.year - (
        (today.month, today.day) < (birth.month, birth.day)
    )


def _format_birth_date(birth: date) -> str:
    return f"{birth.day} {birth.strftime('%B %Y')}"


def _age_answer(person: str, birth: date, today: date | None = None) -> str:
    age = _age_on(birth, today)
    return f"{person} is {age} years old (born {_format_birth_date(birth)})."


def _refresh_age_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Recompute an age answer so a cached birth date never goes stale."""
    if payload.get("kind") != "age":
        return payload
    try:
        birth = date.fromisoformat(str(payload.get("birth_date") or ""))
    except ValueError:
        return payload
    person = str(payload.get("person") or payload.get("topic") or "That person")
    payload["age"] = _age_on(birth)
    payload["answer"] = _age_answer(person, birth)
    return payload


def _page_source(title: str) -> dict[str, Any]:
    return {
        "title": title,
        "url": f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
        "site": "Wikipedia",
    }


def _normalize_query(query: str, kind: str) -> str:
    cleaned = re.sub(r"\s+", " ", (query or "").strip()).strip(" .,!?:;")
    if not cleaned:
        raise WebLookupError("empty_question", "The question was empty.")
    if len(cleaned) > _MAX_QUERY_CHARS:
        raise WebLookupError("question_too_long", "The question was too long.")
    low = cleaned.lower()
    # "US" as a country is not the pronoun "us". Normalise the common country
    # spellings before the privacy scan so "president of the US" is allowed.
    scan = re.sub(
        r"(?<!\w)U\.?S\.?A?\.?(?!\w)|(?<!\w)USA(?!\w)", "United States", cleaned
    )
    personal = re.search(
        r"\b(?:my|our|your|his|her|its|their|me|i|we|us|he|she|him|them|they)\b",
        scan.lower(),
    )
    if personal:
        raise WebLookupError(
            "personal_question",
            "I only look up public facts here, not questions about you.",
        )
    if "@" in cleaned or re.search(r"\b(?:\+?\d[\d\-]{6,}\b)", low):
        raise WebLookupError("not_public", "That question looks private. I won't look it up.")
    if kind not in {"general", "president", "capital", "full_form", "age"}:
        raise WebLookupError("bad_kind", f"Unknown lookup kind: {kind}")
    return cleaned


def _first_sentences(text: str, max_chars: int = 420) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    picked: list[str] = []
    total = 0
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if picked and total + len(sentence) > max_chars:
            break
        picked.append(sentence)
        total += len(sentence) + 1
    return " ".join(picked) if picked else (text or "").strip()


def _full_form(extract: str, acronym: str) -> str | None:
    text = extract or ""
    patterns = [
        r"trading\s+as\s+([A-Za-z][A-Za-z0-9&.\- ]{2,60}?)\s*\(([^)]+)\)",
        r"(?:known\s+as|short\s+for|stands\s+for|abbreviation)\s+([^,.]{3,60})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if not match:
            continue
        if pattern.startswith("trading"):
            full = match.group(1).strip().strip("'").title()
            short = match.group(2).strip().upper()
            if short.upper() == (acronym or "").upper():
                return full
        else:
            full = match.group(1).strip()
            if full.upper() == (acronym or "").upper():
                return full
    return None


def _search_public(query: str) -> list[dict[str, Any]]:
    params = {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "generator": "search",
        "gsrsearch": query,
        "gsrlimit": _MAX_SEARCH_RESULTS,
        "prop": "extracts|info|pageprops",
        "inprop": "url",
        "exintro": 1,
        "exchars": 1200,
        "explaintext": 1,
        "redirects": 1,
        "ppprop": "disambiguation",
    }
    with httpx.Client(
        timeout=httpx.Timeout(float(config.WEB_LOOKUP_TIMEOUT_SECONDS), connect=4.0),
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        response = client.get(WIKI_BASE_URL, params=params)
        response.raise_for_status()
        payload = response.json()
    pages_list = (payload.get("query", {}).get("pages") or [])
    pages_iter = pages_list.values() if isinstance(pages_list, dict) else pages_list
    out: list[dict[str, Any]] = []
    for page in pages_iter:
        if not isinstance(page, dict) or page.get("ns") != 0:
            continue
        if page.get("pageprops", {}).get("disambiguation"):
            continue
        extract = _clean_text(page.get("extract") or "")
        if not page.get("title") or not extract:
            continue
        out.append(page)
    out.sort(key=lambda item: int(item.get("index") or 999))
    return out[:_MAX_SEARCH_RESULTS]


def _fetch_wikitext(title: str) -> str:
    params = {
        "action": "parse",
        "page": title,
        "prop": "wikitext",
        "format": "json",
        "formatversion": "2",
        "redirects": 1,
    }
    with httpx.Client(
        timeout=httpx.Timeout(float(config.WEB_LOOKUP_TIMEOUT_SECONDS), connect=4.0),
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        response = client.get(WIKI_BASE_URL, params=params)
        response.raise_for_status()
        payload = response.json()
    page = (payload.get("parse") or {}).get("page") or (payload.get("parse") or {})
    return str((page or {}).get("wikitext") or "")


def _source_of(page: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": page.get("title") or "Wikipedia",
        "url": page.get("fullurl") or f"https://en.wikipedia.org/wiki/{page.get('title', '')}",
        "site": "Wikipedia",
    }


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _stale_cache(key: str) -> dict[str, Any] | None:
    row = db.fetchone(
        "SELECT payload_json, fetched_at FROM web_cache WHERE query_key = ?", (key,)
    )
    if not row:
        return None
    payload = db.jload(row["payload_json"], None)
    if not payload or not payload.get("ok"):
        return None
    payload["cached"] = True
    payload["stale"] = True
    payload["fetched_at"] = row.get("fetched_at") or payload.get("fetched_at")
    return _refresh_age_payload(payload)


def _fresh_cache(key: str) -> dict[str, Any] | None:
    fresh = db.fetchone(
        "SELECT payload_json, fetched_at FROM web_cache WHERE query_key = ?", (key,)
    )
    if not fresh:
        return None
    payload = db.jload(fresh["payload_json"], None)
    if not payload or not payload.get("ok"):
        return None
    fetched_at = str(fresh.get("fetched_at") or payload.get("fetched_at") or "")
    try:
        parsed = datetime.fromisoformat(fetched_at)
        age_hours = (datetime.now().astimezone() - parsed).total_seconds() / 3600.0
    except (TypeError, ValueError):
        age_hours = config.WEB_LOOKUP_CACHE_HOURS + 24.0
    if age_hours > config.WEB_LOOKUP_CACHE_HOURS:
        return None
    payload["cached"] = True
    payload["fetched_at"] = fetched_at
    return _refresh_age_payload(payload)


def _fetch_public_fact(query: str, kind: str) -> dict[str, Any]:
    cleaned = _normalize_query(query, kind)
    key = f"{kind}:{cleaned.strip().lower()}"

    cached = _fresh_cache(key)
    if cached is not None:
        return cached

    pages = _search_public(cleaned)
    if not pages:
        raise WebLookupError("not_found", f"No public article matched “{cleaned}”.")

    source = _source_of(pages[0])
    fetched_at = _now_iso()
    payload: dict[str, Any] = {
        "ok": True,
        "tool": "web.lookup",
        "kind": kind,
        "query": cleaned,
        "sources": [source],
        "fetched_at": fetched_at,
        "cached": False,
    }

    if kind == "president":
        subject = cleaned[len("president of "):].strip() if cleaned.lower().startswith("president of ") else cleaned
        wikitext = _clean_wikitext(_fetch_wikitext(pages[0]["title"]))
        incumbent = _infobox_raw(wikitext, "incumbent")
        since = _infobox_raw(wikitext, "incumbent_since")
        incumbent_name = _clean_text(incumbent) if incumbent else None
        since_value = _clean_text(since) if since else None
        if incumbent_name:
            answer = f"The current president of {subject} is {incumbent_name}."
            if since_value:
                answer += f" In office since {since_value}."
        else:
            # A search hit that does not name an incumbent is not an answer —
            # e.g. "president of Qatar" can surface "Qatar Sports Club".
            raise WebLookupError(
                "not_found",
                f"Wikipedia doesn't list a current president for {subject}.",
            )
        payload["answer"] = answer
        payload["topic"] = subject
    elif kind == "age":
        low = cleaned.lower()
        office_page = next(
            (
                page
                for page in pages
                if (page.get("title") or "").lower().startswith("president of ")
            ),
            None,
        )
        if low.startswith("president of "):
            subject = cleaned[len("president of "):].strip()
            office_title = (
                office_page.get("title") if office_page else f"President of {subject}"
            )
            office_wikitext = _clean_wikitext(_fetch_wikitext(office_title))
            incumbent = _clean_text(_infobox_raw(office_wikitext, "incumbent"))
            if not incumbent:
                raise WebLookupError(
                    "not_found",
                    f"Wikipedia doesn't list a current president for {subject}.",
                )
            # Drop parenthetical notes such as "(since 1986)" and any leftover
            # reference markers before fetching the person's birth date.
            person = re.sub(r"\s*\([^)]*\)", "", incumbent).strip()
            sources = [_page_source(person), _page_source(office_title)]
        else:
            person = _clean_text(pages[0].get("title") or cleaned)
            sources = [_source_of(pages[0])]

        person_wikitext = _clean_wikitext(_fetch_wikitext(person))
        birth = _parse_birth_date(_infobox_raw(person_wikitext, "birth_date"))
        if birth is None:
            raise WebLookupError(
                "not_found",
                f"Wikipedia doesn't list a birth date for {person}.",
            )
        payload["answer"] = _age_answer(person, birth)
        payload["person"] = person
        payload["birth_date"] = birth.isoformat()
        payload["age"] = _age_on(birth)
        payload["topic"] = person
        payload["sources"] = sources
    elif kind == "full_form":
        acronym = cleaned.strip().upper()
        full = _full_form(_clean_text(pages[0].get("extract") or ""), acronym)
        if full:
            payload["answer"] = f"{acronym} stands for {full}."
            payload["full_form"] = full
        else:
            payload["answer"] = _first_sentences(_clean_text(pages[0].get("extract") or ""), max_chars=420)
    else:
        payload["answer"] = _first_sentences(_clean_text(pages[0].get("extract") or ""), max_chars=420)
        # The article title is a better follow-up anchor than the raw question.
        payload["topic"] = _clean_text(pages[0].get("title") or cleaned)

    db.execute(
        "INSERT OR REPLACE INTO web_cache (query_key, query, kind, payload_json, fetched_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (key, cleaned, kind, db.jdump(payload), fetched_at),
    )
    return payload


def lookup(query: str, kind: str = "general") -> dict[str, Any]:
    """Return a public-fact answer, reusing a fresh cache or failing closed."""
    if not config.WEB_LOOKUP_ENABLED:
        raise WebLookupError("disabled", "Internet lookups are off.")

    cleaned = _normalize_query(query, kind)
    key = f"{kind}:{cleaned.strip().lower()}"

    cached = _fresh_cache(key)
    if cached is not None:
        return cached

    try:
        payload = _fetch_public_fact(cleaned, kind)
    except WebLookupError as exc:
        # Fall back to a stale answer only when the network failed; a clear
        # "not found" answer must stay honest instead of reusing old data.
        if exc.code == "unreachable":
            stale = _stale_cache(key)
            if stale is not None:
                return stale
        raise
    except Exception:
        stale = _stale_cache(key)
        if stale is not None:
            return stale
        raise WebLookupError("unreachable", "The public-fact lookup could not complete.")

    return payload


def clear_cache() -> int:
    """Remove cached public facts (used by tests and the demo reset flow)."""
    rows = db.fetchall("SELECT query_key FROM web_cache")
    for row in rows:
        db.execute("DELETE FROM web_cache WHERE query_key = ?", (row.get("query_key"),))
    return len(rows)
