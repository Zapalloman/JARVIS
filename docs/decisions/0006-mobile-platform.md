# ADR 0006 — PWA-first for mobile

- **Date:** 2026-04-28
- **Status:** Accepted

## Context

User is on iOS, has no Android device. We want a mobile client that streams audio to/from the Hub.

## Decision

**PWA (Progressive Web App)** built with Next.js, served by the Hub gateway. Reasons:
- Works on iOS without an App Store submission (sideload-free).
- Single codebase, also serves Android users in the future.
- WebSocket + MediaRecorder API are sufficient for audio streaming.
- iOS Safari supports PWAs adequately (notifications limited but acceptable).

If PWA limitations bite (background audio, notifications, hotword wake from lockscreen), revisit and migrate to **Tauri Mobile** or native Swift in Phase 7.

## Alternatives considered

- **Native iOS (Swift).** Rejected for v1: app store + provisioning + maintenance overhead, not worth it before validating the UX.
- **React Native.** Rejected: more complex to ship than PWA without enough payoff at this stage.

## Consequences

- `apps/mobile-pwa/` is a Next.js project served at `/app` from the gateway.
- Auth flow uses a one-time pairing code shown on the Hub, entered on the phone.
- Service Worker caches the shell; audio always streams live.
