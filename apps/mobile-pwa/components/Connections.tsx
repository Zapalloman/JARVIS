"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import NeuralBackground from "@/components/NeuralBackground";
import {
  type CatalogItem,
  type Connection,
  type ConnStatus,
  UnauthorizedError,
  addConnection,
  checkConnection,
  listConnections,
  removeConnection,
  startSignIn,
} from "@/lib/connections";

// "Conexiones": the services Jarvis uses on the owner's behalf. Signing in
// happens in BrowserOS on the Hub; this screen lists, adds and checks.

const COLORS: Record<string, string> = {
  gmail: "#e8574a",
  outlook: "#3a8ee6",
  google_calendar: "#3f9b6b",
  canvas: "#d9534f",
  moodle: "#e38b2c",
  youtube: "#e54848",
  spotify: "#2fbf63",
  whatsapp: "#35b56a",
  instagram: "#c8508f",
  x: "#9aa6b6",
  linkedin: "#3b7fc4",
  notion: "#c9ced6",
  github: "#b29df0",
  custom: "#4fc1ff",
};

const STATUS: Record<
  ConnStatus | "checking",
  { text: string; fg: string; bg: string; bd: string; action: string; primary: boolean }
> = {
  signed_in: { text: "Conectada", fg: "#62d196", bg: "#0f2219", bd: "#1f4a33", action: "Comprobar", primary: false },
  signed_out: { text: "Sesión vencida", fg: "#f0b45a", bg: "#2a1f0e", bd: "#5c4316", action: "Reconectar", primary: true },
  never: { text: "Sin conectar", fg: "#9aa6b6", bg: "#151c27", bd: "#253041", action: "Conectar", primary: true },
  unknown: { text: "No se pudo comprobar", fg: "#9aa6b6", bg: "#151c27", bd: "#253041", action: "Conectar", primary: true },
  waiting: { text: "Esperando inicio de sesión…", fg: "#4fc1ff", bg: "#0d1a26", bd: "#1c3a52", action: "", primary: false },
  checking: { text: "Comprobando…", fg: "#9aa6b6", bg: "#151c27", bd: "#253041", action: "", primary: false },
};

function mono(name: string): string {
  const words = name.replace(/[^\p{L} ]/gu, " ").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return "·";
  return (words.length > 1 ? words[0][0] + words[1][0] : words[0].slice(0, 2)).toUpperCase();
}

function Monogram({ service, name, size }: { service: string; name: string; size: number }) {
  const color = COLORS[service] ?? "#4fc1ff";
  return (
    <span
      aria-hidden="true"
      style={{
        width: size,
        height: size,
        flex: "none",
        borderRadius: 10,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
        fontSize: size > 36 ? 14 : 12,
        fontWeight: 600,
        color,
        background: `${color}1f`,
        border: `1px solid ${color}55`,
      }}
    >
      {service === "custom" && name === "Otro sitio" ? "+" : mono(name)}
    </span>
  );
}

function Icon({ d, size = 18, className }: { d: string[]; size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      style={{ flex: "none" }}
    >
      {d.map((p) => (
        <path key={p} d={p} />
      ))}
    </svg>
  );
}

const I = {
  back: ["m15 18-6-6 6-6"],
  refresh: ["M21 12a9 9 0 1 1-2.64-6.36", "M21 3v6h-6"],
  x: ["M18 6 6 18", "M6 6l12 12"],
  plus: ["M12 5v14", "M5 12h14"],
  warn: ["M12 9v4", "M12 17h.01", "M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"],
  search: ["M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z", "m20 20-3.5-3.5"],
  screen: ["M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z", "M8 21h8", "M12 18v3"],
  lock: ["M6 11h12a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2z", "M8 11V7a4 4 0 0 1 8 0v4"],
};

