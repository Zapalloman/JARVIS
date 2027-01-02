import { describe, expect, it } from "vitest";
import {
  chatPayload,
  defaultDeviceName,
  isLoopbackHost,
  parseServerEvent,
  readPairCode,
  readPairCodeFromLocation,
} from "../lib/gateway";

describe("parseServerEvent", () => {
  it("parses the valid protocol events", () => {
    expect(parseServerEvent(JSON.stringify({ type: "session", session_id: "s1" }))).toEqual({
      type: "session",
      session_id: "s1",
    });
    expect(parseServerEvent(JSON.stringify({ type: "token", text: "hola" }))).toEqual({
      type: "token",
      text: "hola",
    });
    expect(parseServerEvent(JSON.stringify({ type: "tool_call", tool: "browser" }))).toEqual({
      type: "tool_call",
      tool: "browser",
    });
    expect(
      parseServerEvent(
        JSON.stringify({ type: "done", session_id: "s1", provider: "nim", model: "m" }),
      ),
    ).toEqual({ type: "done", session_id: "s1", provider: "nim", model: "m" });
    expect(
      parseServerEvent(
        JSON.stringify({ type: "attachment", kind: "image", path: "/v1/media/x" }),
      ),
    ).toEqual({ type: "attachment", kind: "image", path: "/v1/media/x" });
    expect(
      parseServerEvent(
        JSON.stringify({
          type: "confirm_request",
          id: "c1",
          tool: "shell",
          sensitivity: "high",
          args: { cmd: "ls" },
        }),
      ),
    ).toEqual({
      type: "confirm_request",
      id: "c1",
      tool: "shell",
      sensitivity: "high",
      args: { cmd: "ls" },
    });
    expect(
      parseServerEvent(JSON.stringify({ type: "error", code: "e", message: "boom" })),
    ).toEqual({ type: "error", code: "e", message: "boom" });
    for (const state of ["thinking", "working", "confirm", "idle"]) {
      expect(parseServerEvent(JSON.stringify({ type: "state", state }))).toEqual({
        type: "state",
        state,
      });
    }
    expect(
      parseServerEvent(
        JSON.stringify({
          type: "mood",
          emotion: "curious",
          valence: 0.5,
          arousal: 0.4,
          intensity: 0.3,
          source: "model",
        }),
      ),
    ).toEqual({
      type: "mood",
      emotion: "curious",
      valence: 0.5,
      arousal: 0.4,
      intensity: 0.3,
      source: "model",
    });
  });

  it("rejects malformed JSON, non-objects, unknown types and missing/wrong fields", () => {
    expect(parseServerEvent("{")).toBeNull();
    expect(parseServerEvent("null")).toBeNull();
    expect(parseServerEvent("[]")).toBeNull();
    expect(parseServerEvent('"hello"')).toBeNull();
    expect(parseServerEvent("42")).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "nope" }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: 1 }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "token" }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "token", text: 1 }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "session", session_id: null }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "tool_call", tool: [] }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "attachment", kind: "image" }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "error", code: "e" }))).toBeNull();
    expect(
      parseServerEvent(JSON.stringify({ type: "confirm_request", id: "c", tool: "t" })),
    ).toBeNull();
    expect(
      parseServerEvent(
        JSON.stringify({ type: "confirm_request", id: "c", tool: "t", sensitivity: "s" }),
      ),
    ).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "state" }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "state", state: "offline" }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ type: "state", state: 1 }))).toBeNull();
  });

  it("handles done.model: null accepted, missing key rejected", () => {
    expect(
      parseServerEvent(
        JSON.stringify({ type: "done", session_id: "s", provider: "p", model: null }),
      ),
    ).toEqual({ type: "done", session_id: "s", provider: "p", model: null });
    expect(
      parseServerEvent(JSON.stringify({ type: "done", session_id: "s", provider: "p" })),
    ).toBeNull();
    expect(
      parseServerEvent(
        JSON.stringify({ type: "done", session_id: "s", provider: "p", model: 3 }),
      ),
    ).toBeNull();
  });

  it("replaces non-object confirm args with an empty object", () => {
    for (const args of [null, "x", 3, [], true]) {
      expect(
        parseServerEvent(
          JSON.stringify({
            type: "confirm_request",
            id: "c",
            tool: "t",
            sensitivity: "s",
            args,
          }),
        ),
      ).toEqual({ type: "confirm_request", id: "c", tool: "t", sensitivity: "s", args: {} });
    }
  });

  it("rejects unknown emotions and invalid mood fields", () => {
    const base = {
      type: "mood",
      emotion: "calm",
      valence: 0,
      arousal: 0,
      intensity: 0,
      source: "rules",
    };
    expect(parseServerEvent(JSON.stringify({ ...base, emotion: "happy" }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ ...base, emotion: 1 }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ ...base, source: null }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ ...base, valence: true }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ ...base, arousal: "0.5" }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ ...base, intensity: null }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ ...base, valence: 1e400 }))).toBeNull();
    expect(parseServerEvent(JSON.stringify({ ...base, arousal: -1e400 }))).toBeNull();
    expect(
      parseServerEvent('{"type":"mood","emotion":"calm","valence":NaN,"arousal":0,"intensity":0,"source":"rules"}'),
    ).toBeNull();
  });

  it("clamps mood valence to [-1,1] and arousal/intensity to [0,1]", () => {
    expect(
      parseServerEvent(
        JSON.stringify({
          type: "mood",
          emotion: "alert",
          valence: 3,
          arousal: -2,
          intensity: 9,
          source: "model",
        }),
      ),
    ).toEqual({
      type: "mood",
      emotion: "alert",
      valence: 1,
      arousal: 0,
      intensity: 1,
      source: "model",
    });
    expect(
      parseServerEvent(
        JSON.stringify({
          type: "mood",
          emotion: "calm",
          valence: -5,
          arousal: 5,
          intensity: -5,
          source: "rules",
        }),
      ),
    ).toEqual({
      type: "mood",
      emotion: "calm",
      valence: -1,
      arousal: 1,
      intensity: 0,
      source: "rules",
    });
  });
});

