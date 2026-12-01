#!/usr/bin/env python3
"""Adaptive linter for plain technical text in Russian and English.

Each line goes to the engine for its language, then a genre policy sets the
severity of every finding:

- Russian: vendor/utr_lint.py, the УТР rules of ГОСТ Р 58049-2017 §8.2
  (MIT, github.com/loadkpi/simplified-technical-russian-skill).
- English: vendor/ste_lint.py, the structural ASD-STE100 rules
  (MIT, github.com/danyuchn/asd-ste100-skill).
- Optional pymorphy3 confirms parts of speech for Russian and drops false
  positives. Without it the linter runs on the vendor heuristics alone.

Findings are hints. A clean run does not prove that the text is unambiguous,
and it says nothing about whether a rewrite kept the meaning: use
ptt_fidelity.py for that.

Exit codes: 0 pass; 1 findings at or above --fail-on exceed --baseline;
2 usage error or unreadable input.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unittest
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))

import ste_lint  # noqa: E402
import utr_lint  # noqa: E402

VERSION = "1.0.0"
SEVERITY_ORDER = {"info": 0, "warning": 1, "error": 2}

CYRILLIC = re.compile(r"[а-яёА-ЯЁ]")
LATIN = re.compile(r"[A-Za-z]")
LANG_NOISE = re.compile(r"`[^`]*`|https?://\S+|<[^>]+>")
# Fence lines, also inside blockquotes («> ```»).
FENCE = re.compile(r"^\s*(?:>\s*)*(`{3,}|~{3,})")
CODE_SPAN = re.compile(r"(`+)[^`\n]*?\1")
# Indent, blockquote and list marker stay with the line in both language views.
LINE_PREFIX = re.compile(r"^\s*(?:>\s*)*(?:(?:[-*+]|\d+[.)])\s+)?")
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
TABLE_SEPARATOR = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$")
SENTENCE_GAP = re.compile(r"(?<=[.!?…])(?=\s)")
DESCRIPTION = re.compile(r"^(\s*description:\s*[\"']?)(.*?)([\"']?\s*)$")
LETTER = re.compile(r"[^\W\d_]")
RU_WORD = re.compile(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?")
KOTOR = re.compile(r"\bкотор[а-яё]*", re.IGNORECASE)
# Weak verb in any form + verbal noun: «выполняет проверку», «осуществить подключение».
# The vendor rule matches only the infinitive. «провести линию» stays clean.
# The noun must name an action from this list: «проводит нитку» stays clean.
ACTION_NOUN = (
    r"провер|подключ|отключ|загруз|выгруз|тестирован|настро|отправ|удален|создан|изменен|"
    r"обновлен|анализ|синхронизац|регистрац|сохранен|обработ|формирован|установ|останов|"
    r"восстановлен|перезапуск|запуск|очист|оптимизац|валидац|верификац|миграц|интеграц|"
    r"маршрутизац|архивац|сборк|разв[её]ртыван|публикац|корректировк|замен|монтаж|демонтаж|"
    r"диагностик|копирован|перенос|переход|подготовк|согласован|контрол|расч[её]т|оценк|"
    r"измерен|резервн\w*\s+копирован"
)
NOMINALIZATION = re.compile(
    r"\b(?:выполн|осуществ|произв[её]?д|произвест|провод|провед|провест|соверш)[а-яё]*\s+"
    r"(?:[а-яё]+(?:ую|ое|ый|ые|ой|ий)\s+)?"
    r"(?:" + ACTION_NOUN + r")[а-яё]*\b",
    re.IGNORECASE,
)
# A directive counts only inside a comment, never inside code or prose about it.
_DIRECTIVE = r"(?:<!--|#|//|/\*|--)\s*(?:ptt|utr|ste)-lint:\s*"
SUPPRESS_FILE = re.compile(_DIRECTIVE + r"disable-file")
SUPPRESS_NEXT = re.compile(_DIRECTIVE + r"disable-next-line")
SUPPRESS_LINE = re.compile(_DIRECTIVE + r"disable\b(?!-)")

# Hedges carry the author's confidence. The vendor УТР linter asks to replace
# them with a fact; this skill never does, because that changes the claim.
RU_HEDGES = {"как правило", "обычно", "зачастую", "похоже", "кажется",
             "почти всегда", "практически всегда"}
RU_COLLOQUIAL_HEDGES = {"вроде бы", "по идее"}
FUNCTION_POS = {"PREP", "CONJ", "PRCL", "NPRO", "ADVB", "INTJ", "PRED", "NUMR", "COMP"}
# «как отключите», «если найдёте»: a verb right after these words is a subordinate
# clause in the future tense, not a second command.
# Reflexive verbs that are not passive: the subject acts on itself or nothing.
MIDDLE_VOICE = {
    "начинается", "начинаются", "заканчивается", "заканчиваются", "кончается",
    "появляется", "появляются", "становится", "становятся", "остаётся", "остается",
    "останется", "остаются", "ругается", "ломается", "ломаются", "меняется", "меняются",
    "относится", "относятся", "получается", "оказывается", "является", "являются",
    "требуется", "требуются", "поднимается", "опускается", "двигается", "движется",
    "разъезжаются", "совпадается", "сохраняется", "держится", "стремится", "пытается",
}
CHUNK_BREAK = re.compile(r"[,;:()«»\"“”—–]|\s-\s|\*\*")
# A sentence is an instruction when it has a command: an imperative or an infinitive at the start.
# Vendor pattern plus reflexive plurals: «убедитесь», «вернитесь».
IMPERATIVE_PL = re.compile(r"[а-яё]{3,}(?:йте|ите|ьте)(?:сь)?", re.IGNORECASE)
QUOTED = re.compile(r"«([^»]{1,80})»|\"([^\"]{1,80})\"|“([^”]{1,80})”")
INFINITIVE_START = re.compile(r"^\W*[а-яё]+(?:ть|ться|ти|тись|чь)\b", re.IGNORECASE)
SUBORDINATE = {"как", "когда", "если", "пока", "чтобы", "вы", "что", "который", "которые"}
HEDGE_NOTE = "Hedges are kept: no finding asks to remove uncertainty."


@dataclass(frozen=True)
class Genre:
    name: str
    strict: bool
    ru_mode: str
    max_words_ru: int
    max_words_en: int
    summary: str


GENRES: Dict[str, Genre] = {
    "procedure": Genre("procedure", True, "docs", 20, 20,
                       "steps, runbooks, install and safety instructions"),
    "agent": Genre("agent", True, "docs", 20, 25,
                   "tool descriptions, system prompts, agent messages, error messages"),
    "docs": Genre("docs", False, "docs", 20, 25,
                  "README, guides, explanations, PR descriptions"),
    "report": Genre("report", False, "report", 20, 25,
                    "status reports, changelogs, MR descriptions"),
    "chat": Genre("chat", False, "chat", 25, 25, "chat replies"),
    "code": Genre("code", False, "code", 20, 25, "comments in source files"),
}

# Flavored genres keep the structure rules and relax the lexical ones.
FLAVORED = {
    ("ru", "STR001"): "warning",
    ("ru", "PTT-RU-SEMI"): "warning",
    ("ru", "STR012"): "info",
    ("ru", "STR030"): "warning",
    ("ru", "STR041"): "info",
    ("ru", "STR043"): "info",
    ("ru", "STR051"): "info",
    ("en", "long-sentence"): "warning",
    ("en", "synonym-rotation"): "warning",
    ("en", "marketing-adjective"): "warning",
    ("en", "phrasal-verb"): "warning",
    ("en", "nominalization"): "warning",
}
# Status text often needs "has completed": current relevance is the point.
REPORT = {("en", "present-perfect"): "info"}
CHAT_DROP = {"STR003"}

EN_SEVERITY = {"advisory-free": "error", "advisory": "warning"}
# Marketing words and synonym rotation are style checks of asd-ste100-skill, not STE rules.
EN_SOURCE = {"marketing-adjective": "style check (asd-ste100-skill)",
             "synonym-rotation": "STE one-word-one-meaning, per-file approximation"}
OWN_RULES = [
    ("PTT-RU-KOTOR", "warning", "ru", "GOST R 58049-2017 8.2.3.14",
     "Two or more «который» clauses in one sentence"),
    ("PTT-RU-SEMI", "error", "ru", "GOST R 58049-2017 8.2.3.14",
     "Semicolon in a Russian sentence (project rule, as STE 8.1)"),
    ("PTT-RU-NOMIN", "warning", "ru", "GOST R 58049-2017 8.2.3.10",
     "Weak verb in any tense + verbal noun («выполняет проверку»)"),
]


@dataclass
class Finding:
    path: str
    line: int
    col: int
    lang: str
    rule: str
    severity: str
    source: str
    message: str
    fragment: str = ""


class Morph:
    """Thin cache over pymorphy3. Only used to confirm vendor findings."""

    def __init__(self, analyzer):
        self._analyzer = analyzer
        self._cache: Dict[str, list] = {}

    def parses(self, word: str) -> list:
        key = word.lower()
        found = self._cache.get(key)
        if found is None:
            found = self._analyzer.parse(key)
            self._cache[key] = found
        return found

    def pos(self, word: str) -> Optional[str]:
        return self.parses(word)[0].tag.POS

    def any_imperative(self, word: str, number: str) -> bool:
        # «Удали» parses best as a noun («у дали») and «остановите» as future
        # indicative, so a command needs any parse, not only the best one.
        # «При» also has an imperative parse («переть»): skip function words.
        parses = self.parses(word)
        if parses[0].tag.POS in FUNCTION_POS:
            return False
        return any(p.tag.mood == "impr" and p.tag.number == number for p in parses)

    def noun_runs(self, sentence: str) -> List[str]:
        """Runs of 3+ nouns that no punctuation mark interrupts."""
        runs = []
        for chunk in CHUNK_BREAK.split(sentence):
            run: List[str] = []
            for word in RU_WORD.findall(chunk) + [""]:
                if word and self.pos(word) == "NOUN":
                    run.append(word)
                    continue
                if len(run) >= 3:
                    runs.append(" ".join(run))
                run = []
        return runs

    def reflexive_passive(self, word: str) -> bool:
        """«удаляется» can be passive; «заканчивается», «становится» cannot."""
        low = word.lower()
        if low in MIDDLE_VOICE:
            return False
        base = re.sub(r"(?:ся|сь)$", "", low)
        tag = self.parses(base)[0].tag
        return tag.POS == "VERB" and tag.transitivity == "tran"


def load_morph(choice: str) -> Tuple[Optional[Morph], str]:
    if choice == "off":
        return None, "off"
    try:
        import pymorphy3  # type: ignore
    except ImportError:
        if choice == "on":
            raise RuntimeError("pymorphy3 is not installed: pip install pymorphy3 pymorphy3-dicts-ru")
        return None, "off (pymorphy3 not installed)"
    return Morph(pymorphy3.MorphAnalyzer()), "on"


class RuLinter(utr_lint.Linter):
    """Vendor УТР linter plus hedge protection, «который» chains and morphology."""

    def __init__(self, *, morph: Optional[Morph], **kwargs):
        super().__init__(**kwargs)
        self.morph = morph

    def check_sentence(self, out, path, line, sentence):
        start = len(out)
        super().check_sentence(out, path, line, sentence)
        if not CYRILLIC.search(sentence):
            return
        kept = [f for f in out[start:] if self._keep(f, sentence)]
        del out[start:]
        out.extend(kept)
        if ";" in sentence and not any(f.rule == "STR050" for f in kept):
            self.add(out, path, line, "PTT-RU-SEMI", "error", "8.2.3.14",
                     "Точка с запятой. Разделите предложение на простые.", ";")
        if len(KOTOR.findall(sentence)) >= 2:
            self.add(out, path, line, "PTT-RU-KOTOR", "warning", "8.2.3.14",
                     "Несколько придаточных с «который». Разбейте предложение.",
                     utr_lint.shorten(sentence))
        if not any(f.rule == "STR042" for f in kept):
            match = NOMINALIZATION.search(sentence)
            if match:
                self.add(out, path, line, "PTT-RU-NOMIN", "warning", "8.2.3.10",
                         "«%s»: канцелярская связка. Замените одним глаголом." % match.group(0),
                         match.group(0))
        if self.morph and not any(f.rule == "STR030" for f in kept):
            words = RU_WORD.findall(sentence)
            if words and self.morph.any_imperative(words[0], "sing"):
                self.add(out, path, line, "STR030", "error", "8.2.3.9",
                         "Повелительное наклонение единственного числа: «%s». "
                         "Примените множественное число." % words[0], words[0])

    def _commands(self, sentence: str) -> List[str]:
        words = RU_WORD.findall(sentence)
        out = []
        for index, word in enumerate(words):
            if self.morph is not None:
                is_command = self.morph.any_imperative(word, "plur")
            else:
                is_command = bool(IMPERATIVE_PL.fullmatch(word.lower())) and \
                    word.lower() not in utr_lint.IMPERATIVE_PL_STOP
            previous = {w.lower() for w in words[max(0, index - 2):index]}
            if is_command and not previous & SUBORDINATE:
                out.append(word)
        return out

    def _is_instruction(self, sentence: str) -> bool:
        if INFINITIVE_START.match(sentence) or self._commands(sentence):
            return True
        words = RU_WORD.findall(sentence)
        if not words:
            return False
        if self.morph is not None:
            return self.morph.any_imperative(words[0], "sing")
        return words[0].lower() in utr_lint.IMPERATIVE_SG

    def _keep(self, finding, sentence: str) -> bool:
        if not self._scope(finding, sentence):
            return False
        return self._confirm(finding, sentence)

    def _scope(self, finding, sentence: str) -> bool:
        """Apply the scope of the ГОСТ clause before morphology checks."""
        fragment = finding.fragment.strip()
        if fragment and " " not in fragment and any(
                fragment in "".join(groups) for groups in QUOTED.findall(sentence)):
            # A quoted word is a label or a citation: «Открыт» is a Jira status.
            return False
        if finding.rule == "STR012" and finding.severity == "warning" and not self._is_instruction(sentence):
            # 8.2.3.13 is about instructions. In a description the passive is advice.
            finding.severity = "info"
        if finding.rule == "STR010" and finding.severity == "warning":
            # 8.2.3.11 targets participial phrases. A participle set off by a comma
            # starts one; a lone participle before its noun is an adjective in use.
            start = sentence.lower().find(finding.fragment.lower())
            if start < 0 or not sentence[:start].rstrip().endswith(","):
                finding.severity = "info"
        return True

    def _confirm(self, finding, sentence: str) -> bool:
        fragment = finding.fragment.lower()
        if finding.rule == "STR043":
            if fragment in RU_HEDGES:
                return False
            if fragment in RU_COLLOQUIAL_HEDGES:
                finding.message = ("«%s» — разговорный оборот. Если это хедж, замените по смыслу: "
                                   "«вероятно», «возможно»; если «по замыслу» — «по проекту». "
                                   "Не убирайте неопределённость." % finding.fragment)
        if finding.rule == "STR031" and self.morph is None:
            return len(self._commands(sentence)) >= 2
        morph = self.morph
        if morph is None or not fragment:
            return True
        single = " " not in fragment.strip()
        if finding.rule == "STR010" and single:
            return morph.pos(fragment) in ("PRTF", "PRTS")
        if finding.rule == "STR011" and single:
            return morph.pos(fragment) == "GRND"
        if finding.rule == "STR012" and single:
            if fragment.endswith(("ся", "сь")):
                return morph.reflexive_passive(fragment)
            return morph.pos(fragment) == "PRTS"
        if finding.rule == "STR020":
            runs = morph.noun_runs(sentence)
            if not runs:
                return False
            finding.fragment = runs[0]
            finding.message = ("Цепочка существительных: «%s». Примените глагол или сокращение."
                               % runs[0])
            return True
        if finding.rule == "STR030":
            return morph.any_imperative(fragment, "sing")
        if finding.rule == "STR031":
            return len(self._commands(sentence)) >= 2
        return True


def detect_line(line: str) -> Optional[str]:
    """Return 'ru', 'en' or None. A line is Russian when at least a third of its letters are Cyrillic."""
    text = LANG_NOISE.sub(" ", line)
    cyr = len(CYRILLIC.findall(text))
    lat = len(LATIN.findall(text))
    if not cyr and not lat:
        return None
    return "ru" if cyr * 2 >= lat else "en"


def split_segments(text: str) -> List[str]:
    """Split text into sentences at «. » gaps outside code spans. The parts join back to text."""
    spans = [m.span() for m in CODE_SPAN.finditer(text)]
    cuts = [m.start() for m in SENTENCE_GAP.finditer(text)
            if not any(start < m.start() < end for start, end in spans)]
    parts, last = [], 0
    for cut in cuts:
        parts.append(text[last:cut])
        last = cut
    parts.append(text[last:])
    return [part for part in parts if part]


def route_text(text: str, forced: Optional[str] = None) -> Tuple[str, str]:
    """Return (Russian part, English part) of text, sentence by sentence."""
    ru, en = [], []
    for part in split_segments(text):
        lang = (forced if LETTER.search(part) else None) if forced else detect_line(part)
        if lang in (None, "ru"):
            ru.append(part)
        if lang in (None, "en"):
            en.append(part)
    ru_text, en_text = "".join(ru).rstrip(), "".join(en).rstrip()
    return (ru_text if ru_text.strip() else ""), (en_text if en_text.strip() else "")


def table_cells(line: str) -> List[str]:
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") else body
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", body)]


def front_matter_end(lines: List[str]) -> int:
    """Return the index of the closing front-matter line, or -1."""
    if not lines or lines[0].strip() != "---":
        return -1
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            return index
    return -1


def language_views(lines: List[str], forced: Optional[str] = None) -> Tuple[List[str], List[str]]:
    """Build one Russian and one English view with the original line numbers.

    Each sentence goes to the engine of its script. Code fences (also in
    blockquotes) are blanked for the Russian engine and kept for the English
    one, which parses them itself. Table rows become one prose item per row
    for the Russian engine. The front-matter description is prose for both.
    """
    ru: List[str] = []
    en: List[str] = []
    fm_end = front_matter_end(lines)
    fence: Optional[str] = None
    for index, line in enumerate(lines):
        if fm_end > 0 and index <= fm_end:
            match = DESCRIPTION.match(line)
            if match and index > 0:
                ru_text, en_text = route_text(match.group(2), forced)
                ru.append(ru_text)
                en.append(match.group(1) + en_text + match.group(3) if en_text else match.group(1) + '""')
            else:
                ru.append("")
                en.append(line)
            continue
        fence_match = FENCE.match(line)
        if fence is not None or fence_match:
            if fence is None:
                fence = fence_match.group(1)[0] * len(fence_match.group(1))
            elif fence_match and fence_match.group(1).startswith(fence):
                fence = None
            ru.append("")
            en.append(line)
            continue
        if TABLE_ROW.match(line):
            if TABLE_SEPARATOR.match(line):
                ru.append("")
                en.append(line)
                continue
            routed = [route_text(cell, forced) for cell in table_cells(line)]
            ru_cells = [r for r, _ in routed]
            en_cells = [e for _, e in routed]
            texts = [c if c.endswith((".", "!", "?", "»", "…")) else c + "." for c in ru_cells if c]
            ru.append("- " + " ".join(texts) if texts else "")
            en.append("| " + " | ".join(en_cells) + " |")
            continue
        prefix = LINE_PREFIX.match(line).group(0)
        ru_text, en_text = route_text(line[len(prefix):], forced)
        ru.append(prefix + ru_text if ru_text else "")
        en.append(prefix + en_text if en_text else "")
    return ru, en


def guess_genre(path: str) -> str:
    if path == "-":
        return "agent"
    name = os.path.basename(path).lower()
    ext = os.path.splitext(name)[1]
    if ext in utr_lint.SOURCE_EXT:
        return "code"
    if re.search(r"changelog|release|news|status|report", name):
        return "report"
    if re.search(r"runbook|procedure|install|howto|setup|upgrade|rollback", name):
        return "procedure"
    if re.search(r"^(agents|claude|skill|gemini)\.md$|prompt|system|tool", name):
        return "agent"
    return "docs"


def suppressed(lines: List[str]) -> Optional[Set[int]]:
    """Return suppressed line numbers, or None when the file is skipped.

    Directives inside code fences and code spans are examples, not directives.
    """
    skip: Set[int] = set()
    fence: Optional[str] = None
    for number, line in enumerate(lines, start=1):
        fence_match = FENCE.match(line)
        if fence is not None or fence_match:
            if fence is None:
                fence = fence_match.group(1)
            elif fence_match and fence_match.group(1).startswith(fence):
                fence = None
            continue
        text = CODE_SPAN.sub(" ", line)
        if number <= 30 and SUPPRESS_FILE.search(text):
            return None
        if SUPPRESS_NEXT.search(text):
            skip.add(number + 1)
        elif SUPPRESS_LINE.search(text):
            skip.add(number)
    return skip


def prose_view(path: str, lines: List[str], full_text: bool) -> Tuple[List[str], bool]:
    """Return lines to lint. For source files only comment text stays in place."""
    ext = os.path.splitext(path)[1].lower() if path != "-" else ""
    if full_text or ext not in utr_lint.SOURCE_EXT:
        return lines, False
    view = [""] * len(lines)
    for number, text in utr_lint.extract_comments(lines, ext):
        view[number - 1] = text
    return view, True


def run_ru(path: str, lines: List[str], genre: Genre, morph: Optional[Morph],
           glossary, comments_only: bool) -> Tuple[List[Finding], int]:
    linter = RuLinter(morph=morph, mode=genre.ru_mode, max_words=genre.max_words_ru,
                      max_sentences=6, glossary=glossary)
    if comments_only:
        units = [(i + 1, text, True) for i, text in enumerate(lines) if text.strip()]
        raw = linter.check_document(path, units, break_lines=True)
    else:
        units = utr_lint.prepare_markdown(lines)
        raw = linter.check_document(path, units)
    words = sum(len(RU_WORD.findall(text)) for _, text, prose in units if prose)
    findings = []
    for f in utr_lint.dedupe(raw):
        source = ("plain-tech-text, GOST R 58049-2017 %s" % f.clause if f.rule.startswith("PTT-")
                  else "GOST R 58049-2017 %s" % f.clause)
        findings.append(Finding(path, f.line, 1, "ru", f.rule, f.severity, source, f.message, f.fragment))
    return findings, words


def run_en(path: str, lines: List[str], genre: Genre) -> Tuple[List[Finding], int]:
    text = "\n".join(lines)
    if not LATIN.search(text):
        return [], 0
    saved = ste_lint.MAX_WORDS
    ste_lint.MAX_WORDS = genre.max_words_en
    try:
        raw, words = ste_lint.lint(text, filename=path)
    finally:
        ste_lint.MAX_WORDS = saved
    findings = [Finding(path, f["line"], f["col"], "en", f["rule"],
                        EN_SEVERITY.get(f["level"], "warning"),
                        EN_SOURCE.get(f["rule"], "ASD-STE100 structural rules"),
                        f["message"], f.get("match", ""))
                for f in raw]
    return findings, words


def apply_policy(findings: List[Finding], genre: Genre) -> List[Finding]:
    out = []
    for f in findings:
        key = (f.lang, f.rule)
        if genre.name == "chat" and f.rule in CHAT_DROP:
            continue
        target = None
        if not genre.strict and key in FLAVORED:
            target = FLAVORED[key]
        if genre.name == "report" and key in REPORT:
            target = REPORT[key]
        if target and SEVERITY_ORDER[target] < SEVERITY_ORDER[f.severity]:
            f.severity = target
        out.append(f)
    return out


def lint_text(text: str, path: str = "-", genre: str = "auto", lang: str = "auto",
              morph: Optional[Morph] = None, glossary=None,
              full_text: bool = False) -> Tuple[List[Finding], Dict[str, int], str, bool]:
    """Lint one text. Return findings, word counts, genre name and a skipped flag."""
    lines = text.splitlines()
    chosen = GENRES[guess_genre(path) if genre == "auto" else genre]
    skip = suppressed(lines)
    if skip is None:
        return [], {"ru": 0, "en": 0}, chosen.name, True
    view, comments_only = prose_view(path, lines, full_text)
    ru_lines, en_lines = language_views(view, None if lang == "auto" else lang)
    if lang == "ru":
        en_lines = []
    elif lang == "en":
        ru_lines = []
    findings: List[Finding] = []
    words = {"ru": 0, "en": 0}
    if ru_lines:
        found, words["ru"] = run_ru(path, ru_lines, chosen, morph, glossary, comments_only)
        findings += found
    if en_lines:
        found, words["en"] = run_en(path, en_lines, chosen)
        findings += found
    findings = [f for f in apply_policy(findings, chosen) if f.line not in skip]
    findings.sort(key=lambda f: (f.line, f.col, -SEVERITY_ORDER[f.severity], f.rule))
    return findings, words, chosen.name, False


def list_rules() -> str:
    rows = ["Russian (GOST R 58049-2017 §8.2, vendor utr_lint):"]
    for rule, severity, clause, title in utr_lint.RULES:
        rows.append("  %-13s %-8s %-9s %s" % (rule, severity, clause, title))
    for rule, severity, _, source, title in OWN_RULES:
        rows.append("  %-13s %-8s %-9s %s (%s)" % (rule, severity, source.split()[-1], title, source))
    rows.append("")
    rows.append("English (ASD-STE100 structural rules, vendor ste_lint):")
    for rule_id, level, _, message in ste_lint.RULES:
        rows.append("  %-20s %-8s %s" % (rule_id, EN_SEVERITY[level], message))
    rows.append("  %-20s %-8s %s" % ("long-sentence", "error", "Sentence over the genre cap (20 procedure, 25 other)"))
    rows.append("  %-20s %-8s %s" % ("synonym-rotation", "error", "Several verbs for one action in one file"))
    rows.append("  %-20s %-8s %s" % ("dangling-conjunction", "error", "List item ends with and/or"))
    rows.append("")
    rows.append("Genres:")
    for genre in GENRES.values():
        rows.append("  %-10s %-9s RU<=%d EN<=%d words  %s" % (
            genre.name, "strict" if genre.strict else "flavored",
            genre.max_words_ru, genre.max_words_en, genre.summary))
    rows.append("")
    rows.append(HEDGE_NOTE)
    return "\n".join(rows)


def report_text(findings: List[Finding], files: List[dict], morph_state: str,
                counts: Counter, total_words: int) -> str:
    rows = []
    for f in findings:
        rows.append("%s:%d:%d %s %s %s [%s] %s" % (f.path, f.line, f.col, f.severity, f.lang,
                                                   f.rule, f.source, f.message))
        if f.fragment and f.fragment not in f.message:
            rows.append("    → %s" % utr_lint.shorten(f.fragment))
    rate = round(len(findings) * 100 / total_words, 1) if total_words else 0.0
    genres = Counter(item["genre"] for item in files)
    words_ru = sum(item["words"]["ru"] for item in files)
    words_en = sum(item["words"]["en"] for item in files)
    if rows:
        rows.append("")
    rows.append("Summary: %d error, %d warning, %d info | words ru=%d en=%d | %.1f per 100 words | "
                "genre %s | morph %s" % (counts["error"], counts["warning"], counts["info"],
                                         words_ru, words_en, rate,
                                         ", ".join("%s×%d" % kv for kv in sorted(genres.items())) or "-",
                                         morph_state))
    skipped = [item["path"] for item in files if item["skipped"]]
    if skipped:
        rows.append("Skipped by a disable-file directive: %s" % ", ".join(skipped))
    rows.append(HEDGE_NOTE)
    return "\n".join(rows)


def run_selftest() -> int:
    suite = unittest.defaultTestLoader.discover(os.path.join(HERE, "tests"), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if result.wasSuccessful() else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ptt_lint.py", allow_abbrev=False,
        description="Adaptive linter for plain technical text (Russian УТР + English STE). "
                    "Reads stdin when no path or '-' is given.")
    parser.add_argument("paths", nargs="*", help="files or directories; '-' reads stdin")
    parser.add_argument("--genre", choices=["auto"] + list(GENRES), default="auto",
                        help="text genre; auto guesses from the file name (stdin: agent)")
    parser.add_argument("--lang", choices=["auto", "ru", "en"], default="auto",
                        help="auto routes each line by script; ru/en forces one engine")
    parser.add_argument("--morph", choices=["auto", "on", "off"], default="auto",
                        help="pymorphy3 part-of-speech checks for Russian (auto: use if installed)")
    parser.add_argument("--lexicon", help="project glossary JSON for Russian terms (see references/glossary.example.json)")
    parser.add_argument("--full-text", action="store_true", help="lint whole source files, not only comments")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--fail-on", choices=["error", "warning", "info", "never"], default="error")
    parser.add_argument("--min-severity", choices=["error", "warning", "info"], default="info",
                        help="hide findings below this level")
    parser.add_argument("--baseline", type=int, default=0,
                        help="pass while findings at --fail-on level do not exceed N")
    parser.add_argument("--disable", action="append", default=[], metavar="RULES",
                        help="comma-separated rule ids to drop; may repeat")
    parser.add_argument("--list-rules", action="store_true")
    parser.add_argument("--selftest", action="store_true", help="run the bundled tests")
    parser.add_argument("--version", action="version", version="ptt_lint %s" % VERSION)
    args = parser.parse_intermixed_args(argv)

    if args.list_rules:
        print(list_rules())
        return 0
    if args.selftest:
        return run_selftest()
    if args.baseline < 0:
        parser.error("--baseline must be >= 0")

    try:
        morph, morph_state = load_morph(args.morph)
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 2
    try:
        glossary = utr_lint.Glossary.load(args.lexicon) if args.lexicon else None
    except (OSError, ValueError, AttributeError, TypeError) as error:
        print("cannot load glossary %s: %s" % (args.lexicon, error), file=sys.stderr)
        return 2
    disabled = {rule.strip() for item in args.disable for rule in item.split(",") if rule.strip()}

    read_error = False

    def note_walk_error(error: OSError) -> None:
        nonlocal read_error
        print("cannot read directory %s: %s" % (getattr(error, "filename", "?"), error), file=sys.stderr)
        read_error = True

    findings: List[Finding] = []
    files: List[dict] = []
    for path in utr_lint.iter_files(args.paths or ["-"], on_error=note_walk_error):
        try:
            if path == "-":
                text = sys.stdin.read()
            else:
                with open(path, encoding="utf-8") as handle:
                    text = handle.read()
        except (OSError, UnicodeDecodeError) as error:
            print("cannot read %s: %s" % (path, error), file=sys.stderr)
            read_error = True
            continue
        found, words, genre, skipped = lint_text(text, path, args.genre, args.lang, morph, glossary,
                                                 args.full_text)
        findings += [f for f in found if f.rule not in disabled]
        files.append({"path": path, "genre": genre, "words": words, "skipped": skipped})

    threshold = SEVERITY_ORDER[args.min_severity]
    shown = [f for f in findings if SEVERITY_ORDER[f.severity] >= threshold]
    counts = Counter(f.severity for f in findings)
    total_words = sum(item["words"]["ru"] + item["words"]["en"] for item in files)

    if args.format == "json":
        print(json.dumps({
            "version": VERSION,
            "morph": morph_state,
            "files": files,
            "findings": [asdict(f) for f in shown],
            "counts": {level: counts[level] for level in ("error", "warning", "info")},
            "words": total_words,
            "per_100_words": round(len(findings) * 100 / total_words, 1) if total_words else 0.0,
        }, ensure_ascii=False, indent=2))
    else:
        print(report_text(shown, files, morph_state, counts, total_words))

    if read_error:
        return 2
    if args.fail_on == "never":
        return 0
    limit = SEVERITY_ORDER[args.fail_on]
    failing = sum(1 for f in findings if SEVERITY_ORDER[f.severity] >= limit)
    return 1 if failing > args.baseline else 0


if __name__ == "__main__":
    sys.exit(main())
