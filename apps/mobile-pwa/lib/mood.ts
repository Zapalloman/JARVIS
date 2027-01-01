// Pure mood → core parameters, mirroring apps/terminal/src/jarvis_terminal/orb.py.
// The mood is a hidden UI driver only: never rendered as text or labels.

export type Emotion =
  | "calm"
  | "pleased"
  | "amused"
  | "focused"
  | "curious"
  | "concerned"
  | "alert"
  | "apologetic";

export type CoreState = "idle" | "thinking" | "working" | "confirm" | "offline";

export interface CoreParams {
  accent: string;
  outer: string;
  ringPeriods: [number, number, number];
  pulse: number;
  net: number;
  scale: number;
}

export const MOODS: Record<Emotion, CoreParams> = {
  calm: {
    accent: "#4FD1FF",
    outer: "#4FD1FF",
    ringPeriods: [48, 70, 36],
    pulse: 5.0,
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
    pulse: 1.0,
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
    net: 1.0,
    scale: 1.05,
  },
  apologetic: {
    accent: "#7A9BAD",
    outer: "#7A9BAD",
    ringPeriods: [75, 100, 64],
    pulse: 6.0,
    net: 0.2,
    scale: 1.02,
  },
};

function isEmotion(value: string | null): value is Emotion {
  return value !== null && Object.prototype.hasOwnProperty.call(MOODS, value);
}

function cloneParams(p: CoreParams): CoreParams {
  return {
    accent: p.accent,
    outer: p.outer,
    ringPeriods: [p.ringPeriods[0], p.ringPeriods[1], p.ringPeriods[2]],
    pulse: p.pulse,
    net: p.net,
    scale: p.scale,
  };
}

export function coreParams(emotion: string | null, state: CoreState): CoreParams {
  const base = isEmotion(emotion) ? MOODS[emotion] : MOODS.calm;
  const params = cloneParams(base);

  if (state === "thinking" || state === "working") {
    params.ringPeriods = [
      base.ringPeriods[0] / 3,
      base.ringPeriods[1] / 3,
      base.ringPeriods[2] / 3,
    ];
    params.pulse = Math.min(base.pulse, 0.9);
    params.net = 1.0;
  } else if (state === "confirm") {
    params.outer = "#FFB547";
    params.ringPeriods = [base.ringPeriods[0], Infinity, base.ringPeriods[2]];
  }

  if (state === "offline") {
    params.accent = "#334454";
    params.outer = "#334454";
    params.ringPeriods = [Infinity, Infinity, Infinity];
    params.pulse = 6.0;
    params.net = 0.1;
  }

  return params;
}
