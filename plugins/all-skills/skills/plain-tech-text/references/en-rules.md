# English rules: ASD-STE100 structure

ASD-STE100 (Simplified Technical English, Issue 9, January 2025) has 53 writing rules in 9 sections and a dictionary of about 900 approved words. The dictionary is not free to redistribute. This file paraphrases the rule categories only. For exact approved wording, get the standard from [asd-ste100.org](https://www.asd-ste100.org/).

The summary and the linter in `scripts/vendor/ste_lint.py` come from [danyuchn/asd-ste100-skill](https://github.com/danyuchn/asd-ste100-skill) (MIT).

## Structural rules: apply them

| Rule | Do | Don't | Linter |
|---|---|---|---|
| Active voice | "The agent deletes the file." | "The file is deleted." when the actor matters | passive-voice (warning) |
| No phrasal verbs (Rule 9.3) | "Remove the panel." "Start the job." | "Take off the panel." "Spin up the job." | phrasal-verb (short list) |
| One instruction per sentence | "Open the file. Read line 3." More than one instruction only for simultaneous actions | "Open the file and read line 3, then check it." | manual |
| Sentence length | 20 words for instructions, 25 for descriptions | Long compound sentences | long-sentence |
| No semicolons (Rule 8.1) | Separate sentences | Any `;` | semicolon |
| Noun clusters | 3 words at most in a noun cluster | "high pressure fuel pump inlet valve assembly" | manual |
| No ellipsis | Keep subject, verb and article | "Files not backed up will be lost" | manual |
| Keep modality | "may have failed" stays | "failed" | never flagged |
| Paragraphs | One topic, 6 sentences at most | Several topics | manual |
| Lists | Numbered list for 3+ steps | A sequence inside one sentence | dangling-conjunction (partial) |

## Lexical rules: direction only

| Rule | Do | Why it is weaker here |
|---|---|---|
| One word, one meaning | Use "check" every time for one action | The approved word needs the dictionary. Consistency inside one file is checkable: synonym-rotation |
| Verb, not noun (Rule 3.7) | "Analyze the log." | Safe everywhere. The linter checks perform/conduct/carry out + noun |
| Plain words | "use", not "utilize" | Without the dictionary this is a preference, not a check |
| Domain terms | Keep the term and define it once | STE allows a project glossary beyond the base dictionary |

## Tenses

STE permits the infinitive, the imperative, simple present, simple past, simple future and the past participle as an adjective. It excludes present perfect and other compound forms.

Exception kept by this skill: when the compound form carries information that the simple form cannot, keep it. "The job has completed" (output available now) differs from "The job completed" (at some past point). In the `report` genre the linter reports present perfect as `info`. A modal perfect ("may have failed") is a hedge and is never flagged.

## Marketing words

Delete "seamless", "robust", "cutting-edge", "effortless", "blazing-fast", "world-class", "state-of-the-art", "game-changing", or replace them with the measured fact from the source.

## What the linter does not see

- Phrasal verbs outside its short list ("take off the panel" passes).
- Noun clusters (needs part-of-speech tagging).
- Several instructions joined by "and".
- Whether a rewrite kept the meaning: use `ptt_fidelity.py`.
