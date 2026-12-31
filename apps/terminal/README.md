# Jarvis terminal (TUI v2)

Thin terminal client of the Jarvis core service (`com.jarvis.core`). It talks to the core over the
authenticated WebSocket `/v1/chat`; it never runs the orchestrator, models or voice engines itself.

```bash
./bin/jarvis-tui          # from the repo root
```

On the Hub it pairs itself the first time (no code to type) and keeps the token, owner-only, in
`data/terminal_token`. Against a remote Hub, pair with `jarvis pair` and pass `--token`.
