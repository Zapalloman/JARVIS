"use client";

import { useMemo } from "react";

// Jarvis's "physical form": a light-blue neural network that drifts behind the
// UI, plus the film HUD's rotating rings. Pure SVG + CSS (globals.css, jv-*),
// decorative only, and frozen under prefers-reduced-motion.

interface Node {
  x: number;
  y: number;
  r: number;
  style: React.CSSProperties;
}
interface Edge {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  signal: boolean;
  style: React.CSSProperties;
}

function rng(seed: number): () => number {
  let s = seed;
  return () => {
    s = (s * 16807) % 2147483647;
    return (s - 1) / 2147483646;
  };
}

function network(w: number, h: number, count: number, dist: number, seed: number) {
  const r = rng(seed);
  const layers: { x: number; y: number; r: number; d: number; t: number }[][] = [[], [], []];
  for (let i = 0; i < count; i++) {
    layers[i % 3].push({
      x: Math.round(r() * w),
      y: Math.round(r() * h),
      r: 1.1 + r() * 2.3,
      d: r() * 6,
      t: 3 + r() * 5,
    });
  }
  return layers.map((nodes, li) => {
    const edges: Edge[] = [];
    for (let a = 0; a < nodes.length; a++) {
      for (let b = a + 1; b < nodes.length; b++) {
        const len = Math.hypot(nodes[a].x - nodes[b].x, nodes[a].y - nodes[b].y);
        if (len >= dist) continue;
        const signal = (a + b + li) % 4 === 0;
        edges.push({
          x1: nodes[a].x,
          y1: nodes[a].y,
          x2: nodes[b].x,
          y2: nodes[b].y,
          signal,
          style: signal
            ? {
                strokeOpacity: 0.85,
                strokeWidth: 1.4,
                animationDuration: `${4 + (a % 5)}s`,
                animationDelay: `-${b % 7}s`,
              }
            : { strokeOpacity: 0.12 + (1 - len / dist) * 0.3 },
        });
      }
    }
    const placed: Node[] = nodes.map((n) => ({
      x: n.x,
      y: n.y,
      r: n.r,
      style: { animationDelay: `-${n.d.toFixed(2)}s`, animationDuration: `${n.t.toFixed(2)}s` },
    }));
    return { cls: `jv-drift-${"abc"[li]}`, edges, nodes: placed };
  });
}

export default function NeuralBackground({
  compact = false,
  opacity = 0.5,
}: {
  compact?: boolean;
  opacity?: number;
}) {
  const [w, h] = compact ? [390, 844] : [1280, 1240];
  const layers = useMemo(
    () => (compact ? network(w, h, 40, 120, 11) : network(w, h, 96, 175, 7)),
    [compact, w, h],
  );
  const hud = compact ? 360 : 560;
  return (
    <div aria-hidden="true" className="jv-bg" style={{ opacity }}>
      <svg
        width="100%"
        height="100%"
        viewBox={`0 0 ${w} ${h}`}
        preserveAspectRatio="xMidYMid slice"
        className="jv-net"
      >
        {layers.map((layer) => (
          <g key={layer.cls} className={layer.cls}>
            {layer.edges.map((e, i) => (
              <line
                key={`e${i}`}
                x1={e.x1}
                y1={e.y1}
                x2={e.x2}
                y2={e.y2}
                stroke="#7fd3ff"
                strokeWidth={0.8}
                className={e.signal ? "jv-signal" : undefined}
                style={e.style}
              />
            ))}
            {layer.nodes.map((n, i) => (
              <circle
                key={`n${i}`}
                cx={n.x}
                cy={n.y}
                r={n.r}
                fill="#a8e4ff"
                className="jv-node"
                style={n.style}
              />
            ))}
          </g>
        ))}
      </svg>
      <svg
        width={hud}
        height={hud}
        viewBox="0 0 520 520"
        className="jv-hud"
        style={compact ? { top: -120, right: -150 } : { top: -150, right: -140 }}
      >
        <circle className="jv-ring jv-ring-1" cx="260" cy="260" r="240" fill="none" stroke="#4fc1ff" strokeWidth="1.2" strokeDasharray="2 7" strokeOpacity="0.7" />
        <circle className="jv-ring jv-ring-2" cx="260" cy="260" r="205" fill="none" stroke="#7fd3ff" strokeWidth="3" strokeDasharray="70 18 12 18 140 30" strokeOpacity="0.45" />
        <circle cx="260" cy="260" r="168" fill="none" stroke="#4fc1ff" strokeWidth="0.8" strokeOpacity="0.35" />
        <circle className="jv-ring jv-ring-3" cx="260" cy="260" r="140" fill="none" stroke="#a8e4ff" strokeWidth="6" strokeDasharray="2 10" strokeOpacity="0.5" />
        <circle className="jv-ring jv-ring-1" cx="260" cy="260" r="104" fill="none" stroke="#4fc1ff" strokeWidth="1.5" strokeDasharray="120 40 30 40" strokeOpacity="0.6" />
        <circle cx="260" cy="260" r="62" fill="none" stroke="#7fd3ff" strokeWidth="0.8" strokeOpacity="0.5" />
      </svg>
    </div>
  );
}
