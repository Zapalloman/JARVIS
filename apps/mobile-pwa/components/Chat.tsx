"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Core from "./Core";
import NeuralBackground from "./NeuralBackground";
import type { CoreState } from "@/lib/mood";
import {
  chatPayload,
  chatWsUrl,
  clearToken,
  getLangPref,
  getSessionId,
  getToken,
  mediaUrl,
  parseServerEvent,
  setLangPref,
  setSessionId,
  type LangPref,
} from "@/lib/gateway";
import {
  clearSpeech,
  enqueueSpeech,
  extractSentences,
  primeAudio,
  primeMicPermission,
  recorderMimeType,
  transcribe,
  VoiceAuthError,
} from "@/lib/voice";

interface Message {
  role: "user" | "assistant" | "system";
  text: string;
  // Authenticated media URL (4.2.3): browser screenshot bubbles.
  image?: string;
}

interface ConfirmRequest {
  id: string;
  tool: string;
  sensitivity: string;
  args: Record<string, unknown>;
  summary?: string | null;
}

type Status = "connecting" | "online" | "offline";
type VoiceState = "idle" | "recording" | "transcribing";

export default function Chat({
  onUnpaired,
  onOpenConnections,
}: {
  onUnpaired: () => void;
  onOpenConnections?: () => void;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState<Status>("connecting");
  const [streaming, setStreaming] = useState(false);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  // Tapped screenshot shown full-screen (4.2.3) — null = closed.
  const [lightbox, setLightbox] = useState<string | null>(null);
  // "Pensando…" / "Ejecutando <tool>…" while the model works silently.
  const [activity, setActivity] = useState<string | null>(null);
  // Hidden mood/state driving the animated core — never shown as text.
  const [emotion, setEmotion] = useState<string | null>(null);
  const [serverState, setServerState] = useState<"thinking" | "working" | "confirm" | "idle">(
    "idle",
  );
  // Owner-pinned language (4.2.2): auto = detect; es/en pins STT + TTS + reply.
  const [lang, setLang] = useState<LangPref>("auto");
  const langRef = useRef<LangPref>("auto");
  const wsRef = useRef<WebSocket | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const retryRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const pressedRef = useRef(false);
  const recStartRef = useRef(0);
  // Voice turns speak the reply back (text turns stay silent). Streamed text
  // is sliced into sentences and synthesized as they complete (4.2.1 #2);
  // the STT-detected language keeps TTS voice parity with the host (#1).
  const voiceTurnRef = useRef(false);
  const ttsBufRef = useRef("");
  const voiceLangRef = useRef<string | null>(null);
  const ttsErrorShownRef = useRef(false);

  const append = useCallback((msg: Message) => {
    setMessages((prev) => [...prev, msg]);
  }, []);

  const appendChunk = useCallback((chunk: string) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      // Never merge text into a screenshot bubble (a late attachment can land
      // mid-stream) — start a fresh assistant bubble instead.
      if (last?.role === "assistant" && !last.image) {
        return [...prev.slice(0, -1), { ...last, text: last.text + chunk }];
      }
      return [...prev, { role: "assistant", text: chunk }];
    });
  }, []);

  const speakSentence = useCallback(
    (text: string) => {
      const token = getToken();
      if (!token) return;
      enqueueSpeech(text, token, voiceLangRef.current, (err) => {
        if (err instanceof VoiceAuthError) return; // the WS close path handles unpairing
        if (ttsErrorShownRef.current) return; // one warning per turn, not per sentence
        ttsErrorShownRef.current = true;
        append({
          role: "system",
          text: "⚠ Sin voz: fallo al sintetizar la respuesta.",
        });
      });
    },
    [append],
  );

  const connect = useCallback(() => {
    const token = getToken();
    if (!token) {
      onUnpaired();
      return;
    }
    setStatus("connecting");
    const ws = new WebSocket(chatWsUrl(token));
    wsRef.current = ws;

    ws.onopen = () => setStatus("online");

    ws.onmessage = (raw) => {
      const event = parseServerEvent(raw.data as string);
      if (!event) return;
      switch (event.type) {
        case "session":
          setSessionId(event.session_id);
          break;
        case "token":
          appendChunk(event.text);
          // Functional set: returning the same null skips the re-render.
          setActivity((prev) => (prev === null ? prev : null));
          if (voiceTurnRef.current) {
            const { sentences, rest } = extractSentences(ttsBufRef.current + event.text);
            ttsBufRef.current = rest;
            for (const s of sentences) speakSentence(s);
          }
          break;
        case "done": {
          setStreaming(false);
          setConfirm(null);
          setActivity(null);
          setServerState("idle");
          const rest = ttsBufRef.current.trim();
          ttsBufRef.current = "";
          if (voiceTurnRef.current) {
            voiceTurnRef.current = false;
            if (rest) speakSentence(rest); // trailing partial sentence
          }
          break;
        }
        case "tool_call":
          setActivity(`Ejecutando ${event.tool}…`);
          break;
        case "attachment": {
          // Post-turn browser screenshot — what Jarvis saw, for supervision.
          const token = getToken();
          if (event.kind === "image" && token) {
            append({
              role: "assistant",
              text: "",
              image: mediaUrl(event.path, token),
            });
          }
          break;
        }
        case "confirm_request":
          setConfirm(event);
          break;
        case "error":
          setStreaming(false);
          setConfirm(null);
          setActivity(null);
          setServerState("idle");
          voiceTurnRef.current = false;
          ttsBufRef.current = "";
          clearSpeech();
          append({ role: "system", text: `⚠ ${event.message}` });
          break;
        case "state":
          setServerState(event.state);
          break;
        case "mood":
          setEmotion(event.emotion);
          break;
      }
    };

    ws.onclose = (ev) => {
      wsRef.current = null;
      setStreaming(false);
      setConfirm(null);
      setActivity(null);
      setServerState("idle");
      // 1008 = the Hub rejected the token (revoked?) — back to pairing.
      if (ev.code === 1008) {
        clearToken();
        onUnpaired();
        return;
      }
      setStatus("offline");
      retryRef.current = setTimeout(connect, 3000);
    };
  }, [append, appendChunk, onUnpaired, speakSentence]);

  useEffect(() => {
    connect();
    return () => {
      if (retryRef.current) clearTimeout(retryRef.current);
      wsRef.current?.close();
    };
  }, [connect]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, confirm]);

  const sendText = useCallback(
    (text: string, viaVoice = false): boolean => {
      const ws = wsRef.current;
      if (!text || !ws || ws.readyState !== WebSocket.OPEN) return false;
      append({ role: "user", text });
      ttsBufRef.current = "";
      ttsErrorShownRef.current = false;
      voiceTurnRef.current = viaVoice;
      setStreaming(true);
      setActivity("Pensando…");
      const pinned = langRef.current === "auto" ? null : langRef.current;
      ws.send(JSON.stringify(chatPayload(text, getSessionId(), pinned)));
      return true;
    },
    [append],
  );

  function send() {
    const text = input.trim();
    if (!text || streaming) return;
    if (sendText(text)) setInput("");
  }

  // ── push-to-talk (hold to record, release to send) ──────────────────────

  const finishPtt = useCallback(
    async (mime: string) => {
      const blob = new Blob(chunksRef.current, { type: mime || "audio/webm" });
      chunksRef.current = [];
      recorderRef.current = null;
      const heldMs = Date.now() - recStartRef.current;
      // Accidental taps: too short to contain speech — drop silently.
      if (heldMs < 300 || blob.size < 1_000) {
        setVoiceState("idle");
        return;
      }
      setVoiceState("transcribing");
      const token = getToken();
      if (!token) {
        onUnpaired();
        return;
      }
      try {
        const pinned = langRef.current === "auto" ? undefined : langRef.current;
        const { text, language } = await transcribe(blob, token, pinned);
        if (text) {
          voiceLangRef.current = pinned ?? language;
          sendText(text, true);
        } else {
          append({ role: "system", text: "No le he entendido, señor." });
        }
      } catch (err) {
        if (err instanceof VoiceAuthError) {
          clearToken();
          onUnpaired();
          return;
        }
        append({
          role: "system",
          text: `⚠ ${err instanceof Error ? err.message : "Fallo de transcripción."}`,
        });
      } finally {
        setVoiceState("idle");
      }
    },
    [append, onUnpaired, sendText],
  );

  const startPtt = useCallback(async () => {
    if (status !== "online" || streaming || voiceState !== "idle") return;
    pressedRef.current = true;
    // Unlock the shared audio element inside the gesture (iOS requirement)
    // and cut any reply still playing (pending sentences included).
    primeAudio();
    clearSpeech();
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      pressedRef.current = false;
      append({
        role: "system",
        text: "⚠ Micrófono no disponible (¿permiso denegado o conexión sin HTTPS?).",
      });
      return;
    }
    if (!pressedRef.current) {
      // Released before the mic opened — nothing to record.
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    const mime = recorderMimeType();
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    chunksRef.current = [];
    rec.ondataavailable = (e) => {
      if (e.data.size > 0) chunksRef.current.push(e.data);
    };
    rec.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      void finishPtt(rec.mimeType);
    };
    recorderRef.current = rec;
    recStartRef.current = Date.now();
    rec.start();
    setVoiceState("recording");
  }, [status, streaming, voiceState, append, finishPtt]);

  const stopPtt = useCallback(() => {
    pressedRef.current = false;
    const rec = recorderRef.current;
    if (rec && rec.state === "recording") rec.stop();
  }, []);

  useEffect(() => {
    // Ask for the mic once at app open (standalone only) instead of at the
    // first PTT — iOS re-prompts every launch and would eat the recording.
    void primeMicPermission();
    const saved = getLangPref();
    setLang(saved);
    langRef.current = saved;
    return () => {
      if (recorderRef.current?.state === "recording") recorderRef.current.stop();
    };
  }, []);

  function cycleLang() {
    const next: LangPref = lang === "auto" ? "es" : lang === "es" ? "en" : "auto";
    setLang(next);
    langRef.current = next;
    setLangPref(next);
  }

  function answerConfirm(approved: boolean) {
    if (!confirm) return;
    wsRef.current?.send(JSON.stringify({ type: "confirm_response", id: confirm.id, approved }));
    append({
      role: "system",
      text: `${approved ? "✓ Autorizada" : "✗ Denegada"}: ${confirm.tool}`,
    });
    setConfirm(null);
    setServerState("idle");
  }

  const coreState: CoreState = status !== "online" ? "offline" : confirm ? "confirm" : serverState;

  return (
    <main className="jv-chat" style={styles.wrap}>
      <div className="jv-desktop-only">
        <NeuralBackground opacity={0.35} />
      </div>
      <header className="jv-header" style={styles.header}>
        <span style={{ ...styles.dot, background: statusColor(status) }} />
        <span style={styles.headerTitle}>JARVIS</span>
        <span style={styles.headerStatus}>{statusLabel(status)}</span>
        <button
          style={{
            ...styles.langBtn,
            ...(lang !== "auto" ? styles.langBtnPinned : {}),
          }}
          onClick={cycleLang}
          aria-label="Idioma de Jarvis"
        >
          {lang === "auto" ? "Auto" : lang.toUpperCase()}
        </button>
        {onOpenConnections && (
          <button style={styles.connBtn} onClick={onOpenConnections} aria-label="Conexiones">
            <svg
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7" />
              <path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7" />
            </svg>
          </button>
        )}
      </header>

      <div className="jv-chat-body">
        <aside className="jv-core-panel">
          <div className="jv-core-stage">
            <Core emotion={emotion} state={coreState} />
          </div>
          <p className="jv-core-caption">{coreCaption(coreState)}</p>
        </aside>
        <div className="jv-convo">
          <section className="jv-log" style={styles.log}>
            {messages.length === 0 && <p style={styles.empty}>A sus órdenes, señor.</p>}
            {messages.map((m, i) =>
              m.image ? (
                <div
                  key={i}
                  style={{
                    ...styles.bubble,
                    ...bubbleStyle(m.role),
                    ...styles.shotBubble,
                  }}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={m.image}
                    alt="Captura del navegador de Jarvis"
                    style={styles.shot}
                    onClick={() => setLightbox(m.image ?? null)}
                  />
                  <span style={styles.shotHint}>Toca para ampliar</span>
                </div>
              ) : (
                <div key={i} style={{ ...styles.bubble, ...bubbleStyle(m.role) }}>
                  {m.text}
                </div>
              ),
            )}
            {streaming && messages[messages.length - 1]?.role !== "assistant" && (
              <div style={{ ...styles.bubble, ...bubbleStyle("assistant") }}>…</div>
            )}
            <div ref={bottomRef} />
          </section>

          {streaming && activity && <div style={styles.activity}>{activity}</div>}

          {confirm && (
            <div style={styles.confirmBox}>
              <p style={styles.confirmTitle}>
                Confirmación requerida: <b>{confirm.tool}</b>{" "}
                <span style={{ color: "var(--danger)" }}>({confirm.sensitivity})</span>
              </p>
              {confirm.summary ? <div>{confirm.summary}</div> : null}
              <pre style={styles.confirmArgs}>{JSON.stringify(confirm.args, null, 2)}</pre>
              <div style={styles.confirmActions}>
                <button style={styles.denyBtn} onClick={() => answerConfirm(false)}>
                  Denegar
                </button>
                <button style={styles.approveBtn} onClick={() => answerConfirm(true)}>
                  Autorizar
                </button>
              </div>
            </div>
          )}

          <footer className="jv-footer" style={styles.footer}>
            {/* Big centered PTT, clear of the iOS bottom-edge app-switch gesture
            that the old bottom-left placement kept triggering. */}
            <button
              style={{
                ...styles.pttBtn,
                ...(voiceState === "recording" ? styles.pttRecording : {}),
              }}
              onPointerDown={(e) => {
                e.preventDefault();
                void startPtt();
              }}
              onPointerUp={stopPtt}
              onPointerCancel={stopPtt}
              onPointerLeave={stopPtt}
              onContextMenu={(e) => e.preventDefault()}
              className={voiceState === "recording" ? "jv-ptt ptt-pulse" : "jv-ptt"}
              disabled={status !== "online" || streaming || voiceState === "transcribing"}
              aria-label="Mantén pulsado para hablar"
            >
              {voiceState === "transcribing" ? "…" : <MicIcon />}
            </button>
            <div style={styles.inputRow}>
              <input
                style={styles.input}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && send()}
                placeholder={voicePlaceholder(voiceState, status)}
                disabled={status !== "online"}
              />
              <button
                style={styles.sendBtn}
                onClick={send}
                disabled={status !== "online" || streaming || !input.trim()}
              >
                ➤
              </button>
            </div>
          </footer>
        </div>
      </div>

      {lightbox && (
        <div style={styles.lightbox} onClick={() => setLightbox(null)}>
          <div style={styles.lightboxBar} onClick={(e) => e.stopPropagation()}>
            <a
              href={lightbox}
              target="_blank"
              rel="noopener noreferrer"
              style={styles.lightboxLink}
            >
              Abrir / guardar
            </a>
            <button style={styles.lightboxClose} onClick={() => setLightbox(null)}>
              ✕
            </button>
          </div>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={lightbox}
            alt="Captura del navegador de Jarvis"
            style={styles.lightboxImg}
            onClick={(e) => e.stopPropagation()}
          />
        </div>
      )}
    </main>
  );
}

