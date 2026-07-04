"""Multi-device gateway (Phase 4.1): pairing, device auth, remote chat.

Implements ADR 0007's Hub-and-Nodes transport surface: nodes pair once with
the Hub (short-lived code → bearer token), then talk to the orchestrator over
an authenticated WebSocket. Tokens are stored hashed under ``data_dir`` and
never enter the repo.
"""
