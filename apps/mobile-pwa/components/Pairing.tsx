"use client";

import { useEffect, useRef, useState } from "react";
import {
  defaultDeviceName,
  isLoopbackHost,
  pairDevice,
  readPairCodeFromLocation,
  setToken,
} from "@/lib/gateway";

export default function Pairing({ onPaired }: { onPaired: () => void }) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [onHub, setOnHub] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const autoTriedRef = useRef(false);

  async function pairWith(codeToUse: string, nameToUse: string) {
    setError(null);
    setBusy(true);
    try {
      const result = await pairDevice(codeToUse, nameToUse);
      setToken(result.token);
      onPaired();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    void pairWith(code.trim(), name.trim() || defaultDeviceName(navigator.userAgent));
  }

  useEffect(() => {
    if (autoTriedRef.current) return;
    autoTriedRef.current = true;
    setName(defaultDeviceName(navigator.userAgent));
    setOnHub(isLoopbackHost(window.location.hostname));
    const linkCode = readPairCodeFromLocation(window.location.search, window.location.hash);
    if (!linkCode) return;
    // Strip the code from the address bar and history before using it.
    window.history.replaceState(null, "", window.location.pathname);
    void pairWith(linkCode, "este Mac");
    // Pair once on mount when arriving from a pairing link.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <main style={styles.wrap}>
      <h1 style={styles.title}>Jarvis</h1>
      {onHub ? (
        <p style={styles.hint}>
          En este Mac abre el ícono <strong>Jarvis</strong> (o corre <code>jarvis app</code>) y
          entrarás ya emparejado. No hace falta código.
        </p>
      ) : (
        <p style={styles.hint}>
          En tu Mac corre <code>jarvis pair</code> e ingresa aquí el código.
        </p>
      )}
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
