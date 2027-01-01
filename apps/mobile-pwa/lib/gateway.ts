// Client for the Hub gateway (Phase 4.1). Same-origin: the PWA is served
// by the gateway itself at /app, so fetch/WS URLs derive from location.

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
  | { type: "error"; code: string; message: string };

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
