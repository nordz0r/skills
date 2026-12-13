# Headless hub: Codex pool login, config paths, reading the running build

Use this when a hub on k3s cannot complete a Codex (ChatGPT) account login, or when you need to
know where Claude/Codex/Grok state actually lives inside the container.

## Why a browser grant fails on a remote hub

The ChatGPT browser grant redirects to a loopback port **inside the pod**. A hub reached over
`https://` has no such listener on the user's machine, so the flow cannot finish. Two symptoms:

- A single abandoned login stays `pending` forever — callback flows have no expiry.
- Every later login is blocked with `409 A login for chatgpt is already in progress`, and cancel
  fails because the reopened modal lost its `flowId`.

Force the device grant instead:

```bash
kubectl -n ai exec deploy/opencodex -c opencodex -- \
  /home/bun/app/bin/ocx.mjs config set codexAuthMethod device-only
```

`codexAuthMethod` is read at process start, so a running pod keeps the old value until it restarts.
Report it as "lands on next restart", not as live.

Verify the stored value without printing credentials:

```bash
kubectl -n ai exec deploy/opencodex -c opencodex -- bun -e \
  'let c=await Bun.file("/home/bun/.opencodex/config.json").json(); console.log(c.codexAuthMethod ?? "(unset)")'
```

## Config and state paths in the container

| Path | Contents |
|---|---|
| `/home/bun/.opencodex/config.json` | the live config document; write it only through `ocx config set` |
| `/home/bun/.opencodex/codex-home/` | effective Codex home (`config.toml` present, mode `700`) |
| `/home/bun/.codex/` | app-level Codex home kept for compatibility (mode `700`) |
| `/home/bun/.opencodex/routing-history.sqlite` | per-request routing decisions |
| `/home/bun/.opencodex/usage.jsonl` | live telemetry stream |
| `$CLAUDE_CONFIG_DIR` | Claude Code config; on dd it resolves to `/home/bun/.opencodex/claude-home` and may contain **no** `settings.json` — absence of that file is not proof the Claude CLI works |
| `/home/bun/.grok/config.toml` | Grok sidecar config |

`GET /api/config` is a **redacted projection**, not the live document. Read the file (or `ocx config
show --json`) when you need real values.

## Reading the running build, not a checkout

A local clone is usually far behind and often on a detached HEAD. Copy the sources out of the pod
before reasoning about routes or guards:

```bash
kubectl -n ai exec deploy/opencodex -c opencodex -- sh -c 'cd /home/bun/app && tar cf - src' | tar xf -
```

Then read with a local tool. Re-run the same extraction after an image update; the CLI version in
`ocx status --json` proves which build answers.
