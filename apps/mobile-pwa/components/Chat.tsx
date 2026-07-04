"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  chatWsUrl,
  clearToken,
  getSessionId,
  getToken,
  setSessionId,
  type ServerEvent,
} from "@/lib/gateway";

interface Message {
  role: "user" | "assistant" | "system";
  text: string;
}

interface ConfirmRequest {
  id: string;
  tool: string;
  sensitivity: string;
  args: Record<string, unknown>;
}

type Status = "connecting" | "online" | "offline";

export default function Chat({ onUnpaired }: { onUnpaired: () => void }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState<Status>("connecting");
  const [streaming, setStreaming] = useState(false);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const retryRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const append = useCallback((msg: Message) => {
    setMessages((prev) => [...prev, msg]);
  }, []);

  const appendChunk = useCallback((chunk: string) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last?.role === "assistant") {
        return [...prev.slice(0, -1), { ...last, text: last.text + chunk }];
      }
      return [...prev, { role: "assistant", text: chunk }];
    });
  }, []);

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
      let event: ServerEvent;
      try {
        event = JSON.parse(raw.data as string) as ServerEvent;
      } catch {
        return;
      }
      switch (event.type) {
        case "session":
          setSessionId(event.session_id);
          break;
        case "token":
          appendChunk(event.text);
          break;
        case "done":
          setStreaming(false);
          setConfirm(null);
          break;
        case "confirm_request":
          setConfirm(event);
          break;
        case "error":
          setStreaming(false);
          setConfirm(null);
          append({ role: "system", text: `⚠ ${event.message}` });
          break;
      }
    };

    ws.onclose = (ev) => {
      wsRef.current = null;
      setStreaming(false);
      setConfirm(null);
      // 1008 = the Hub rejected the token (revoked?) — back to pairing.
      if (ev.code === 1008) {
        clearToken();
        onUnpaired();
        return;
      }
      setStatus("offline");
      retryRef.current = setTimeout(connect, 3000);
    };
  }, [append, appendChunk, onUnpaired]);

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

  function send() {
    const text = input.trim();
    const ws = wsRef.current;
    if (!text || streaming || !ws || ws.readyState !== WebSocket.OPEN) return;
    append({ role: "user", text });
    setInput("");
    setStreaming(true);
    ws.send(JSON.stringify({ type: "chat", text, session_id: getSessionId() }));
  }

  function answerConfirm(approved: boolean) {
    if (!confirm) return;
    wsRef.current?.send(
      JSON.stringify({ type: "confirm_response", id: confirm.id, approved }),
    );
    append({
      role: "system",
      text: `${approved ? "✓ Autorizada" : "✗ Denegada"}: ${confirm.tool}`,
    });
    setConfirm(null);
  }

  return (
    <main style={styles.wrap}>
      <header style={styles.header}>
        <span style={{ ...styles.dot, background: statusColor(status) }} />
        <span style={styles.headerTitle}>JARVIS</span>
        <span style={styles.headerStatus}>{statusLabel(status)}</span>
      </header>

      <section style={styles.log}>
        {messages.length === 0 && (
          <p style={styles.empty}>A sus órdenes, señor.</p>
        )}
        {messages.map((m, i) => (
          <div key={i} style={{ ...styles.bubble, ...bubbleStyle(m.role) }}>
            {m.text}
          </div>
        ))}
        {streaming && messages[messages.length - 1]?.role !== "assistant" && (
          <div style={{ ...styles.bubble, ...bubbleStyle("assistant") }}>…</div>
        )}
        <div ref={bottomRef} />
      </section>

      {confirm && (
        <div style={styles.confirmBox}>
          <p style={styles.confirmTitle}>
            Confirmación requerida: <b>{confirm.tool}</b>{" "}
            <span style={{ color: "var(--danger)" }}>({confirm.sensitivity})</span>
          </p>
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

      <footer style={styles.footer}>
        <input
          style={styles.input}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder={status === "online" ? "Escribe a Jarvis…" : "Sin conexión con el Hub"}
          disabled={status !== "online"}
        />
        <button
          style={styles.sendBtn}
          onClick={send}
          disabled={status !== "online" || streaming || !input.trim()}
        >
          ➤
        </button>
      </footer>
    </main>
  );
}

function statusColor(s: Status): string {
  return s === "online" ? "var(--ok)" : s === "connecting" ? "var(--accent)" : "var(--danger)";
}

function statusLabel(s: Status): string {
  return s === "online" ? "en línea" : s === "connecting" ? "conectando…" : "reconectando…";
}

function bubbleStyle(role: Message["role"]): React.CSSProperties {
  if (role === "user") {
    return { alignSelf: "flex-end", background: "#1b3a55", borderColor: "#265078" };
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
  headerTitle: { letterSpacing: "0.25em", fontWeight: 300, color: "var(--accent)" },
  headerStatus: { marginLeft: "auto", color: "var(--muted)", fontSize: "0.8rem" },
  log: {
    flex: 1,
    overflowY: "auto",
    display: "flex",
    flexDirection: "column",
    gap: "0.6rem",
    padding: "1rem",
  },
  empty: { color: "var(--muted)", textAlign: "center", marginTop: "40%" },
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
  confirmActions: { display: "flex", gap: "0.6rem", justifyContent: "flex-end" },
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
    gap: "0.6rem",
    padding: "0.8rem 1rem calc(0.8rem + env(safe-area-inset-bottom))",
    borderTop: "1px solid var(--border)",
    background: "var(--panel)",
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
};
