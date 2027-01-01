"use client";

import React from "react";
import { coreParams, type CoreState } from "@/lib/mood";

// Jarvis's animated core: pure SVG + CSS, decorative only. Mirrors the
// terminal orb's geometry/mood rules (orb.py) without ever exposing the mood
// as text, label, title or aria content.

const CENTER = 210;
const RING_RADII: [number, number, number] = [190, 150, 114];
const CORE_BASE_RADIUS = 33;

function rng(seed: number): () => number {
  let s = seed;
  return () => {
    s = (s * 16807) % 2147483647;
    return (s - 1) / 2147483646;
  };
}

interface Node {
  x: number;
  y: number;
  r: number;
}

interface Edge {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  threshold: number;
}

function buildNetwork(): { nodes: Node[]; edges: Edge[] } {
  const r = rng(7);
  const nodes: Node[] = [];
  for (let i = 0; i < 24; i++) {
    const angle = (i / 24) * Math.PI * 2 + (r() - 0.5) * 0.28;
    const radius = 40 + r() * 58;
    nodes.push({
      x: CENTER + Math.cos(angle) * radius,
      y: CENTER + Math.sin(angle) * radius,
      r: 1.1 + r() * 1.5,
    });
  }

  const keys = new Set<string>();
  for (let i = 0; i < nodes.length; i++) {
    const nearest = nodes
      .map((node, j) => ({
        j,
        d: Math.hypot(node.x - nodes[i].x, node.y - nodes[i].y),
      }))
      .filter((item) => item.j !== i)
      .sort((a, b) => a.d - b.d);
    for (const { j } of nearest.slice(0, 2 + (i % 2))) {
      const a = Math.min(i, j);
      const b = Math.max(i, j);
      keys.add(`${a}-${b}`);
    }
  }

  const edges: Edge[] = [...keys]
    .map((key) => key.split("-").map(Number))
    .sort((a, b) => a[0] - b[0] || a[1] - b[1])
    .map(([a, b]) => ({
      x1: nodes[a].x,
      y1: nodes[a].y,
      x2: nodes[b].x,
      y2: nodes[b].y,
      threshold: r(),
    }));

  return { nodes, edges };
}

const NETWORK = buildNetwork();

function ringAnimation(period: number, reverse = false): string {
  if (!Number.isFinite(period) || period <= 0) return "none";
  return `jv-core-turn ${period}s linear infinite${reverse ? " reverse" : ""}`;
}

export default function Core({
  emotion,
  state,
}: {
  emotion: string | null;
  state: CoreState;
}) {
  const params = coreParams(emotion, state);
  const visibleEdges = NETWORK.edges.filter((edge) => edge.threshold < params.net);
  const pulse =
    Number.isFinite(params.pulse) && params.pulse > 0
      ? `jv-core-breathe ${params.pulse}s ease-in-out infinite`
      : "none";

  const ringColors = [params.outer, params.accent, params.accent];
  const dashArrays = ["2 7", "14 9 4 9", "2 8"];

  return (
    <svg
      className="jv-core"
      viewBox="0 0 420 420"
      aria-hidden="true"
      focusable="false"
      role="presentation"
    >
      <defs>
        <radialGradient id="jv-core-grad" cx="50%" cy="50%" r="50%">
          <stop
            offset="0%"
            stopColor="#ffffff"
            stopOpacity="0.95"
            style={{ transition: "stop-color 0.6s ease" }}
          />
          <stop
            offset="35%"
            stopColor={params.accent}
            stopOpacity="0.85"
            style={{ transition: "stop-color 0.6s ease" }}
          />
          <stop
            offset="100%"
            stopColor={params.accent}
            stopOpacity="0"
            style={{ transition: "stop-color 0.6s ease" }}
          />
        </radialGradient>
      </defs>

      <g>
        {visibleEdges.map((edge, i) => (
          <line
            key={`e${i}`}
            x1={edge.x1}
            y1={edge.y1}
            x2={edge.x2}
            y2={edge.y2}
            stroke={params.accent}
            strokeWidth={0.8}
            style={{
              transition: "stroke 0.6s ease",
              animation: `jv-core-flicker ${2.4 + (i % 5) * 0.7}s ease-in-out -${(
                (i * 1.37) %
                6
              ).toFixed(2)}s infinite`,
            }}
          />
        ))}
        {NETWORK.nodes.map((node, i) => (
          <circle
            key={`n${i}`}
            cx={node.x}
            cy={node.y}
            r={node.r}
            fill={params.accent}
            style={{ transition: "fill 0.6s ease" }}
          />
        ))}
      </g>

      <g>
        {RING_RADII.map((radius, i) => (
          <circle
            key={`r${i}`}
            className="jv-core-ring"
            cx={CENTER}
            cy={CENTER}
            r={radius}
            fill="none"
            stroke={ringColors[i]}
            strokeWidth={i === 0 ? 1.4 : 1.1}
            strokeDasharray={dashArrays[i]}
            strokeOpacity={0.75}
            style={{
              transition: "stroke 0.6s ease",
              animation: ringAnimation(params.ringPeriods[i], i % 2 === 1),
            }}
          />
        ))}
      </g>

      <g
        className="jv-core-disc"
        style={{
          transformBox: "fill-box",
          transformOrigin: "center",
          animation: pulse,
          transition: "fill 0.6s ease",
        }}
      >
        <circle
          cx={CENTER}
          cy={CENTER}
          r={CORE_BASE_RADIUS * params.scale * 1.9}
          fill="url(#jv-core-grad)"
          opacity={0.45}
        />
        <circle
          cx={CENTER}
          cy={CENTER}
          r={CORE_BASE_RADIUS * params.scale}
          fill="url(#jv-core-grad)"
        />
      </g>
    </svg>
  );
}
