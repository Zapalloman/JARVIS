"use client";

import { useState } from "react";
import { pairDevice, setToken } from "@/lib/gateway";

export default function Pairing({ onPaired }: { onPaired: () => void }) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("iphone");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const result = await pairDevice(code.trim(), name.trim() || "movil");
      setToken(result.token);
      onPaired();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={styles.wrap}>
      <h1 style={styles.title}>Jarvis</h1>
      <p style={styles.hint}>
        Corre <code>jarvis pair</code> en el Hub e ingresa el código.
      </p>
      <form onSubmit={submit} style={styles.form}>
        <input
          style={styles.input}
          value={code}
          onChange={(e) => setCode(e.target.value)}
          placeholder="XXXX-XXXX"
          autoCapitalize="characters"
          autoCorrect="off"
          autoComplete="one-time-code"
          required
        />
        <input
          style={styles.input}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="nombre del dispositivo"
        />
        <button style={styles.button} disabled={busy || !code.trim()}>
          {busy ? "Emparejando…" : "Emparejar"}
        </button>
      </form>
      {error && <p style={styles.error}>{error}</p>}
    </main>
  );
}

const styles: Record<string, React.CSSProperties> = {
  wrap: {
    minHeight: "100dvh",
    display: "flex",
    flexDirection: "column",
    justifyContent: "center",
    alignItems: "center",
    gap: "1rem",
    padding: "2rem",
  },
  title: { fontSize: "2rem", fontWeight: 300, letterSpacing: "0.3em", color: "var(--accent)" },
  hint: { color: "var(--muted)", fontSize: "0.9rem", textAlign: "center" },
  form: { display: "flex", flexDirection: "column", gap: "0.75rem", width: "100%", maxWidth: 320 },
  input: {
    padding: "0.9rem 1rem",
    borderRadius: 10,
    border: "1px solid var(--border)",
    background: "var(--panel)",
    color: "var(--text)",
    textAlign: "center",
    fontSize: "1.05rem",
  },
  button: {
    padding: "0.9rem 1rem",
    borderRadius: 10,
    border: "none",
    background: "var(--accent)",
    color: "#04121f",
    fontWeight: 600,
  },
  error: { color: "var(--danger)", fontSize: "0.9rem", textAlign: "center", maxWidth: 320 },
};