describe("readPairCode", () => {
  it("reads a valid pairing code from the fragment", () => {
    expect(readPairCode("#pair=ABCD2345")).toBe("ABCD2345");
    expect(readPairCode("#pair=abcd-2345")).toBe("abcd-2345");
    expect(readPairCode("#pair=ABCD")).toBe("ABCD");
    expect(readPairCode("#pair=1234567890123456")).toBe("1234567890123456");
  });

  it("rejects empty, other keys, empty code, too long and bad characters", () => {
    expect(readPairCode("")).toBeNull();
    expect(readPairCode("#")).toBeNull();
    expect(readPairCode("#foo=1")).toBeNull();
    expect(readPairCode("#pair=")).toBeNull();
    expect(readPairCode("#pair=ABC")).toBeNull();
    expect(readPairCode("#pair=12345678901234567")).toBeNull();
    expect(readPairCode("#pair=AB(CD")).toBeNull();
    expect(readPairCode("#pair=AB CD")).toBeNull();
    expect(readPairCode("#pair=ABCD&x=1")).toBeNull();
  });
});

describe("chatPayload", () => {
  it("opts in to mood events on every chat turn", () => {
    expect(chatPayload("hola", "sess-1", "es")).toEqual({
      type: "chat",
      text: "hola",
      session_id: "sess-1",
      language: "es",
      mood: true,
    });
    expect(chatPayload("hi", null, null)).toEqual({
      type: "chat",
      text: "hi",
      session_id: null,
      language: null,
      mood: true,
    });
  });
});

describe("defaultDeviceName", () => {
  it("names the device from the user agent", () => {
    const mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15";
    const iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15";
    expect(defaultDeviceName(mac)).toBe("Mac");
    expect(defaultDeviceName(iphone)).toBe("iPhone");
    expect(defaultDeviceName("Mozilla/5.0 (Linux; Android 15)")).toBe("Android");
    expect(defaultDeviceName("curl/8")).toBe("navegador");
  });
});

describe("isLoopbackHost", () => {
  it("is true only on the Hub itself", () => {
    expect(isLoopbackHost("127.0.0.1")).toBe(true);
    expect(isLoopbackHost("localhost")).toBe(true);
    expect(isLoopbackHost("my-mac.tailnet.ts.net")).toBe(false);
  });
});

describe("readPairCodeFromLocation", () => {
  it("prefers the query, falls back to the fragment, rejects junk", () => {
    expect(readPairCodeFromLocation("?pair=ABCD2345", "")).toBe("ABCD2345");
    expect(readPairCodeFromLocation("", "#pair=ABCD2345")).toBe("ABCD2345");
    expect(readPairCodeFromLocation("?x=1&pair=WXYZ9876", "#pair=ABCD2345")).toBe("WXYZ9876");
    expect(readPairCodeFromLocation("?pair=<script>", "")).toBeNull();
    expect(readPairCodeFromLocation("?pair=", "#pair=ABCD2345")).toBeNull();
    expect(readPairCodeFromLocation("", "")).toBeNull();
  });
});