// What Jarvis is doing (the system state, never the hidden mood).
function coreCaption(state: CoreState): string {
  switch (state) {
    case "thinking":
      return "Pensando";
    case "working":
      return "Trabajando";
    case "confirm":
      return "Esperando su autorización";
    case "offline":
      return "Sin conexión";
    default:
      return "En línea";
  }
}

// Thin-stroke mic mark (4.2.4): capsule + cradle on a ◆ base echoing the
// brand mark. Inherits currentColor — accent when idle, white while recording.
function MicIcon() {
  return (
    <svg
      width={30}
      height={30}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x={9} y={3} width={6} height={10} rx={3} />
      <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0" />
      <path d="M12 18v2" />
      <path d="M12 20l1.5 1.5L12 23l-1.5-1.5z" fill="currentColor" stroke="none" />
    </svg>
  );
}

function statusColor(s: Status): string {
  return s === "online" ? "var(--ok)" : s === "connecting" ? "var(--accent)" : "var(--danger)";
}

function statusLabel(s: Status): string {
  return s === "online" ? "en línea" : s === "connecting" ? "conectando…" : "reconectando…";
}

function voicePlaceholder(v: VoiceState, s: Status): string {
  if (s !== "online") return "Sin conexión con el Hub";
  if (v === "recording") return "Escuchando…";
  if (v === "transcribing") return "Transcribiendo…";
  return "Escribe a Jarvis…";
}

