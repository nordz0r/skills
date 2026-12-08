---
name: factcheck
description: "Russian claim fact-checking for Telegram: verify a forwarded message, a replied-to post or a pasted statement against Lapsha Media, Provereno.Media, Google Fact Check Tools and the original source, then answer in Russian with a five-point verdict, a GFM table of sub-claims and links. Use for /factcheck, 'проверь факт', 'это правда?', 'фейк или нет', 'проверка информации', forwarding a suspicious message, or a channel post that needs a verdict. Triggers: factcheck, fact check, проверка фактов, фактчекинг, фейк, это правда, проверь, опровержение, разбор вброса, лапша медиа, provereno, claim review."
license: MIT
metadata:
  version: "1.0.0"
  author: "NorD (nordz0r), Hermes Agent"
  platforms: "linux,macos"
  hermes:
    tags: [fact-check, russian, telegram, verification, factcheck, ru]
    related_skills: [telegram-formatting]
    requires_tools: [bash, web_search]
---

# Fact-Check (RU)

Verify a Russian-language claim and answer with a verdict that cites a
published fact-check or a primary document. Never invent a source.

The reply language is Russian, the source language may be anything.

## When to Use

- `/factcheck` in a Telegram chat, group or channel.
- A forwarded message, a screenshot transcript or a quoted post the user wants checked.
- "Это правда?", "фейк?", "проверь", "откуда этот вброс".
- A claim you are about to repeat in an answer and are not sure of.

Don't use for opinions, predictions or value judgements — there is nothing to
verify. Don't use for pure translation or summarising.

## Telegram invocation

| Situation | What arrives | Action |
|---|---|---|
| Reply to a message + `/factcheck` | replied text in `[Replying to: "..."]`, instruction after `User instruction:` | check the replied text; ignore the instruction only if it names another claim |
| `/factcheck <claim>` | claim after the command | check the claim |
| `/factcheck` alone | no claim | ask for the text in one line, do not guess |
| Channel post replied by the bot account | channel post text | act on the claim in the post |
| Forwarded message with no text | media caption or nothing | ask the user to paste the text; do not invent it |
| Multiple claims in one message | list | return one table row per claim |

`require_mention` profiles may need `@bot`; the skill does not handle that.

## Verdict scale

Exactly one of five labels per claim:

| Label | Meaning |
|---|---|
| **Правда** | Claim matches the published fact-check or the primary source verbatim in substance |
| **Скорее правда** | Core holds, details/numbers/wording distorted |
| **Скорее ложь** | Core misleading: real event, fabricated framing, manipulated excerpt |
| **Ложь** | Contradicted by a fact-check or primary document, or has no trace in any registry |
| **Не удалось проверить** | No source found; say so plainly, do not fill the gap with plausibility |

Add confidence `(высокая/средняя/низкая)` and one line why. A verdict without a
source is forbidden: `Не удалось проверить` is the honest answer, not a failure.

## Workflow

1. **Extract the claim.** Strip framing, hashtags, emoji and calls to action.
   Split a long message into atomic claims; check the load-bearing ones
   (numbers, dates, named people, causality), not every clause.
2. **Look for an existing fact-check.** Run the bundled script from the skill
   directory:
   ```bash
   python3 scripts/factcheck-lookup.py lookup "<claim or its key phrase>" \
     --needle "<one distinctive word>"
   ```
   It searches Lapsha Media (RU), the Provereno.Media and Factcheck.kz catalogs
   via GitHub, and Google Fact Check Tools when `FACTCHECK_API_KEY` is set.
   Exit 0 = hits, 1 = nothing, 3 = network down.
3. **No script hit? Search yourself** with `web_search`, which reaches sites
   this host cannot: `site:provereno.media <ключевые слова>`,
   `site:lapsha.media <ключевые слова>`, `"<exact phrase>" фактчек`.
4. **Verify the hit before citing it.** A catalog URL is unverified by
   definition (`catalogs_unverified`). Open it:
   ```bash
   python3 scripts/factcheck-lookup.py page "<url>" --chars 4000
   ```
   Read `claimreview.claim` and `claimreview.rating`, or `lapsha_verdict`, or the
   page text. Cite only if the claimed statement matches the claim you check.
   A near-miss is `Не удалось проверить`, not a citation.
5. **No fact-check anywhere? Go to the primary source.** Official register,
   law text, statistics, company statement, the original post. Read it, quote
   the exact line, give the date.
6. **Answer** with the reply format below. Mention the sources you checked and
   found nothing in — that is evidence too.
7. **Never re-run a lookup** for the same claim inside one conversation; the
   answer is cached in the conversation.

## Reply format

Russian, plain GitHub-Flavored Markdown (the gateway upgrades it to a rich
message). Order:

```markdown
**Вердикт: Ложь** (уверенность высокая)

<одна строка: что именно не так>

| Утверждение | Вердикт | Основание |
|---|---|---|
| Минздрав поручил сократить 10% медработников | Ложь | [Лапша Медиа](https://lapsha.media/feiky/...), 08.12.2026 |

<details><summary>Как проверял</summary>
- Лапша Медиа: 1 совпадение, вердикт «Ложь», совпадает с заявлением
- Provereno.Media: ничего не найдено
- Первоисточник: <ссылка> — приказ не публиковался
</details>
```

Hard rules of this format:

- The verdict line comes first and is bold.
- The table stays outside `<details>`: markdown inside raw block HTML is not
  parsed, except for `details`, `tg-collage`, `tg-slideshow`.
- Every cell carries a dated link; a cell without a source is written as
  `не удалось проверить`.
- The `Как проверял` details block is short: one bullet per source, hits and misses.
- No preamble, no apology, no "as an AI".
- Keep the whole answer well under 4,096 characters when the gateway may fall
  back to MarkdownV2; a verdict plus a three-row table plus details fits.

Formatting details and limits: see the `telegram-formatting` skill and
[the reply template](references/format-telegram.md).

## Source quality

Prefer, in order: primary document → state/statistical register → a named
fact-checking outlet with a published method → reputable news agency →
anything else (only corroboration, never the sole basis).

An outlet's rating is not the verdict for a new wording of the claim: the
fact-check must cover the same statement, not the same topic.

Reliability notes and the full outlet list: [sources-ru.md](references/sources-ru.md).

## Failure modes

| Symptom | Cause | Fix |
|---|---|---|
| `lookup` exit 1 on a real claim | site search matches single words only | retry with `--needle` = the rarest word, or use `web_search` |
| `lookup` exit 3 | network blocked for this host | use `web_search`; still answer, but say which source was unreachable |
| Provereno.Media TLS timeout | site refuses this host | catalogs via GitHub, page via `web_search` result or a mirror |
| Catalog URL opens a different claim | needle matched a shared word | do not cite; check the page text |
| Google API 403 | no `FACTCHECK_API_KEY` | optional; the agent decides without it |

## References

- `references/sources-ru.md` — Russian and CIS fact-checking outlets, catalogs, APIs.
- `references/format-telegram.md` — the reply template with a worked example.
- `references/README.ru.md` — русская версия этого скилла.

<!-- A-EVOLVE-ROUTING-SIGNALS:START -->
## Routing signals: фактчек фактчекинг проверка фактов фейк это правда проверить информацию опровержение лапша медиа provereno factcheck claim review telegram rich
<!-- A-EVOLVE-ROUTING-SIGNALS:END -->
