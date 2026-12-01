#!/usr/bin/env python3
"""Mechanical meaning check between an original text and its rewrite (RU + EN).

The script compares what a plain-language rewrite must not lose or add:
literals (code blocks, code spans, URLs, paths, flags, identifiers, versions),
quantities (comparator, sign, number, unit), negations and their placement,
modality (obligation, recommendation, permission, prohibition, hedges),
conditions and exceptions, scope words and threshold direction.

Result: PASS, PASS WITH WARNINGS or FAIL. PASS means that nothing on these
lists changed. It does not prove that the rewrite says the same thing: read
both texts claim by claim after the script passes.

Exit codes: 0 PASS or PASS WITH WARNINGS (1 with --strict); 1 FAIL;
2 usage error or unreadable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

VERSION = "1.1.0"

FENCE_BLOCK = re.compile(r"^[ \t>]*(`{3,}|~{3,})[^\n]*\n(.*?)^[ \t>]*\1[ \t]*$", re.MULTILINE | re.DOTALL)
CODE_SPAN = re.compile(r"(`+)([^`\n]|[^`\n].*?[^`\n])\1")
URL = re.compile(r"https?://[^\s)>\]»\"']+")
# A path starts with /, ~/ or ./, or ends with a file extension: «имя/маска» and «ml-02/04» are prose.
PATH = re.compile(r"(?<![\w/.-])(?:~|\.{1,2})?/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*"
                  r"|(?<![\w/.-])[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*/[A-Za-z0-9_-]+\.[A-Za-z0-9]{1,6}\b")
FLAG = re.compile(r"(?<![\w-])--?[A-Za-z][\w-]*")
IDENT = re.compile(
    r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b"        # ENV_VAR
    r"|\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b"     # snake_case
    r"|\b[a-z]+(?:[A-Z][a-z0-9]+)+\b"         # camelCase
    r"|\b\w+\(\)")                            # call()
VERSION_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)+(?:[-+][\w.]+)?\b|\bv\d+(?:\.\d+)?\b")
LIST_MARKER = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+", re.MULTILINE)
TRAILING_PUNCT = ".,;:!?)»\"'"

UNITS: List[Tuple[str, str]] = [
    (r"°\s?C", "°C"), (r"°\s?F", "°F"), (r"%", "%"),
    (r"мс|ms", "ms"), (r"мкс|us|µs", "us"), (r"нс|ns", "ns"),
    (r"секунд[аы]?|сек|с|seconds?|secs?|s", "s"),
    (r"минут[аы]?|мин|minutes?|mins?|min", "min"),
    (r"час(?:а|ов)?|ч|hours?|hrs?|h", "h"),
    (r"дн(?:я|ей)|день|сут(?:ок|ки)?|days?", "d"),
    (r"[КМГТ]и?Б|[KMGT]i?B|B|Б|байт(?:а|ов)?|bytes?", None),
    (r"[кМГ]?Гц|[kMG]?Hz", None), (r"к?Вт|k?W", None), (r"мА|mA|А|A|В|V", None),
    (r"rps|rpm|qps|RPS|RPM|QPS", None),
]
UNIT_RE = "|".join("(?:%s)" % pattern for pattern, _ in UNITS)
QUANTITY = re.compile(
    r"(?<![\w.])(?P<cmp>[<>]=?|[≤≥=])?\s*(?P<sign>[-+−])?(?P<num>\d+(?:[.,]\d+)?)"
    r"(?:\s?(?P<unit>" + UNIT_RE + r")(?![\w]))?")
RU_NUMBER_WORDS = re.compile(
    r"\b(?:ноль|один|одна|одно|два|две|двух|двумя|три|тр[её]х|тремя|четыре|четыр[её]х|"
    r"пять|пяти|шесть|шести|семь|восемь|девять|десять|десяти|сто|тысяч\w*)\b")
EN_NUMBER_WORDS = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand)\b")

# Ordered: longer phrases first; each match is consumed before the next pattern.
THRESHOLDS: List[Tuple[str, str]] = [
    ("min", r"не менее|не меньше|как минимум|минимум|at least|no less than|no fewer than|minimum"),
    ("max", r"не более|не больше|не выше|не превышает|максимум|at most|no more than|up to|maximum"),
    ("gt", r"более|больше|свыше|превышает|more than|greater than|exceeds?"),
    ("lt", r"менее|меньше|less than|fewer than"),
]
CONDITIONS: List[Tuple[str, str]] = [
    ("only-if", r"только если|только когда|только после|only if|only when|only after"),
    ("exception", r"если не|кроме|за исключением|unless|except|other than"),
    ("until", r"пока не|до тех пор|пока|until|while"),
    ("condition", r"если|когда|в случае|при условии|if|when|in case|provided that|once"),
]
# Losing every marker of these classes flips when the action applies.
HARD_CONDITIONS = {"only-if", "exception"}

# Keep in sync with RU_HEDGES / RU_COLLOQUIAL_HEDGES in ptt_lint.py (tested).
HEDGE_PHRASES = (
    r"возможно|вероятно|по-видимому|видимо|скорее всего|похоже|кажется|как правило|обычно|"
    r"зачастую|почти всегда|практически всегда|вроде бы|по идее|иногда|в некоторых случаях|"
    r"может быть|мог|могла|могло|могли|может|могут|"
    r"may|might|could|possibly|probably|likely|perhaps|usually|typically|sometimes|"
    r"appears? to|seems? to")
MODALITY: List[Tuple[str, str]] = [
    ("prohibition", r"нельзя|запрещ\w*|не допускается|не разрешается|не следует|"
                    r"must not|mustn't|shall not|should not|forbidden|prohibited"),
    ("obligation", r"должен|должна|должно|должны|обязан\w*|необходимо|нужно|надо|требуется|обязательно|"
                   r"must|shall|required|requires?|have to|has to|need to|needs to"),
    ("recommendation", r"следует|рекомендуется|рекомендуем|желательно|should|recommended|ought to"),
    ("permission", r"можно|допускается|разрешается|разрешено|вправе|can|allowed|permitted|optional"),
    ("hedge", HEDGE_PHRASES),
]
MODALITY_NOTES = {
    "hedge": "An uncertain claim became a fact.",
    "obligation": "Check that an imperative now carries the requirement.",
    "recommendation": "Check that the strength is right. In ГОСТ 2.105 «следует» is an obligatory form.",
    "permission": "A permission may have become a command or disappeared.",
    "prohibition": "Check that a negated command still carries the ban.",
}
NEGATION = re.compile(
    r"\b(?:не|нет|ни|нельзя|никогда|никакой|никакие|ничего|запрещ\w*|"
    r"not|no|never|none|nor|cannot|without)\b|n't\b")
SCOPE = re.compile(
    r"\b(?:только|лишь|все|всех|каждый|каждого|любой|любого|всегда|никогда|"
    r"only|all|every|each|any|always|never)\b")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _consume(text: str, table: List[Tuple[str, str]]) -> Tuple[Counter, str]:
    """Count phrase classes in order; remove each match so shorter phrases do not recount it."""
    found: Counter = Counter()
    for name, pattern in table:
        regex = re.compile(r"\b(?:%s)\b" % pattern)
        found[name] += len(regex.findall(text))
        text = regex.sub(" ", text)
    return +found, text


def split_code(text: str) -> Tuple[Counter, str]:
    """Return exact code literals and the prose with code removed."""
    found: Counter = Counter()

    def block(match: re.Match) -> str:
        found["```%s```" % match.group(2)] += 1
        return "\n"

    prose = FENCE_BLOCK.sub(block, text)

    def span(match: re.Match) -> str:
        found["`%s`" % match.group(2)] += 1
        return " "

    prose = CODE_SPAN.sub(span, prose)
    return found, prose


def literals(text: str) -> Counter:
    found, prose = split_code(text)
    for match in URL.finditer(prose):
        found[match.group(0).rstrip(TRAILING_PUNCT)] += 1
    prose = URL.sub(" ", prose)
    for regex in (VERSION_RE, PATH, FLAG, IDENT):
        for match in regex.finditer(prose):
            token = match.group(0).rstrip(TRAILING_PUNCT)
            if token and not token.isdigit():
                found[token] += 1
        if regex is VERSION_RE:
            prose = VERSION_RE.sub(" ", prose)
    return found


def unit_key(raw: Optional[str]) -> str:
    if not raw:
        return ""
    for pattern, canonical in UNITS:
        if re.fullmatch(pattern, raw):
            return canonical or raw.replace(" ", "")
    return raw


def quantities(prose: str) -> Counter:
    plain = VERSION_RE.sub(" ", prose)
    found: Counter = Counter()
    for match in QUANTITY.finditer(plain):
        sign = (match.group("sign") or "").replace("−", "-").replace("+", "")
        cmp = (match.group("cmp") or "").replace("≤", "<=").replace("≥", ">=")
        number = match.group("num").replace(",", ".")
        found["%s%s%s%s" % (cmp, sign, number, unit_key(match.group("unit")))] += 1
    return found


def prose_view(text: str) -> str:
    _, prose = split_code(text)
    # List numbering is structure, not a fact: «1. Остановите сервис».
    prose = URL.sub(" ", LIST_MARKER.sub("", prose))
    return re.sub(r"\s+", " ", prose.replace("ё", "е").replace("Ё", "Е").replace("’", "'")).strip()


def compare(original: str, rewrite: str) -> Tuple[List[dict], List[str]]:
    issues: List[dict] = []
    notes: List[str] = []

    def add(severity: str, check: str, message: str) -> None:
        issues.append({"severity": severity, "check": check, "message": message})

    lit_a, lit_b = literals(original), literals(rewrite)
    for item in sorted(lit_a - lit_b):
        add("error", "literal", "Literal lost or changed: %s" % item)
    for item in sorted(lit_b - lit_a):
        add("warning", "literal", "New literal not in the source: %s" % item)

    a, b = prose_view(original), prose_view(rewrite)
    low_a, low_b = a.lower(), b.lower()

    qty_a, qty_b = quantities(a), quantities(b)
    for item in sorted(qty_a - qty_b):
        add("error", "quantity", "Quantity lost or changed: %s" % item)
    spelled = RU_NUMBER_WORDS.search(low_a) or EN_NUMBER_WORDS.search(low_a)
    for item in sorted(qty_b - qty_a):
        hint = " The source spells some numbers as words: check the conversion." if spelled else ""
        add("warning", "quantity", "New quantity not in the source: %s.%s" % (item, hint))

    thr_a, rest_a = _consume(low_a, THRESHOLDS)
    thr_b, rest_b = _consume(low_b, THRESHOLDS)
    for name in sorted(thr_a - thr_b):
        add("error", "threshold", "Threshold direction lost: %s (%d → %d)." % (name, thr_a[name], thr_b[name]))
    for name in sorted(thr_b - thr_a):
        add("warning", "threshold", "New threshold direction: %s." % name)

    # Negations inside threshold phrases («не менее») are not bans.
    neg_a, neg_b = len(NEGATION.findall(rest_a)), len(NEGATION.findall(rest_b))
    if neg_b < neg_a:
        add("error", "negation", "Negations dropped from %d to %d. Check that no ban or exception flipped." % (neg_a, neg_b))
    elif neg_b > neg_a:
        add("warning", "negation", "Negations grew from %d to %d. Check that the rewrite added no ban." % (neg_a, neg_b))
    sent_a = [s for s in SENTENCE_SPLIT.split(rest_a) if s.strip()]
    sent_b = [s for s in SENTENCE_SPLIT.split(rest_b) if s.strip()]
    if len(sent_a) == len(sent_b):
        per_a = [len(NEGATION.findall(s)) for s in sent_a]
        per_b = [len(NEGATION.findall(s)) for s in sent_b]
        if neg_a == neg_b and per_a != per_b:
            add("error", "negation", "A negation moved to another sentence. Check which action is banned.")
    else:
        notes.append("Sentence counts differ (%d → %d): negation placement was not compared." % (len(sent_a), len(sent_b)))

    mod_a, _ = _consume(rest_a, MODALITY)
    mod_b, _ = _consume(rest_b, MODALITY)
    for name, _ in MODALITY:
        ca, cb = mod_a[name], mod_b[name]
        if ca and not cb:
            add("error" if name == "hedge" else "warning", "modality",
                "All %s markers removed (%d → 0). %s" % (name, ca, MODALITY_NOTES[name]))
        elif cb and not ca:
            add("warning", "modality", "New %s markers (0 → %d). The source did not state this strength." % (name, cb))
        elif ca != cb:
            add("warning", "modality", "%s markers changed from %d to %d." % (name.capitalize(), ca, cb))

    cond_a, _ = _consume(rest_a, CONDITIONS)
    cond_b, _ = _consume(rest_b, CONDITIONS)
    for name, _ in CONDITIONS:
        ca, cb = cond_a[name], cond_b[name]
        if ca and not cb:
            add("error" if name in HARD_CONDITIONS else "warning", "condition",
                "All %s markers removed (%d → 0). Check when the action applies." % (name, ca))
        elif cb and not ca:
            add("warning", "condition", "New %s markers (0 → %d). The source did not state this condition." % (name, cb))
        elif cb < ca:
            add("warning", "condition", "%s markers dropped from %d to %d." % (name.capitalize(), ca, cb))

    scope_a = Counter(SCOPE.findall(rest_a))
    scope_b = Counter(SCOPE.findall(rest_b))
    for word in sorted(scope_a - scope_b):
        add("warning", "scope", "Scope word lost: «%s»." % word)
    for word in sorted(scope_b - scope_a):
        add("warning", "scope", "New scope word: «%s»." % word)
    return issues, notes


def verdict(issues: List[dict]) -> str:
    if any(i["severity"] == "error" for i in issues):
        return "FAIL"
    if issues:
        return "PASS WITH WARNINGS"
    return "PASS"


def read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ptt_fidelity.py",
        description="Compare an original text with its rewrite: literals, quantities, negations, "
                    "modality, conditions, scope and thresholds (Russian and English).")
    parser.add_argument("original", help="original text file ('-' for stdin)")
    parser.add_argument("rewrite", help="rewritten text file ('-' for stdin)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    parser.add_argument("--version", action="version", version="ptt_fidelity %s" % VERSION)
    args = parser.parse_args(argv)
    if args.original == "-" and args.rewrite == "-":
        parser.error("only one input can be '-'")
    try:
        original, rewrite = read(args.original), read(args.rewrite)
    except (OSError, UnicodeDecodeError) as error:
        print("cannot read input: %s" % error, file=sys.stderr)
        return 2

    issues, notes = compare(original, rewrite)
    result = verdict(issues)
    if args.json:
        print(json.dumps({"result": result, "issues": issues, "notes": notes}, ensure_ascii=False, indent=2))
    else:
        for issue in issues:
            print("%-7s %-9s %s" % (issue["severity"], issue["check"], issue["message"]))
        for note in notes:
            print("note    %s" % note)
        print(result)
        print("PASS means nothing on the checked lists changed. Compare the claims yourself.")
    if result == "FAIL":
        return 1
    if args.strict and issues:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