export default function Connections({
  token,
  onBack,
  onUnpaired,
}: {
  token: string;
  onBack: () => void;
  onUnpaired: () => void;
}) {
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [conns, setConns] = useState<Connection[]>([]);
  const [checking, setChecking] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [query, setQuery] = useState("");
  const [draft, setDraft] = useState<CatalogItem | null>(null);
  const [draftLabel, setDraftLabel] = useState("");
  const [draftUrl, setDraftUrl] = useState("");
  const [busyAdd, setBusyAdd] = useState(false);

  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof UnauthorizedError) onUnpaired();
      else setError(e instanceof Error ? e.message : String(e));
    },
    [onUnpaired],
  );

  const refresh = useCallback(async () => {
    try {
      const data = await listConnections(token);
      setCatalog(data.catalog);
      setConns(data.connections);
      setLoaded(true);
    } catch (e) {
      fail(e);
    }
  }, [token, fail]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // While a sign-in waits on the Hub, poll until it resolves.
  const anyWaiting = conns.some((c) => c.status === "waiting");
  useEffect(() => {
    if (!anyWaiting) return;
    const t = setInterval(() => void refresh(), 3000);
    return () => clearInterval(t);
  }, [anyWaiting, refresh]);

  const setOne = (c: Connection) => setConns((cs) => cs.map((x) => (x.id === c.id ? c : x)));

  const check = useCallback(
    async (id: string) => {
      setChecking((s) => new Set(s).add(id));
      try {
        setOne(await checkConnection(token, id));
      } catch (e) {
        fail(e);
      } finally {
        setChecking((s) => {
          const n = new Set(s);
          n.delete(id);
          return n;
        });
      }
    },
    [token, fail],
  );

  const signIn = useCallback(
    async (id: string) => {
      try {
        setOne(await startSignIn(token, id));
      } catch (e) {
        fail(e);
      }
    },
    [token, fail],
  );

  const checkAll = async () => {
    for (const c of conns) {
      if (c.status !== "waiting") await check(c.id);
    }
  };

  const remove = async (id: string) => {
    try {
      await removeConnection(token, id);
      setConns((cs) => cs.filter((c) => c.id !== id));
    } catch (e) {
      fail(e);
    }
  };

  const pick = (t: CatalogItem) => {
    const count = conns.filter((c) => c.service === t.id).length;
    setDraft(t);
    setDraftLabel(t.id === "custom" ? "" : count ? `${t.name} ${count + 1}` : t.name);
    setDraftUrl("");
  };

  const confirmAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft || busyAdd) return;
    setBusyAdd(true);
    try {
      const added = await addConnection(token, draft.id, draftLabel.trim(), draftUrl.trim());
      setConns((cs) => [...cs, added]);
      setDraft(null);
      setQuery("");
      await signIn(added.id);
    } catch (err) {
      fail(err);
    } finally {
      setBusyAdd(false);
    }
  };

  const active = conns.filter((c) => c.status === "signed_in").length;
  const expired = conns.filter((c) => c.status === "signed_out");
  const pct = conns.length ? Math.round((active / conns.length) * 100) : 0;
  const allChecking = checking.size > 0;

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const byCat = new Map<string, CatalogItem[]>();
    for (const t of catalog) {
      if (q && !t.name.toLowerCase().includes(q) && t.id !== "custom") continue;
      byCat.set(t.category, [...(byCat.get(t.category) ?? []), t]);
    }
    return [...byCat.entries()];
  }, [catalog, query]);

  return (
    <div style={s.root}>
      <NeuralBackground />
      <main style={s.wrap}>
        <div style={s.topbar}>
          <button type="button" className="jv-btn jv-ghost" style={s.iconBtn} onClick={onBack} aria-label="Volver al chat">
            <Icon d={I.back} />
          </button>
          <span style={s.kicker}>JARVIS · CONFIGURACIÓN</span>
        </div>

        <header style={s.header}>
          <div style={s.titleBlock}>
            <h1 style={s.h1}>Conexiones</h1>
            <p style={s.lead}>
              Inicia sesión una vez en cada servicio que Jarvis usará por ti. Jarvis reutiliza la
              sesión del navegador: nunca ve ni guarda tus contraseñas.
            </p>
          </div>
          <div className="jv-glass" style={s.summary}>
            <div style={s.summaryText}>
              <div>
                <span style={s.bigNum}>{active}</span>
                <span style={s.muted}> de {conns.length} activas</span>
              </div>
              <div style={s.track}>
                <div style={{ ...s.fill, width: `${pct}%` }} />
              </div>
            </div>
            <button
              type="button"
              className="jv-btn jv-ghost"
              style={s.secondaryBtn}
              onClick={() => void checkAll()}
              disabled={allChecking || !conns.length}
            >
              <Icon d={I.refresh} size={16} className={allChecking ? "jv-spin" : undefined} />
              {allChecking ? "Comprobando…" : "Comprobar todo"}
            </button>
          </div>
        </header>

        {error && (
          <div role="alert" style={s.error}>
            <span style={{ flex: 1 }}>{error}</span>
            <button type="button" className="jv-btn" style={s.linkBtn} onClick={() => setError(null)}>
              Cerrar
            </button>
          </div>
        )}

        {expired.length > 0 && (
          <div style={s.banner}>
            <span style={{ color: "#f0b45a", display: "inline-flex" }}>
              <Icon d={I.warn} size={20} />
            </span>
            <span style={{ flex: "1 1 260px" }}>
              {expired.length === 1
                ? `La sesión de ${expired[0].label} venció. Jarvis no podrá usarla hasta que vuelvas a entrar.`
                : `${expired.length} sesiones vencieron: ${expired.map((c) => c.label).join(", ")}.`}
            </span>
            <button
              type="button"
              className="jv-btn"
              style={s.amberBtn}
              onClick={() => expired.forEach((c) => void signIn(c.id))}
            >
              Reconectar ahora
            </button>
          </div>
        )}

        <section aria-labelledby="mine" style={s.section}>
          <h2 id="mine" style={s.h2}>
            Tus cuentas
          </h2>
          {loaded && conns.length === 0 && (
            <p style={s.muted}>Todavía no agregaste servicios. Elige abajo los que Jarvis usará.</p>
          )}
          <div style={s.cards}>
            {conns.map((c) => {
              const state: ConnStatus | "checking" = checking.has(c.id) ? "checking" : c.status;
              const st = STATUS[state];
              const busy = state === "waiting" || state === "checking";
              return (
                <article
                  key={c.id}
                  className="jv-glass"
                  style={{
                    ...s.card,
                    borderColor: state === "signed_out" ? "#5c4316" : state === "waiting" ? "#1c3a52" : undefined,
                  }}
                >
                  <div style={s.row}>
                    <Monogram
                      service={c.service}
                      name={c.service === "custom" ? c.label : (catalog.find((t) => t.id === c.service)?.name ?? c.label)}
                      size={44}
                    />
                    <div style={s.cardText}>
                      <div style={s.cardTitle}>{c.label}</div>
                      <div style={s.host}>{c.host}</div>
                    </div>
                    <button
                      type="button"
                      className="jv-btn jv-ghost"
                      style={s.iconBtnFlat}
                      onClick={() => void remove(c.id)}
                      aria-label={`Quitar ${c.label}`}
                    >
                      <Icon d={I.x} />
                    </button>
                  </div>
                  <div style={{ ...s.row, justifyContent: "space-between" }}>
                    <span style={{ ...s.chip, color: st.fg, background: st.bg, borderColor: st.bd }}>
                      <span
                        aria-hidden="true"
                        className={busy ? "jv-pulse" : undefined}
                        style={{ ...s.dot, background: st.fg }}
                      />
                      {st.text}
                    </span>
                    {!busy && (
                      <button
                        type="button"
                        className="jv-btn"
                        style={st.primary ? s.primaryBtn : s.secondaryBtn}
                        onClick={() => void (state === "signed_in" ? check(c.id) : signIn(c.id))}
                      >
                        {st.action}
                      </button>
                    )}
                  </div>
                  {state === "waiting" && (
                    <div style={s.hint}>
                      <span style={{ color: "#4fc1ff", display: "inline-flex", marginTop: 2 }}>
                        <Icon d={I.screen} size={16} />
                      </span>
                      <span>
                        Se abrió el inicio de sesión en BrowserOS, en el equipo de Jarvis. Entra con
                        tu gestor de contraseñas, passkey o 2FA; Jarvis lo detecta solo.
                      </span>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </section>

        <section aria-labelledby="add" style={s.section}>
          <div style={{ ...s.row, flexWrap: "wrap", justifyContent: "space-between" }}>
            <h2 id="add" style={s.h2}>
              Agregar servicio
            </h2>
            <label className="jv-glass" style={s.search}>
              <span style={{ color: "#8b97a8", display: "inline-flex" }}>
                <Icon d={I.search} size={16} />
              </span>
              <span style={s.srOnly}>Buscar servicio</span>
              <input
                type="search"
                className="jv-input"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Buscar: Outlook, Canvas, WhatsApp…"
                style={s.searchInput}
              />
            </label>
          </div>

          {draft && (
            <form onSubmit={(e) => void confirmAdd(e)} className="jv-glass" style={s.form}>
              <div style={s.row}>
                <Monogram service={draft.id} name={draft.name} size={36} />
                <div style={s.cardTitle}>Agregar {draft.name}</div>
              </div>
              <div style={s.formFields}>
                <label style={s.field}>
                  Nombre de esta cuenta
                  <input
                    className="jv-input"
                    value={draftLabel}
                    onChange={(e) => setDraftLabel(e.target.value)}
                    placeholder={draft.id === "custom" ? "Ej. Portal de la universidad" : draft.name}
                    style={s.input}
                  />
                  <span style={s.help}>Puedes tener varias cuentas del mismo servicio.</span>
                </label>
                {draft.needs_base_url && (
                  <label style={s.field}>
                    {draft.id === "custom" ? "Dirección del sitio" : `Dirección de tu ${draft.name}`}
                    <input
                      className="jv-input"
                      value={draftUrl}
                      onChange={(e) => setDraftUrl(e.target.value)}
                      placeholder={
                        draft.id === "custom"
                          ? "https://…"
                          : draft.id === "moodle"
                            ? "aula.tu-institucion.cl"
                            : "tu-institucion.instructure.com"
                      }
                      required
                      style={{ ...s.input, fontFamily: "ui-monospace, Menlo, monospace" }}
                    />
                  </label>
                )}
              </div>
              <div style={{ ...s.row, flexWrap: "wrap" }}>
                <button type="submit" className="jv-btn" style={s.primaryBtn} disabled={busyAdd}>
                  {busyAdd ? "Agregando…" : "Agregar y conectar"}
                </button>
                <button type="button" className="jv-btn jv-ghost" style={s.secondaryBtn} onClick={() => setDraft(null)}>
                  Cancelar
                </button>
              </div>
            </form>
          )}

          {groups.map(([category, items]) => (
            <div key={category} style={s.group}>
              <div style={s.kicker}>{category.toUpperCase()}</div>
              <div style={s.tiles}>
                {items.map((t) => {
                  const count = conns.filter((c) => c.service === t.id).length;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      className="jv-btn jv-glass jv-tile"
                      style={s.tile}
                      onClick={() => pick(t)}
                    >
                      <Monogram service={t.id} name={t.name} size={32} />
                      <span style={{ flex: 1, fontWeight: 500 }}>{t.name}</span>
                      {count > 0 && <span style={s.help}>{count === 1 ? "1 cuenta" : `${count} cuentas`}</span>}
                      <span style={{ color: "#4fc1ff", display: "inline-flex" }}>
                        <Icon d={I.plus} size={16} />
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </section>

        <footer style={s.footer}>
          <span style={{ display: "inline-flex", marginTop: 2 }}>
            <Icon d={I.lock} size={16} />
          </span>
          <span>
            Tu lista se guarda solo en el equipo de Jarvis. Para comprobar una sesión, Jarvis abre el
            servicio en una pestaña de fondo, lee si cayó en la pantalla de inicio de sesión y la
            cierra. Nunca hace clic ni escribe por ti.
          </span>
        </footer>
      </main>
    </div>
  );
}

const mono_ = "ui-monospace, SFMono-Regular, Menlo, monospace";

const s: Record<string, React.CSSProperties> = {
  root: { position: "relative", minHeight: "100dvh", background: "var(--bg)", overflowX: "hidden" },
  wrap: {
    position: "relative",
    zIndex: 1,
    maxWidth: 1080,
    margin: "0 auto",
    padding: "20px 16px 56px",
    display: "flex",
    flexDirection: "column",
    gap: 32,
  },
  topbar: { display: "flex", alignItems: "center", gap: 14 },
  kicker: { fontFamily: mono_, fontSize: 12, letterSpacing: "0.12em", color: "#8b97a8" },
  header: { display: "flex", flexWrap: "wrap", alignItems: "flex-end", justifyContent: "space-between", gap: 20 },
  titleBlock: { display: "flex", flexDirection: "column", gap: 10, flex: "1 1 420px" },
  h1: { fontSize: 38, fontWeight: 600, letterSpacing: "-0.02em", color: "#eef3f8" },
  lead: { fontSize: 16, lineHeight: 1.55, color: "#9aa6b6", maxWidth: 600 },
  summary: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16, borderRadius: 14, padding: "14px 18px" },
  summaryText: { display: "flex", flexDirection: "column", gap: 8, minWidth: 170 },
  bigNum: { fontSize: 28, fontWeight: 600, color: "#eef3f8" },
  muted: { fontSize: 15, color: "#9aa6b6" },
  track: { height: 6, background: "#1d2635", borderRadius: 999, overflow: "hidden" },
  fill: { height: "100%", background: "var(--ok)", borderRadius: 999, transition: "width .4s" },
  error: {
    display: "flex",
    alignItems: "center",
    gap: 12,
    padding: "12px 16px",
    borderRadius: 12,
    background: "#2a1214",
    border: "1px solid #5c2328",
    color: "#ffc2c2",
    fontSize: 14,
  },
  banner: {
    display: "flex",
    flexWrap: "wrap",
    alignItems: "center",
    gap: "12px 16px",
    padding: "14px 18px",
    borderRadius: 12,
    background: "#2a1f0e",
    border: "1px solid #5c4316",
    color: "#f6d9a8",
    fontSize: 15,
  },
  section: { display: "flex", flexDirection: "column", gap: 16 },
  h2: { fontSize: 18, fontWeight: 600, color: "#eef3f8" },
  cards: { display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(300px, 100%), 1fr))", gap: 14 },
  card: { display: "flex", flexDirection: "column", gap: 16, padding: 18, borderRadius: 14 },
  row: { display: "flex", alignItems: "center", gap: 12 },
  cardText: { display: "flex", flexDirection: "column", gap: 3, flex: 1, minWidth: 0 },
  cardTitle: { fontSize: 16, fontWeight: 600, color: "#eef3f8", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" },
  host: { fontFamily: mono_, fontSize: 12, color: "#8b97a8", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" },
  chip: {
    display: "inline-flex",
    alignItems: "center",
    gap: 8,
    height: 28,
    padding: "0 12px",
    borderRadius: 999,
    fontSize: 13,
    fontWeight: 500,
    border: "1px solid",
  },
  dot: { width: 8, height: 8, borderRadius: 999 },
  hint: {
    display: "flex",
    gap: 10,
    alignItems: "flex-start",
    padding: 12,
    borderRadius: 10,
    background: "#0d1a26",
    border: "1px solid #1c3a52",
    fontSize: 13,
    lineHeight: 1.5,
    color: "#a9d8f5",
  },
  iconBtn: {
    width: 44,
    height: 44,
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 12,
    border: "1px solid var(--border)",
    background: "rgba(17,23,34,0.82)",
    color: "var(--text)",
  },
  iconBtnFlat: {
    width: 44,
    height: 44,
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 10,
    border: 0,
    background: "transparent",
    color: "#8b97a8",
  },
  primaryBtn: {
    height: 40,
    padding: "0 16px",
    borderRadius: 10,
    border: 0,
    background: "var(--accent)",
    color: "#04121c",
    fontSize: 14,
    fontWeight: 600,
  },
  secondaryBtn: {
    display: "inline-flex",
    alignItems: "center",
    gap: 8,
    height: 40,
    padding: "0 14px",
    borderRadius: 10,
    border: "1px solid #2a3547",
    background: "transparent",
    color: "var(--text)",
    fontSize: 14,
  },
  amberBtn: {
    height: 40,
    padding: "0 16px",
    borderRadius: 10,
    border: 0,
    background: "#f0b45a",
    color: "#1a1205",
    fontSize: 14,
    fontWeight: 600,
  },
  linkBtn: { border: 0, background: "transparent", color: "#ffc2c2", textDecoration: "underline", fontSize: 14 },
  search: { display: "flex", alignItems: "center", gap: 10, height: 44, padding: "0 14px", borderRadius: 10, flex: "0 1 320px" },
  searchInput: { flex: 1, minWidth: 0, height: 40, border: 0, background: "transparent", color: "var(--text)", fontSize: 14, outline: "none" },
  srOnly: { position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" },
  form: { display: "flex", flexDirection: "column", gap: 16, padding: 20, borderRadius: 14, borderColor: "#2a4a63" },
  formFields: { display: "flex", flexWrap: "wrap", gap: 16 },
  field: { display: "flex", flexDirection: "column", gap: 6, flex: "1 1 260px", fontSize: 13, color: "#9aa6b6" },
  input: {
    height: 44,
    padding: "0 12px",
    borderRadius: 10,
    border: "1px solid #2a3547",
    background: "#0d121a",
    color: "#eef3f8",
    fontSize: 15,
  },
  help: { fontSize: 12, color: "#8b97a8" },
  group: { display: "flex", flexDirection: "column", gap: 10 },
  tiles: { display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(200px, 100%), 1fr))", gap: 10 },
  tile: {
    display: "flex",
    alignItems: "center",
    gap: 12,
    minHeight: 56,
    padding: "8px 12px",
    borderRadius: 12,
    color: "var(--text)",
    textAlign: "left",
    fontSize: 14,
  },
  footer: {
    display: "flex",
    alignItems: "flex-start",
    gap: 10,
    paddingTop: 12,
    borderTop: "1px solid var(--border)",
    fontSize: 13,
    lineHeight: 1.55,
    color: "#8b97a8",
  },
};
