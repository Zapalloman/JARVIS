// Client for the Hub gateway (Phase 4.1). Same-origin: the PWA is served
// by the gateway itself at /app, so fetch/WS URLs derive from location.

import type { Emotion } from "./mood";

export type ReplyState = "thinking" | "working" | "confirm" | "idle";

export type ServerEvent =
  | { type: "session"; session_id: string }
  | { type: "token"; text: string }
  | { type: "tool_call"; tool: string }
  | { type: "done"; session_id: string; provider: string; model: string | null }
  | { type: "attachment"; kind: string; path: string }
  | {
      type: "confirm_request";
      id: string;
      tool: string;
      sensitivity: string;
      args: Record<string, unknown>;
      summary?: string | null;
    }
  | { type: "error"; code: string; message: string }
  | { type: "state"; state: ReplyState }
  | {
      type: "mood";
      emotion: Emotion;
      valence: number;
      arousal: number;
      intensity: number;
      source: string;
    };

const EMOTIONS: ReadonlySet<string> = new Set<Emotion>([
  "calm",
  "pleased",
  "amused",
  "focused",
  "curious",
  "concerned",
  "alert",
  "apologetic",
]);

const STATES: ReadonlySet<string> = new Set<ReplyState>([
  "thinking",
  "working",
  "confirm",
  "idle",
]);

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function requiredStr(data: Record<string, unknown>, key: string): string | null {
  const value = data[key];
  return typeof value === "string" ? value : null;
}

function finiteNumber(data: Record<string, unknown>, key: string): number | null {
  const value = data[key];
  if (typeof value === "boolean" || typeof value !== "number") return null;
  return Number.isFinite(value) ? value : null;
}

function clamp(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value));
}

// Strict server→client frame parser, matching apps/terminal/.../events.py.
export function parseServerEvent(raw: string): ServerEvent | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!isRecord(parsed)) return null;

  const kind = parsed.type;
  if (typeof kind !== "string") return null;

  if (kind === "session") {
    const sessionId = requiredStr(parsed, "session_id");
    return sessionId === null ? null : { type: "session", session_id: sessionId };
  }

  if (kind === "token") {
    const text = requiredStr(parsed, "text");
    return text === null ? null : { type: "token", text };
  }

  if (kind === "tool_call") {
    const tool = requiredStr(parsed, "tool");
    return tool === null ? null : { type: "tool_call", tool };
  }

  if (kind === "done") {
    const sessionId = requiredStr(parsed, "session_id");
    const provider = requiredStr(parsed, "provider");
    if (sessionId === null || provider === null) return null;
    if (!Object.prototype.hasOwnProperty.call(parsed, "model")) return null;
    const model = parsed.model;
    if (model !== null && typeof model !== "string") return null;
    return {
      type: "done",
      session_id: sessionId,
      provider,
      model: model as string | null,
    };
  }

  if (kind === "attachment") {
    const attachmentKind = requiredStr(parsed, "kind");
    const path = requiredStr(parsed, "path");
    if (attachmentKind === null || path === null) return null;
    return { type: "attachment", kind: attachmentKind, path };
  }

  if (kind === "confirm_request") {
    const id = requiredStr(parsed, "id");
    const tool = requiredStr(parsed, "tool");
    const sensitivity = requiredStr(parsed, "sensitivity");
    if (
      id === null ||
      tool === null ||
      sensitivity === null ||
      !Object.prototype.hasOwnProperty.call(parsed, "args")
    ) {
      return null;
    }
    const rawArgs = parsed.args;
    const args: Record<string, unknown> = isRecord(rawArgs) ? { ...rawArgs } : {};
    return { type: "confirm_request", id, tool, sensitivity, args };
  }

  if (kind === "error") {
    const code = requiredStr(parsed, "code");
    const message = requiredStr(parsed, "message");
    if (code === null || message === null) return null;
    return { type: "error", code, message };
  }

  if (kind === "state") {
    const state = requiredStr(parsed, "state");
    if (state === null || !STATES.has(state)) return null;
    return { type: "state", state: state as ReplyState };
  }

  if (kind === "mood") {
    const emotion = requiredStr(parsed, "emotion");
    const source = requiredStr(parsed, "source");
    const valence = finiteNumber(parsed, "valence");
    const arousal = finiteNumber(parsed, "arousal");
    const intensity = finiteNumber(parsed, "intensity");
    if (
      emotion === null ||
      !EMOTIONS.has(emotion) ||
      source === null ||
      valence === null ||
      arousal === null ||
      intensity === null
    ) {
      return null;
    }
    return {
      type: "mood",
      emotion: emotion as Emotion,
      valence: clamp(valence, -1, 1),
      arousal: clamp(arousal, 0, 1),
      intensity: clamp(intensity, 0, 1),
      source,
    };
  }

  return null;
}

