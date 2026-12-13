# Reading the OCX cache debug trace (`cache-debug.jsonl`)

Use this when asked whether prompt caching works through the proxy. Only report what the records show.

## Record shape (relevant fields)
- `ts` (epoch ms), `requestId`, `protocol` (`responses` | `chat`), `provider`, `model`.
- `promptCacheKey.inbound` / `.outbound`: `present`, `tag`. Equal tags mean the client key was forwarded unchanged.
- `route.accountTag`: the pool account that served the request. Absent on some combo routes.
- `prefix.inbound.{instructions,tools,messages}`: counts and tag arrays. `prefix.firstDivergentBlock.{section,index}` may be missing; treat missing as "no divergence recorded", not as "identical".
- `cache.normalized.{value,provenance}`: `observed` is a measured value; `synthesized` and `unknown` are not a measured hit rate.

## Rules
1. Group by `promptCacheKey.inbound.tag` (the client session) before comparing requests. Records without a tag cannot be grouped.
2. Do not infer a cache break from `firstDivergentBlock` alone. On live data, `instructions` was reported as divergent in most consecutive same-tag pairs, yet most of those second requests still read a non-zero cache. Confirm a break by diffing the actual instruction text of two adjacent requests in the same group.
3. Attribute zero-cache requests to a cause only with evidence: an account change (compare `accountTag` across the pair), a model change, or a new group. Otherwise say the cause is unknown.
4. Report hit rate from `observed` values only. Count `synthesized`/`unknown` separately.
5. Note the window: the file is a rolling buffer, so give the first and last `ts` converted to UTC.

## Quick checks
- Count per `(provider, model, protocol)` and per `provenance`.
- Consecutive pairs with the same `inbound.tag`: count how many have non-zero `cache.normalized.value` on the second record.
- The live trace stays on the pod. Copy it out with `kubectl cp` and analyse the copy locally.