#!/usr/bin/env python3
"""Claim lookup and page extraction for the factcheck skill.

Two jobs, one entry point:

- ``lookup``: find an already published Russian fact-check of a claim —
  Lapsha Media site search, Google Fact Check Tools (with an API key), and the
  catalogs of Provereno.Media / Factcheck.kz / Factcheck.afp whose sites block a
  datacenter IP. A catalog hit is unverified: open the URL before citing it.
- ``page``: fetch one URL and print its extracted text plus any embedded
  schema.org ClaimReview record (claim, verdict, publisher, date).

Only stdlib. No claim is ever turned into a verdict here: the script reports
what it found, the agent reads the pages and decides.

Usage:
  factcheck-lookup.py lookup "запрос для сравнения с заголовками"
  factcheck-lookup.py page https://lapsha.media/feiky/<slug>/
  factcheck-lookup.py --selftest

Exit codes: 0 ok, 1 no hits, 2 bad usage, 3 every network source failed.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import base64
import urllib.parse
import urllib.request

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0.0.0 Safari/537.36"
)
TIMEOUT = 25
LAPSHA_API = "https://lapsha.media/wp-json/wp/v2/posts"
LAPSHA_SEARCH = "https://lapsha.media/search/"
GFC_API = "https://factchecktools.googleapis.com/v1alpha1/claims:search"
GITHUB_API = "https://api.github.com"
# Catalogs only: a raw.githubusercontent.com copy of the same catalog serves the
# sites that refuse this host directly.
CATALOGS = [
    ("Provereno.Media", "provereno_media"),
    ("Factcheck.kz", "factcheck_kz"),
    ("Factcheck.afp.com", "factcheck_afp"),
]
LAPSHA_ARTICLE_TYPES = ("feiky", "longridy", "stati")

_SCRIPT_STYLE_RE = re.compile(r"<(script|style|svg|noscript)[^>]*>.*?</\1>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[^\S\n]+")
_WORD_RE = re.compile(r"[a-zа-я0-9]+")
# Function words carry no claim signal and would inflate every overlap.
STOPWORDS = frozenset(
    """и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по
    только ее мне было вот от меня еще нет о из ему теперь когда даже ну вдруг ли если
    уже или ни быть был него до вас нибудь опять уж вам ведь там потом себя ничего ей
    может они тут где есть надо ней для мы тебя их чем была сам чтоб без будто чего раз
    тоже себе под будет ж тогда кто этот того потому этого какой совсем ним здесь этом
    один почти мой тем чтобы нее сейчас были куда зачем всех никогда можно при наконец
    два об другой хоть после над больше тот через эти нас про всего них какая много
    разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой
    им более всегда конечно всю между это также который которые которая которых однако
    является стал стала году году год россии российский российская российские сша млн
    тыс процента процентов""".split()
)

# Function words removed when shortening a claim into a search phrase; unlike
# STOPWORDS it keeps domain words like "год" or "россии" that may be the topic.
FUNCTION_WORDS = frozenset(
    """и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по
    только ее мне было вот от меня еще нет о из ему теперь когда даже ну вдруг ли если
    уже или ни быть был него до вас нибудь опять уж вам ведь там потом себя ничего ей
    может они тут где есть надо ней для мы тебя их чем была сам чтоб без будто чего раз
    тоже себе под будет ж тогда кто этот того потому этого какой совсем ним здесь этом
    один почти мой тем чтобы нее сейчас были куда зачем всех никогда можно при наконец
    два об другой хоть после над больше тот через эти нас про всего них какая много
    разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой
    им более всегда конечно всю между это также который которые которая которых однако
    является стал стала""".split()
)

# Verdict wording of the RU/EN fact-checking outlets, mapped to the five-point
# scale the reply uses. Order matters: the first match wins.
_VERDICT_MAP = [
    # Order matters: specific phrases before their substrings.
    ("в основном правда", "Скорее правда"),
    ("скорее правда", "Скорее правда"),
    ("полуправда", "Скорее правда"),
    ("half true", "Скорее правда"),
    ("частично", "Скорее правда"),
    ("скорее ложь", "Скорее ложь"),
    ("манипул", "Скорее ложь"),
    ("недостовер", "Ложь"),
    ("правда", "Правда"),
    ("true", "Правда"),
    ("ложь", "Ложь"),
    ("false", "Ложь"),
    ("фейк", "Ложь"),
]


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> set[str]:
    text = text.lower().replace("ё", "е")
    return {w for w in _WORD_RE.findall(text) if len(w) > 2 and w not in STOPWORDS}


def to_verdict(label: str) -> str:
    low = label.lower()
    for key, verdict in _VERDICT_MAP:
        if key in low:
            return verdict
    return ""


def http_get(url: str, *, accept: str = "text/html", max_bytes: int = 3_000_000) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read(max_bytes).decode("utf-8", "ignore")


def json_get(url: str):
    return json.loads(http_get(url, accept="application/vnd.github+json,application/json"))


# ── page text ────────────────────────────────────────────────────────────────


def page_text(raw: str) -> str:
    body = _SCRIPT_STYLE_RE.sub(" ", raw)
    body = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", body, flags=re.I)
    body = html.unescape(_TAG_RE.sub(" ", body))
    lines = [_WS_RE.sub(" ", line).strip() for line in body.split("\n")]
    return "\n".join(line for line in lines if line)


def extract_claimreview(raw: str) -> list[dict]:
    """Every schema.org ClaimReview block on the page, flattened to plain fields."""
    found = []
    for blob in re.findall(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', raw, flags=re.S
    ):
        try:
            data = json.loads(blob)
        except ValueError:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            if node.get("@type") == "ClaimReview":
                rating = node.get("reviewRating") or {}
                publisher = node.get("publisher") or node.get("author") or {}
                if isinstance(publisher, list):
                    publisher = publisher[0] if publisher else {}
                found.append(
                    {
                        "url": node.get("url") or "",
                        "claim": node.get("claimReviewed") or "",
                        "rating": rating.get("alternateName") or rating.get("ratingValue") or "",
                        "bestRating": rating.get("bestRating") or "",
                        "worstRating": rating.get("worstRating") or "",
                        "publisher": publisher.get("name") if isinstance(publisher, dict) else "",
                        "date": node.get("datePublished") or "",
                    }
                )
            stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
    return found


def lapsha_verdict(raw: str) -> str:
    m = re.search(r'class="claim-verdict__value"[^>]*>(.*?)<', raw, flags=re.S)
    return html.unescape(m.group(1)).strip() if m else ""


# ── sources ──────────────────────────────────────────────────────────────────


def _strip_tags(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", text)).strip()


def _lapsha_wpjson(query: str) -> list[dict]:
    """Lapsha Media posts matching *query* (WordPress REST search; handles
    multi-word queries the HTML `?s=` page treats as strict AND)."""
    url = LAPSHA_API + "?" + urllib.parse.urlencode({"search": query, "per_page": 5})
    posts = json.loads(http_get(url, accept="application/json"))
    out = []
    for post in posts:
        link = post.get("link") or ""
        title = _strip_tags((post.get("title") or {}).get("rendered", ""))
        excerpt = _strip_tags((post.get("excerpt") or {}).get("rendered", ""))
        out.append({"url": link, "title": title, "date": (post.get("date") or "")[:10], "excerpt": excerpt})
    return out


def _lapsha_html(query: str) -> list[dict]:
    """HTML `?s=` fallback: works only for single keywords."""
    raw = http_get(LAPSHA_SEARCH + "?" + urllib.parse.urlencode({"s": query}))
    cards = re.findall(
        r'<div class="post-card_content"><a href="([^"]+)">(.*?)</a><p>(.*?)</p>',
        raw,
        flags=re.S,
    )
    out = []
    for link, title, desc in cards:
        out.append({"url": link, "title": _strip_tags(title), "date": "", "excerpt": _strip_tags(desc)})
    return out


def lapsha_search(query: str) -> tuple[list[dict], str]:
    """Lapsha Media results for *query*, filtered to article types, ranked by overlap.

    The site search matches any single word, so a long claim returns hundreds of
    loosely related hits; token-overlap ranking keeps the on-topic ones at the top.
    """
    query = norm(query)
    try:
        posts = _lapsha_wpjson(query)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        posts = []
    if not posts:
        try:
            posts = _lapsha_html(query)
        except (urllib.error.URLError, TimeoutError, OSError):
            posts = []
    wanted = tokens(query)
    hits = []
    for post in posts:
        if not re.search(r"lapsha\.media/(" + "|".join(LAPSHA_ARTICLE_TYPES) + r")/", post["url"]):
            continue
        full = tokens(post["title"] + " " + post.get("excerpt", ""))
        overlap = len(wanted & full)
        if overlap:
            post["overlap"] = overlap
            hits.append(post)
    hits.sort(key=lambda h: -h["overlap"])
    return hits[:5]


def google_factcheck(query: str, language: str) -> tuple[list[dict], str]:
    key = os.environ.get("FACTCHECK_API_KEY", "").strip()
    if not key:
        return [], "FACTCHECK_API_KEY не задан: Google Fact Check Tools пропущен"
    url = GFC_API + "?" + urllib.parse.urlencode(
        {"query": query, "key": key, "languageCode": language, "pageSize": 5}
    )
    try:
        data = json_get(url)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8", "ignore")).get("error", {}).get("message", "")
        except ValueError:
            pass
        return [], f"Google Fact Check Tools: HTTP {exc.code} {detail}".strip()
    hits = []
    for claim in data.get("claims") or []:
        for review in claim.get("claimReview") or []:
            hits.append(
                {
                    "url": review.get("url") or "",
                    "title": claim.get("text") or review.get("title") or "",
                    "rating": to_verdict(review.get("textualRating") or "")
                    or (review.get("textualRating") or ""),
                    "publisher": (review.get("publisher") or {}).get("name") or "",
                    "date": review.get("reviewDate") or "",
                }
            )
    return hits, f"Google Fact Check Tools: {len(hits)} отзывов, язык {language}"


def catalog_hits(needles: list[str]) -> dict[str, list[str]]:
    """Matching catalog entry URLs per publisher; fetched from GitHub, verified by the agent."""
    out: dict[str, list[str]] = {}
    if not needles:
        return out
    for label, repo in CATALOGS:
        try:
            entries = json_get(f"{GITHUB_API}/repos/{repo}/contents/")
            files = [e["path"] for e in entries if e.get("type") == "file" and e["name"].endswith(".json")]
            hits: list[str] = []
            for path in files:
                blob = json_get(f"{GITHUB_API}/repos/{repo}/contents/{urllib.parse.quote(path)}")
                text = base64.b64decode(blob.get("content") or "").decode("utf-8", "ignore")
                low = text.lower()
                for needle in needles:
                    for m in re.finditer(re.escape(needle.lower()), low):
                        chunk = text[max(0, m.start() - 400) : m.end() + 400]
                        urls = re.findall(r'"(?:url|link|article_url)"\s*:\s*"(https?://[^"]+)"', chunk)
                        for u in urls:
                            if u not in hits:
                                hits.append(u)
            if hits:
                out[label] = hits[:5]
        except (urllib.error.URLError, ValueError, KeyError):
            continue
    return out


# ── commands ─────────────────────────────────────────────────────────────────


def search_queries(claim: str, needle: str) -> list[str]:
    """Lapsha search strings to try, most specific first.

    The site matches any word, so a long claim drowns in loosely related hits;
    shorter core phrases (minus function words) surface the topical article.
    """
    out = [norm(claim)]
    core = [w for w in _WORD_RE.findall(claim.lower().replace("ё", "е")) if w not in FUNCTION_WORDS]
    if len(core) > 8:
        out.append(" ".join(core[:8]))
    if len(core) > 4:
        out.append(" ".join(core[:4]))
    if needle:
        out.append(needle)
    out.append(" ".join(core[:2]))
    seen: list[str] = []
    for q in out:
        q = norm(q)
        if q and q not in seen:
            seen.append(q)
    return seen


def cmd_lookup(args) -> int:
    needle = (args.needle or "").strip()
    claim = norm(args.query)
    status = []
    result: dict = {"query": claim, "searched": []}
    tried: set[str] = set()
    lapsha: list[dict] = []
    for query in search_queries(claim, needle):
        result["searched"].append(query)
        try:
            for hit in lapsha_search(query):
                if hit["url"] not in tried:
                    tried.add(hit["url"])
                    lapsha.append(hit)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            status.append(f"Лапша Медиа ({query}): ошибка {exc}")
        if lapsha:
            break
    lapsha.sort(key=lambda h: -h.get("overlap", 0))
    result["lapsha"] = lapsha[:5]
    status.append(f"Лапша Медиа: {len(result['lapsha'])} совпадений")

    hits, note = google_factcheck(claim, args.language)
    result["google"] = hits
    status.append(note)

    needles = [n for n in (needle, " ".join(tokens(claim))) if n]
    catalogs = catalog_hits(needles)
    result["catalogs_unverified"] = catalogs
    status.append(
        "Каталоги (GitHub, ссылки НЕ проверены): "
        + (", ".join(f"{k}: {len(v)}" for k, v in catalogs.items()) if catalogs else "нет совпадений")
    )

    result["status"] = status
    print(json.dumps(result, ensure_ascii=False, indent=1))
    total = len(result["lapsha"]) + len(result["google"]) + sum(len(v) for v in catalogs.values())
    return 0 if total else 1


def cmd_page(args) -> int:
    raw = http_get(args.url)
    text = page_text(raw)
    record = {
        "url": args.url,
        "claimreview": extract_claimreview(raw),
        "lapsha_verdict": lapsha_verdict(raw),
        "text": text[: args.chars],
        "truncated": len(text) > args.chars,
    }
    print(json.dumps(record, ensure_ascii=False, indent=1))
    return 0


VERDICT_LABELS = {
    "Правда": "Правда",
    "TRUE": "Правда",
    "Скорее правда": "Скорее правда",
    "Полуправда": "Скорее правда",
    "Half true": "Скорее правда",
    "В основном правда": "Скорее правда",
    "Скорее ложь": "Скорее ложь",
    "Манипуляция": "Скорее ложь",
    "Ложь": "Ложь",
    "Фейк": "Ложь",
    "FALSE": "Ложь",
    "Недостоверная информация": "Ложь",
    "Заявление с ошибками": "",
    "": "",
}


def cmd_selftest() -> int:
    problems = 0
    for label, expected in VERDICT_LABELS.items():
        got = to_verdict(label)
        if got != expected:
            problems += 1
            print(f"VERDICT {label!r}: {got!r}, expected {expected!r}")
    verdict_html = (
        '<p class="claim-verdict claim-verdict--false">'
        '<span class="claim-verdict__label">Вердикт:</span> '
        "<strong class=\"claim-verdict__value\">Ложь</strong></p>"
    )
    got = lapsha_verdict(verdict_html)
    if got != "Ложь":
        problems += 1
        print(f"MARKUP: {got!r}, expected 'Ложь'")
    if lapsha_verdict("<p>nothing here</p>") != "":
        problems += 1
        print("MARKUP: verdict found where there is none")
    claim_html = (
        '<script type="application/ld+json">{"@context":"https://schema.org","@graph":['
        '{"@type":"NewsArticle","headline":"x"},'
        '{"@type":"ClaimReview","url":"https://lapsha.media/feiky/x/","claimReviewed":"Утверждение",'
        '"reviewRating":{"@type":"Rating","ratingValue":1,"bestRating":5,"worstRating":1,'
        '"alternateName":"Ложь"},"author":{"@type":"Organization","name":"Лапша Медиа"},'
        '"datePublished":"2026-12-08T14:07:10+03:00"}]}</script>'
    )
    reviews = extract_claimreview(claim_html)
    ok = (
        len(reviews) == 1
        and reviews[0]["claim"] == "Утверждение"
        and reviews[0]["rating"] == "Ложь"
        and reviews[0]["publisher"] == "Лапша Медиа"
    )
    if not ok:
        problems += 1
        print(f"CLAIMREVIEW: {reviews!r}")
    if tokens("Минздрав сократил 10% медработников-2026") != {"минздрав", "сократил", "медработников", "2026"}:
        problems += 1
        print(f"TOKENS: {tokens('Минздрав сократил 10% медработников-2026')!r}")
    sample = "  a   b \n c "
    if norm(sample) != "a b c":
        problems += 1
        print(f"NORM: {norm(sample)!r}")
    print("selftest:", "ok" if not problems else f"{problems} problem(s)")
    return 0 if not problems else 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--selftest", action="store_true", help="run offline parser/router checks")
    sub = parser.add_subparsers(dest="cmd")
    look = sub.add_parser("lookup", help="find published fact-checks of a claim")
    look.add_argument("query", help="claim or its key phrase, Russian")
    look.add_argument("--needle", default="", help="short site-search phrase for the GitHub catalogs")
    look.add_argument("--language", default="ru", help="Google Fact Check languageCode (default ru)")
    page = sub.add_parser("page", help="print a page's text and ClaimReview record")
    page.add_argument("url")
    page.add_argument("--chars", type=int, default=6000)
    args = parser.parse_args(argv)
    if args.selftest or args.cmd is None:
        return cmd_selftest()
    if args.cmd == "lookup":
        return cmd_lookup(args)
    return cmd_page(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
