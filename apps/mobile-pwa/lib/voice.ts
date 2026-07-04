// Voice support for the PWA (Phase 4.2 slice 2): push-to-talk recording,
// STT/TTS calls to the Hub, and iOS-safe audio playback. Same-origin, like
// lib/gateway.ts. Requires a secure context (HTTPS) for the microphone.

// 44-byte silent WAV. iOS Safari only allows programmatic playback on an
// element that already played inside a user gesture, so primeAudio() plays
// this during the PTT press and playWav() reuses the same element later.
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
  const el = sharedAudio();
  const url = URL.createObjectURL(blob);
  el.src = url;
  el.onended = () => URL.revokeObjectURL(url);
  try {
    await el.play();
  } catch (err) {
    URL.revokeObjectURL(url);
    throw err;
  }
}

export function stopPlayback(): void {
  audioEl?.pause();
}

export function recorderMimeType(): string {
  if (typeof MediaRecorder === "undefined") return "";
  // iOS Safari records audio/mp4 (AAC); Chrome/Firefox webm/opus. The Hub
  // transcodes both to WAV before STT.
  for (const t of ["audio/mp4", "audio/webm;codecs=opus", "audio/webm"]) {
    if (MediaRecorder.isTypeSupported(t)) return t;
  }
  return "";
}

export class VoiceAuthError extends Error {}

export async function transcribe(blob: Blob, token: string): Promise<string> {
  const form = new FormData();
  const ext = blob.type.includes("mp4") ? "mp4" : "webm";
  form.append("audio", blob, `clip.${ext}`);
  const resp = await fetch("/v1/stt/transcribe", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: form,
  });
  if (resp.status === 401) throw new VoiceAuthError("token rechazado");
  if (!resp.ok) throw new Error(`El Hub respondió ${resp.status} al transcribir.`);
  const data = (await resp.json()) as { text: string };
  return data.text.trim();
}

export async function synthesize(text: string, token: string): Promise<Blob> {
  const resp = await fetch("/v1/tts/synthesize", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ text }),
  });
  if (resp.status === 401) throw new VoiceAuthError("token rechazado");
  if (!resp.ok) throw new Error(`El Hub respondió ${resp.status} al sintetizar.`);
  return await resp.blob();
}
