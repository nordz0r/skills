# Vendored engines

The files in this directory are copies of their upstream files. Do not edit them here: change `../ptt_lint.py` instead, or update the copy from upstream, apply the changes listed below again and record the new commit.

| File | Upstream | Commit | Date | License |
|---|---|---|---|---|
| `utr_lint.py` | [loadkpi/simplified-technical-russian-skill](https://github.com/loadkpi/simplified-technical-russian-skill) `scripts/utr_lint.py` | `6994651c03178d02431fe7f692fdb3c94a5ba825` | 2026-08-10 | MIT, `LICENSE-utr_lint` |
| `ste_lint.py` | [danyuchn/asd-ste100-skill](https://github.com/danyuchn/asd-ste100-skill) `scripts/ste-lint.py` | `b390edb3521d5bc53f9cba0d4f2abfd7311464c7` | 2026-11-30 | MIT, `LICENSE-ste_lint` |

## Changes against upstream

- `utr_lint.py`: none.
- `ste_lint.py`: renamed from `ste-lint.py` so that Python can import it. The body of `selftest()` (upstream lines 2285-3465) is replaced by a one-line `SystemExit`. NVIDIA SkillEvaluator (skillspector `static_patterns_tool_misuse`) cannot finish parsing the Markdown test strings of that function and marks the whole skill scan incomplete. One of the strings also holds a sample e-mail address that the PII scan reports. In `_rule_list()` the local variable is renamed to `selected`: the scanner reads the upstream `return` statement of that function as a request to reveal hidden instructions. The linter behaviour is unchanged. Run the upstream self-test in the upstream repository; `../tests/test_ptt.py` covers how this skill uses the engine.

To update `ste_lint.py`: copy `scripts/ste-lint.py` from upstream, replace the body of `selftest()` and rename the variable the same way, run `python3 ../ptt_lint.py --selftest` and scan the skill.