function bubbleStyle(role: Message["role"]): React.CSSProperties {
  if (role === "user") {
    return {
      alignSelf: "flex-end",
      background: "#1b3a55",
      borderColor: "#265078",
    };
  }
  if (role === "system") {
    return {
      alignSelf: "center",
      background: "transparent",
      border: "none",
      color: "var(--muted)",
      fontSize: "0.8rem",
    };
  }
  return { alignSelf: "flex-start" };
}

const styles: Record<string, React.CSSProperties> = {
  wrap: { display: "flex", flexDirection: "column", height: "100dvh" },
  header: {
    display: "flex",
    alignItems: "center",
    gap: "0.5rem",
    padding: "0.8rem 1rem",
    borderBottom: "1px solid var(--border)",
    background: "var(--panel)",
  },
  dot: { width: 8, height: 8, borderRadius: "50%" },
  headerTitle: {
    letterSpacing: "0.25em",
    fontWeight: 300,
    color: "var(--accent)",
  },
  headerStatus: {
    marginLeft: "auto",
    color: "var(--muted)",
    fontSize: "0.8rem",
  },
  log: {
    flex: 1,
    minHeight: 0,
    minWidth: 0,
    overflowY: "auto",
    display: "flex",
    flexDirection: "column",
    gap: "0.6rem",
    padding: "1rem",
  },
  empty: { color: "var(--muted)", textAlign: "center", marginTop: "40%" },
  activity: {
    padding: "0 1rem 0.4rem",
    color: "var(--muted)",
    fontSize: "0.8rem",
    fontStyle: "italic",
    textAlign: "center",
  },
  bubble: {
    maxWidth: "85%",
    padding: "0.7rem 0.9rem",
    borderRadius: 14,
    border: "1px solid var(--border)",
    background: "var(--panel)",
    whiteSpace: "pre-wrap",
    wordBreak: "break-word",
    lineHeight: 1.45,
  },
  confirmBox: {
    margin: "0 1rem 0.5rem",
    padding: "0.9rem",
    borderRadius: 12,
    border: "1px solid var(--danger)",
    background: "var(--panel)",
  },
  confirmTitle: { fontSize: "0.9rem", marginBottom: "0.5rem" },
  confirmArgs: {
    fontSize: "0.75rem",
    color: "var(--muted)",
    overflowX: "auto",
    marginBottom: "0.6rem",
  },
  confirmActions: {
    display: "flex",
    gap: "0.6rem",
    justifyContent: "flex-end",
  },
  denyBtn: {
    padding: "0.5rem 1rem",
    borderRadius: 8,
    border: "1px solid var(--border)",
    background: "transparent",
    color: "var(--text)",
  },
  approveBtn: {
    padding: "0.5rem 1rem",
    borderRadius: 8,
    border: "none",
    background: "var(--danger)",
    color: "#fff",
    fontWeight: 600,
  },
  footer: {
    display: "flex",
    flexDirection: "column",
    alignItems: "center",
    gap: "0.7rem",
    padding: "0.9rem 1rem calc(1rem + env(safe-area-inset-bottom))",
    borderTop: "1px solid var(--border)",
    background: "var(--panel)",
  },
  inputRow: { display: "flex", gap: "0.6rem", width: "100%" },
  connBtn: {
    marginLeft: "0.4rem",
    width: 36,
    height: 36,
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 999,
    border: "1px solid var(--border)",
    background: "transparent",
    color: "var(--accent)",
  },
  langBtn: {
    marginLeft: "0.6rem",
    padding: "0.25rem 0.7rem",
    borderRadius: 999,
    border: "1px solid var(--border)",
    background: "transparent",
    color: "var(--muted)",
    fontSize: "0.75rem",
  },
  langBtnPinned: {
    borderColor: "var(--accent)",
    color: "var(--accent)",
    fontWeight: 600,
  },
  input: {
    flex: 1,
    padding: "0.8rem 1rem",
    borderRadius: 12,
    border: "1px solid var(--border)",
    background: "var(--bg)",
    color: "var(--text)",
  },
  sendBtn: {
    padding: "0.8rem 1.1rem",
    borderRadius: 12,
    border: "none",
    background: "var(--accent)",
    color: "#04121f",
    fontWeight: 700,
  },
  pttBtn: {
    width: 72,
    height: 72,
    borderRadius: "50%",
    border: "1px solid var(--border)",
    background: "var(--bg)",
    color: "var(--accent)",
    fontSize: "1.7rem",
    lineHeight: 1,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    touchAction: "none",
    userSelect: "none",
    WebkitUserSelect: "none",
  },
  pttRecording: {
    background: "var(--danger)",
    borderColor: "var(--danger)",
    color: "#fff",
  },
  shotBubble: { padding: "0.35rem", maxWidth: "100%", width: "100%" },
  shot: {
    display: "block",
    width: "100%",
    maxWidth: "100%",
    // Browser shots are wide desktop viewports; on a phone they scale down to a
    // short strip. Give the thumbnail a floor and a frame so it reads as a whole
    // image (never a "header-only" sliver) while it streams in over the tailnet.
    // The lightbox holds the full-res, zoomable version.
    minHeight: 120,
    objectFit: "contain",
    background: "var(--bg)",
    borderRadius: 10,
    cursor: "pointer",
  },
  shotHint: {
    display: "block",
    textAlign: "center",
    color: "var(--muted)",
    fontSize: "0.7rem",
    paddingTop: "0.3rem",
  },
  lightbox: {
    position: "fixed",
    inset: 0,
    zIndex: 50,
    background: "rgba(0,0,0,0.92)",
    display: "flex",
    flexDirection: "column",
    alignItems: "center",
    justifyContent: "center",
    padding: "env(safe-area-inset-top) 0.5rem calc(0.5rem + env(safe-area-inset-bottom))",
  },
  lightboxBar: {
    position: "absolute",
    top: "calc(0.5rem + env(safe-area-inset-top))",
    right: "0.5rem",
    left: "0.5rem",
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    gap: "0.6rem",
  },
  lightboxLink: {
    color: "var(--accent)",
    fontSize: "0.9rem",
    textDecoration: "none",
    padding: "0.5rem 0.9rem",
    border: "1px solid var(--accent)",
    borderRadius: 999,
  },
  lightboxClose: {
    width: 40,
    height: 40,
    borderRadius: "50%",
    border: "1px solid rgba(255,255,255,0.3)",
    background: "rgba(0,0,0,0.4)",
    color: "#fff",
    fontSize: "1.1rem",
  },
  lightboxImg: {
    maxWidth: "100%",
    maxHeight: "100%",
    objectFit: "contain",
    borderRadius: 6,
  },
};
