import { describe, expect, it } from "vitest";
import { MOODS, coreParams, type Emotion } from "../lib/mood";

const EXPECTED: Record<
  Emotion,
  {
    accent: string;
    outer: string;
    ringPeriods: [number, number, number];
    pulse: number;
    net: number;
    scale: number;
  }
> = {
  calm: {
    accent: "#4FD1FF",
    outer: "#4FD1FF",
    ringPeriods: [48, 70, 36],
    pulse: 5,
    net: 0.35,
    scale: 1.04,
  },
  pleased: {
    accent: "#7FE3FF",
    outer: "#7FE3FF",
    ringPeriods: [34, 50, 26],
    pulse: 3.4,
    net: 0.6,
    scale: 1.09,
  },
  amused: {
    accent: "#B8F2FF",
    outer: "#7FE3FF",
    ringPeriods: [22, 58, 16],
    pulse: 1.3,
    net: 0.55,
    scale: 1.06,
  },
  focused: {
    accent: "#2EC5FF",
    outer: "#2EC5FF",
    ringPeriods: [14, 18, 10],
    pulse: 1,
    net: 0.9,
    scale: 1.03,
  },
  curious: {
    accent: "#4FF0E0",
    outer: "#4FD1FF",
    ringPeriods: [28, 40, 22],
    pulse: 2.2,
    net: 0.7,
    scale: 1.07,
  },
  concerned: {
    accent: "#5C9DB8",
    outer: "#5C9DB8",
    ringPeriods: [60, 85, 50],
    pulse: 2.8,
    net: 0.3,
    scale: 1.02,
  },
  alert: {
    accent: "#4FD1FF",
    outer: "#FFB547",
    ringPeriods: [10, 13, 8],
    pulse: 0.8,
    net: 1,
    scale: 1.05,
  },
  apologetic: {
    accent: "#7A9BAD",
    outer: "#7A9BAD",
    ringPeriods: [75, 100, 64],
    pulse: 6,
    net: 0.2,
    scale: 1.02,
  },
};

const EMOTIONS = Object.keys(EXPECTED) as Emotion[];

describe("MOODS", () => {
  it("matches the orb.py mood table exactly", () => {
    expect(Object.keys(MOODS).sort()).toEqual([...EMOTIONS].sort());
    for (const emotion of EMOTIONS) {
      expect(MOODS[emotion]).toEqual(EXPECTED[emotion]);
    }
  });
});

describe("coreParams", () => {
  it("returns each mood table row for an idle core", () => {
    for (const emotion of EMOTIONS) {
      expect(coreParams(emotion, "idle")).toEqual(EXPECTED[emotion]);
    }
  });

  it("falls back to calm for null and unknown emotions", () => {
    expect(coreParams(null, "idle")).toEqual(EXPECTED.calm);
    expect(coreParams("unknown", "idle")).toEqual(EXPECTED.calm);
    expect(coreParams("constructor", "idle")).toEqual(EXPECTED.calm);
  });

  it("accelerates rings, caps pulse and opens the net while thinking/working", () => {
    const base = EXPECTED.amused;
    for (const state of ["thinking", "working"] as const) {
      const p = coreParams("amused", state);
      expect(p.accent).toBe(base.accent);
      expect(p.outer).toBe(base.outer);
      expect(p.ringPeriods).toEqual([
        base.ringPeriods[0] / 3,
        base.ringPeriods[1] / 3,
        base.ringPeriods[2] / 3,
      ]);
      expect(p.pulse).toBeCloseTo(Math.min(base.pulse, 0.9));
      expect(p.net).toBe(1);
      expect(p.scale).toBe(base.scale);
    }
  });

  it("does not raise a pulse already below the cap", () => {
    expect(coreParams("alert", "thinking").pulse).toBe(0.8);
  });

  it("turns the outer ring amber and stops the middle ring on confirm", () => {
    const base = EXPECTED.pleased;
    const p = coreParams("pleased", "confirm");
    expect(p.outer).toBe("#FFB547");
    expect(p.accent).toBe(base.accent);
    expect(p.ringPeriods[0]).toBe(base.ringPeriods[0]);
    expect(p.ringPeriods[1]).toBe(Infinity);
    expect(p.ringPeriods[2]).toBe(base.ringPeriods[2]);
    expect(p.pulse).toBe(base.pulse);
    expect(p.net).toBe(base.net);
    expect(p.scale).toBe(base.scale);
  });

  it("dims to slate with still rings and slow pulse when offline", () => {
    const p = coreParams("alert", "offline");
    expect(p.accent).toBe("#334454");
    expect(p.outer).toBe("#334454");
    expect(p.ringPeriods).toEqual([Infinity, Infinity, Infinity]);
    expect(p.pulse).toBe(6);
    expect(p.net).toBe(0.1);
    expect(p.scale).toBe(EXPECTED.alert.scale);
  });
});
