# Genres: detection and severity

The genre decides how strict the rules are. The model picks the genre from the text. The linter takes it from `--genre` or guesses it from the file name.

## Detection

| Signal | Genre |
|---|---|
| The text tells the reader what to do, step by step | `procedure` |
| A program or an agent reads the text: tool description, system prompt, agent message, error string | `agent` |
| The text explains a system: README, guide, PR description | `docs` |
| The text reports a result: status, changelog, MR description | `report` |
| A reply in a conversation | `chat` |
| Comments in source code | `code` |

Linter file-name guess with `--genre auto`:

| File | Genre |
|---|---|
| Source file (`.py`, `.ts`, `.go`, `.sh`, `.yaml` and others). The linter reads only comments unless `--full-text` is set | `code` |
| Name contains changelog, release, news, status or report | `report` |
| Name contains runbook, procedure, install, howto, setup, upgrade or rollback | `procedure` |
| `AGENTS.md`, `CLAUDE.md`, `SKILL.md`, `GEMINI.md`, or the name contains prompt, system or tool | `agent` |
| stdin | `agent` |
| Anything else | `docs` |

## Limits per genre

| Genre | Mode | Russian words | English words | Notes |
|---|---|---|---|---|
| `procedure` | strict | 20 | 20 | — |
| `agent` | strict | 20 | 25 | English descriptions keep the STE cap of 25 |
| `docs` | flavored | 20 | 25 | — |
| `report` | flavored | 20 | 25 | Russian short passive participles («Кэш очищен») allowed. English present perfect is `info` |
| `chat` | flavored | 25 | 25 | No paragraph limits. No single-sentence paragraph rule |
| `code` | flavored | 20 | 25 | Comment text only |

## Severity changes in flavored genres

Strict genres keep the engine severities. Flavored genres lower these rules:

| Language | Rule | Strict | Flavored |
|---|---|---|---|
| ru | STR001 sentence length | error | warning |
| ru | PTT-RU-SEMI semicolon | error | warning |
| ru | STR012 passive voice | warning | info |
| ru | STR030 singular imperative | error | warning |
| ru | STR041 foreign word | warning | info |
| ru | STR043 vague word | info | info |
| ru | STR051 UI word | info | info |
| en | long-sentence | error | warning |
| en | synonym-rotation | error | warning |
| en | marketing-adjective | error | warning |
| en | phrasal-verb | error | warning |
| en | nominalization | error | warning |
| en | present-perfect | warning | info in `report` only |

Rules that are not listed keep their severity in every genre. No rule in any genre asks to remove a hedge.