// Pairing links carry the code in the URL fragment: #pair=ABCD2345.
export function readPairCode(hash: string): string | null {
  if (!hash.startsWith("#pair=")) return null;
  const code = hash.slice("#pair=".length);
  if (!/^[A-Za-z0-9-]{4,16}$/.test(code)) return null;
  return code;
}

/** Pairing code from `?pair=CODE` (what `jarvis app` opens) or `#pair=CODE`.
 * The query form exists because macOS can drop the fragment when the CLI
 * hands the URL to Safari; the code is single-use, expires in minutes and is
 * redeemed and stripped from the address bar immediately. */
export function readPairCodeFromLocation(search: string, hash: string): string | null {
  const fromQuery = new URLSearchParams(search).get("pair");
  if (fromQuery !== null) return readPairCode(`#pair=${fromQuery}`);
  return readPairCode(hash);
}

export function chatPayload(
  text: string,
  sessionId: string | null,
  language: string | null,
): {
  type: "chat";
  text: string;
  session_id: string | null;
  language: string | null;
  mood: true;
} {
  return {
    type: "chat",
    text,
    session_id: sessionId,
    language,
    mood: true,
  };
}

export interface PairResult {
  device_id: string;
  token: string;
}

const TOKEN_KEY = "jarvis_token";
const SESSION_KEY = "jarvis_session_id";
const LANG_KEY = "jarvis_lang";

// Owner-pinned language (4.2.2): "auto" mirrors/detects as before; "es"/"en"
// pins STT hint + TTS voice + the reply language (sent on each chat turn).
export type LangPref = "auto" | "es" | "en";

export function getLangPref(): LangPref {
  const v = localStorage.getItem(LANG_KEY);
  return v === "es" || v === "en" ? v : "auto";
}

export function setLangPref(pref: LangPref): void {
  localStorage.setItem(LANG_KEY, pref);
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(SESSION_KEY);
}

export function getSessionId(): string | null {
  return localStorage.getItem(SESSION_KEY);
}

export function setSessionId(id: string): void {
  localStorage.setItem(SESSION_KEY, id);
}

export async function pairDevice(code: string, name: string): Promise<PairResult> {
  const resp = await fetch("/v1/pair", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, name, capabilities: ["mic", "speaker"] }),
  });
  if (resp.status === 403) {
    throw new Error("Código inválido o expirado. Genera uno nuevo con `jarvis pair` en el Hub.");
  }
  if (!resp.ok) {
    throw new Error(`El Hub respondió ${resp.status}.`);
  }
  return (await resp.json()) as PairResult;
}

export function chatWsUrl(token: string): string {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${location.host}/v1/chat?token=${encodeURIComponent(token)}`;
}

// Media attachments (4.2.3): <img> can't send headers, so auth rides the query
// string (require_device accepts ?token=, same as the chat WS).
export function mediaUrl(path: string, token: string): string {
  return `${path}?token=${encodeURIComponent(token)}`;
}

/** Default device name for the pairing form, guessed from the user agent. */
export function defaultDeviceName(userAgent: string): string {
  if (/iPhone/.test(userAgent)) return "iPhone";
  if (/iPad/.test(userAgent)) return "iPad";
  if (/Android/.test(userAgent)) return "Android";
  if (/Macintosh|Mac OS X/.test(userAgent)) return "Mac";
  if (/Windows/.test(userAgent)) return "Windows";
  return "navegador";
}

/** True when the page is opened on the Hub itself (loopback). */
export function isLoopbackHost(hostname: string): boolean {
  return hostname === "127.0.0.1" || hostname === "localhost" || hostname === "[::1]";
}
