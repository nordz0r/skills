# Routing history (`routing-history.sqlite` & `usage.jsonl`)

Use this to explain why a request went to a given provider/model. The cache trace (`cache-debug.jsonl`) does not carry routing decisions; `routing-history.sqlite` and `usage.jsonl` do.

## Location and access
- Pod path: `/home/bun/.opencodex/routing-history.sqlite` (WAL mode; `-shm`/`-wal` siblings exist).
- Live telemetry stream: `/home/bun/.opencodex/usage.jsonl` (contains real-time records when sqlite writes are delayed or rotated).
- Quota and account locks: `/home/bun/.opencodex/codex-quota-cache.json` and `/home/bun/.opencodex/codex-accounts.json`.
- Open read-only. The pod has no `sqlite3` binary, so use `bun -e` with `bun:sqlite`:
  `new Database(path, { readonly: true })`.
- For `usage.jsonl`, always stream with `readline` to safely process files > 100MB without OOM.

## Tables in `routing-history.sqlite`
- `schema_meta(key, value)`: metadata.
- `requests`: one row per request. Key columns: `request_id` (PK), `timestamp` (epoch ms), `provider`, `model`, `requested_model`, `status`, `route_kind`, `fallback`, `attempt_count`, `duration_ms`, `first_output_ms`, `usage_json`, `total_tokens`, `error_code`, `terminal_status`, `conversation_id`, `api_key_id`, `profile_id`, `decision_json`, `row_json`.

## Reading `decision_json` / `routeDecision`
JSON with `version`, `decisionId`, `createdAt`, `requestedModel`, `routeKind`, `requirements`, `candidates`, `selected`, `truncated`.
- `candidates`: array or object of candidates. Each has `provider`, `model`, `eligible` (boolean), and `exclusions` (array of objects with `code`, e.g. `cooldown`, `quota_exceeded`, `not-selected`).
- `selected`: `candidateIndex`, `provider`, `model`, `reason`, `tieBreak`. Example values seen: `reason: combo-pick`, `tieBreak: jev`.
- `upstreamError`: gives exact rationale for 429 / policy blocks (e.g. `codexMainAccountHardLock`).

## Rules
1. Explain a choice only from `selected.reason` plus the `exclusions` of the other candidates. Do not invent weights; the stored record has no scores.
2. If all models of a provider are excluded with `code: "cooldown"`, check `/home/bun/.opencodex/codex-quota-cache.json` for `weeklyPercent` and `shortPercent`.
3. Filter with `LIKE` or substring on both `requested_model` and `model`, and group by the exact value before comparing.
4. Rows with `route_kind = 'combo'` or requests to combo aliases are the ones that carry meaningful decision data.
5. Parse defensively: wrap `JSON.parse` in try/catch and skip failures.

## Auditing a combo's targets (e.g. `jev-auto`) from `usage.jsonl`

Use this to answer "which model really serves this combo", not to grade answers.

1. Filter by the exact request key: `requestedModel == "jev-auto"` (combo aliases appear verbatim).
2. Group by `servedModel` and `status` for a window you state explicitly; a 7-day window spans
   several revisions of the policy, so pair every number with the combo revision it belongs to.
3. Split reasons before counting:
   - `combo-pick` — a fresh JEV choice (the only value that measures routing decisions);
   - `jev-session-pin` — the session pin reused the previous target (idle TTL, `per-turn` effort);
   - `combo-tool-loop-pin` — continuation inside one tool loop, not a new choice.
   Counting every row as a "pick" inflates one busy session into a trend.
4. `attempts` shows the ladder actually walked. More than one attempt means a fallback; the served
   model is the one that answered, the selected one is what JEV wanted.
5. A configured target that never appears in `routeDecision.candidates` is not merely unpopular: it
   was excluded (cooldown, quota, or an eligibility rule). Check `exclusions[].code` before blaming
   the profile text.
