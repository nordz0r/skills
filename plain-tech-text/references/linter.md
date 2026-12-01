# Linter and meaning check

Both scripts use the Python standard library only (Python 3.8+). `pymorphy3` is optional.

## ptt_lint.py

```bash
python3 scripts/ptt_lint.py [paths ...] [options]
```

| Option | Default | Meaning |
|---|---|---|
| `paths` | stdin | Files or directories. `-` reads stdin |
| `--genre` | `auto` | `procedure`, `agent`, `docs`, `report`, `chat`, `code`. `auto` guesses from the file name. stdin is `agent` |
| `--lang` | `auto` | `auto` routes each sentence by script. `ru` or `en` sends all prose to one engine |
| `--morph` | `auto` | `on` needs `pymorphy3`. `auto` uses it if installed. `off` disables it |
| `--lexicon FILE` | — | Project glossary for Russian terms, see `glossary.example.json` |
| `--full-text` | off | Lint whole source files, not only comments |
| `--format` | `text` | `text` or `json` |
| `--fail-on` | `error` | `error`, `warning`, `info` or `never` |
| `--baseline N` | 0 | Pass while findings at `--fail-on` level are N or fewer. Use it to compare versions |
| `--min-severity` | `info` | Hide lower findings in the output |
| `--disable RULES` | — | Comma-separated rule ids to drop. Repeat the option for more ids |
| `--list-rules` | — | Show the rule ids, severities and genres |
| `--selftest` | — | Run `scripts/tests` |

Exit codes: `0` pass, `1` findings at `--fail-on` level exceed `--baseline`, `2` usage error, unreadable input or a glossary that does not load.

### What goes to which engine

The linter builds one Russian view and one English view of each file. Both keep the original line numbers.

- **Sentences.** Each sentence goes to the engine of its script. A sentence is Russian when at least a third of its letters are Cyrillic. Code spans, URLs and HTML tags do not count. A line can hold sentences of both languages. On such a line the English column number is approximate.
- **Tables.** Each Russian table row becomes one prose item for the Russian engine, so cells get the same checks as prose. The English engine reads tables itself.
- **Front matter.** The `description:` value is prose for both engines. Other keys are not linted.
- **Code.** Fenced code, also inside blockquotes, is not prose for either engine. In source files only comments are prose, unless `--full-text` is set.

### Suppression

A directive works only inside a comment, outside code fences and code spans. The `utr-lint:` and `ste-lint:` prefixes work too.

```markdown
<!-- ptt-lint: disable-file -->         (in the first 30 lines)
<!-- ptt-lint: disable-next-line -->
text <!-- ptt-lint: disable -->
```

```python
# ptt-lint: disable-next-line
```

The summary and the JSON `files[].skipped` field name each file that a `disable-file` directive skipped.

### What pymorphy3 changes for Russian

| Rule | Without morphology | With morphology |
|---|---|---|
| STR010 participle | Suffix list | Kept only for PRTF/PRTS |
| STR011 gerund | Suffix list | Kept only for GRND |
| STR012 short passive | Ending list | Kept only for PRTS |
| STR020 noun chain | Heuristic, flags verbs too | 3+ nouns in a row |
| STR030 singular imperative | Fixed word list | Also a first word with a singular imperative parse, except function words («При») |
| STR031 several commands | `-йте/-ите/-ьте` endings | Imperative parses only («лимите» drops) |

Clause scope, in both modes:

- STR012 is a `warning` only in a sentence with a command (imperative or an infinitive at the start). In a description it is `info`: 8.2.3.13 is about instructions.
- STR010 is a `warning` only for a participle set off by a comma (a participial phrase). A lone participle before its noun is `info`.
- A single word inside «», "" or “” is a label or a citation and gives no finding: «Открыт» is a Jira status.
- With morphology, STR012 skips reflexive verbs that are not passive («ломается», «становится»), and STR020 counts nouns only between punctuation marks: «создание, изменение, удаление» is a list, not a chain.

In both modes STR031 skips a verb right after «как», «когда», «если», «пока», «чтобы», «вы» or «что»: «после того, как отключите» is a subordinate clause, not a second command.

## ptt_fidelity.py

```bash
python3 scripts/ptt_fidelity.py original.md rewrite.md [--json] [--strict]
```

| Check | Error | Warning |
|---|---|---|
| Literals: code blocks and code spans (exact, with whitespace), URLs, paths, flags, identifiers, versions | lost or changed | new literal |
| Quantities: comparator, sign, number and unit (`>= 10`, `-5 °C`, `30 ms`) | lost or changed | new quantity (the source can spell it as a word) |
| Thresholds (не менее, не более, at least, at most, more than) | direction lost | new direction |
| Negations outside threshold phrases | fewer negations, or a negation moved to another sentence | more negations |
| Hedges («мог», «возможно», «по идее», may, might, likely) | all removed | count changed |
| Obligation, recommendation, permission, prohibition | — | all removed, new or count changed |
| Conditions: `only-if` (только если, only if) and `exception` (кроме, unless) | all removed | new or fewer |
| Conditions: `condition` (если, if) and `until` (пока, until) | — | all removed, new or fewer |
| Scope words (только, все, only, every) | — | lost or new |

List numbering («1.», «2.») is structure and does not count as a quantity. Negation placement is compared only when both texts have the same number of sentences. Otherwise the output has a `note` line.

Result: `FAIL` if any error, `PASS WITH WARNINGS` if any warning, else `PASS`. Exit codes: `0` for `PASS` and `PASS WITH WARNINGS`, `1` for `FAIL` (with `--strict` also for `PASS WITH WARNINGS`), `2` for unreadable input. JSON output has `result`, `issues` and `notes`.

Expected warnings for correct УТР rewrites:

- «Необходимо отключить питание» → «Отключите питание»: obligation removed. The imperative carries the obligation.
- «следует заменять» → «Заменяйте»: recommendation removed. ГОСТ 2.105 treats «следует» as an obligatory form.

Read each warning and check the sentence. Do not dismiss a warning only because the sentences look similar.

## Limits

- Both scripts use patterns, not a parser. They miss problems and report some false positives. A finding is a hypothesis.
- `PASS` means that nothing on the checked lists changed. It does not prove that the rewrite says the same thing. The script cannot see which object a condition or a ban applies to when sentences change.
- The Russian engine does not check word order, aspect consistency or who-did-what ambiguity.
- The English engine knows only a short list of phrasal verbs and does not check noun clusters.
- A file that quotes forbidden patterns gives findings for the quotes. This skill's own rule tables do that. Use `--baseline` or suppression comments for such files.

## Vendor engines

`scripts/vendor/` keeps the upstream linter code unchanged. `ste_lint.py` is the upstream `ste-lint.py` without its self-test, so that NVIDIA SkillEvaluator can scan the skill. `scripts/vendor/README.md` lists the upstream commits, the changes and the update steps.
