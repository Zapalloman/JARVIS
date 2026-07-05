// Voice support for the PWA (Phase 4.2 slice 2 + 4.2.1): push-to-talk
// recording, STT/TTS calls to the Hub, sentence-level speech streaming and
// iOS-safe audio playback. Same-origin, like lib/gateway.ts. Requires a
// secure context (HTTPS) for the microphone.

// 44-byte silent WAV. iOS Safari only allows programmatic playback on an
// element that already played inside a user gesture, so primeAudio() plays
// this during the PTT press and the speech queue reuses the same element.
const SILENT_WAV =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";

let audioEl: HTMLAudioElement | null = null;

function sharedAudio(): HTMLAudioElement {
  if (!audioEl) audioEl = new Audio();
  return audioEl;
}

export function primeAudio(): void {
  // Call inside a user gesture (PTT pointerdown).
  const el = sharedAudio();
  el.src = SILENT_WAV;
  void el.play().catch(() => {});
}

export async function playWav(blob: Blob): Promise<void> {
  // Resolves when playback *finishes* (or is paused/stopped), so the speech
  // queue can chain sentences back to back on the one unlocked element.
  const el = sharedAudio();
  const url = URL.createObjectURL(blob);
  el.src = url;
  await new Promise<void>((resolve, reject) => {
    const settle = () => {
      URL.revokeObjectURL(url);
      el.onended = null;
      el.onpause = null;
      resolve();
    };
    // "pause" also fires at natural end-of-playback, and on stopPlayback().
    el.onended = settle;
    el.onpause = settle;
    el.play().catch((err) => {
      URL.revokeObjectURL(url);
      el.onended = null;
      el.onpause = null;
      reject(err instanceof Error ? err : new Error(String(err)));
    });
  });
}

export function stopPlayback(): void {
  audioEl?.pause();
}

// ── sentence streaming (4.2.1 #2) ───────────────────────────────────────────
// Synthesis runs in parallel (one fetch per sentence, fired as soon as the
// sentence completes in the token stream); playback drains strictly in order
// on the shared element. A generation counter cancels everything on demand.

let speechQueue: Promise<Blob | null>[] = [];
let speechGeneration = 0;
let draining = false;

export function enqueueSpeech(
  text: string,
  token: string,
  language: string | null,
  onError: (err: unknown) => void,
): void {
  const cleaned = stripForTts(text);
  if (!cleaned) return;
  const gen = speechGeneration;
  speechQueue.push(
    synthesize(cleaned, token, language).catch((err) => {
      onError(err);
      return null;
    }),
  );
  void drainSpeech(gen);
}

export function clearSpeech(): void {
  speechGeneration++;
  speechQueue = [];
  stopPlayback();
}

async function drainSpeech(gen: number): Promise<void> {
  if (draining) return;
  draining = true;
  try {
    while (speechQueue.length > 0 && gen === speechGeneration) {
      const blob = await speechQueue.shift()!;
      if (gen !== speechGeneration) return;
      if (blob) await playWav(blob).catch(() => {});
    }
  } finally {
    draining = false;
  }
}

// Same sentence-slicing rules as the TUI (apps/tui voice.py): a `.` is only
// a terminator when NOT between two digits, so Spanish numbers ("76.829,60")
// don't fragment mid-figure.
const SENTENCE_RE = /[^!?\n]*?(?:(?<!\d)\.(?!\d)|[!?\n])+/g;
const MARKDOWN_RE = /[`*_]+/g;
const THOUSANDS_DOT_RE = /(\d)\.(\d)/g;

export function extractSentences(buffer: string): { sentences: string[]; rest: string } {
  const sentences: string[] = [];
  let pos = 0;
  SENTENCE_RE.lastIndex = 0;
  for (const m of buffer.matchAll(SENTENCE_RE)) {
    const s = m[0].trim();
    if (s) sentences.push(s);
    pos = (m.index ?? 0) + m[0].length;
  }
  return { sentences, rest: buffer.slice(pos) };
}

export function stripForTts(text: string): string {
  let out = text.replace(MARKDOWN_RE, "");
  // Collapse thousands dots repeatedly so "1.234.567" → "1234567".
  let prev: string | null = null;
  while (out !== prev) {
    prev = out;
    out = out.replace(THOUSANDS_DOT_RE, "$1$2");
  }
  return out.trim();
}

// ── microphone ──────────────────────────────────────────────────────────────

export function recorderMimeType(): string {
  if (typeof MediaRecorder === "undefined") return "";
  // iOS Safari records audio/mp4 (AAC); Chrome/Firefox webm/opus. The Hub
  // transcodes both to WAV before STT.
  for (const t of ["audio/mp4", "audio/webm;codecs=opus", "audio/webm"]) {
    if (MediaRecorder.isTypeSupported(t)) return t;
  }
  return "";
}

export async function primeMicPermission(): Promise<void> {
  // 4.2.1 #4: iOS re-prompts standalone PWAs for the mic on every launch
  // (WebKit limitation, no web-side fix). Asking at app open beats asking
  // mid-PTT, where the prompt eats the start of the recording. Best-effort:
  // a denial here still leaves the in-gesture PTT path as fallback.
  if (!window.matchMedia("(display-mode: standalone)").matches) return;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((t) => t.stop());
  } catch {
    // Denied or gesture-required — the PTT press will ask again.
  }
}

// ── Hub endpoints ───────────────────────────────────────────────────────────

export class VoiceAuthError extends Error {}

export interface TranscribeResult {
  text: string;
  language: string | null;
}

export async function transcribe(
  blob: Blob,
  token: string,
  language?: string,
): Promise<TranscribeResult> {
  const form = new FormData();
  const ext = blob.type.includes("mp4") ? "mp4" : "webm";
  form.append("audio", blob, `clip.${ext}`);
  if (language) form.append("language", language);
  const resp = await fetch("/v1/stt/transcribe", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: form,
  });
  if (resp.status === 401) throw new VoiceAuthError("token rechazado");
  if (!resp.ok) throw new Error(`El Hub respondió ${resp.status} al transcribir.`);
  const data = (await resp.json()) as { text: string; language?: string | null };
  return { text: data.text.trim(), language: data.language ?? null };
}

export async function synthesize(
  text: string,
  token: string,
  language: string | null = null,
): Promise<Blob> {
  const resp = await fetch("/v1/tts/synthesize", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    // The Hub defaults language to "es"; passing the STT-detected code keeps
    // voice parity with the host (bm_daniel for EN, not the es placeholder).
    body: JSON.stringify(language ? { text, language } : { text }),
  });
  if (resp.status === 401) throw new VoiceAuthError("token rechazado");
  if (!resp.ok) throw new Error(`El Hub respondió ${resp.status} al sintetizar.`);
  return await resp.blob();
}
