"use client";

import { useMemo, useState } from "react";
import type { MetaSnapshot } from "@/lib/types";

const SERIES_COLORS = [
  "#fbbf24", // amber
  "#60a5fa", // blue
  "#34d399", // emerald
  "#f472b6", // pink
  "#a78bfa", // violet
];

export function MetaTrendChart({ snapshots }: { snapshots: MetaSnapshot[] }) {
  const [hovered, setHovered] = useState<string | null>(null);

  const { dates, byArch, yMax } = useMemo(() => {
    const dateSet = new Set<string>();
    const byArch: Record<string, { date: string; pct: number }[]> = {};
    let yMax = 0;
    for (const s of snapshots) {
      const d = s.snapshot_date.slice(0, 10);
      dateSet.add(d);
      (byArch[s.archetype] ??= []).push({ date: d, pct: s.representation_pct });
      yMax = Math.max(yMax, s.representation_pct);
    }
    const dates = [...dateSet].sort();
    for (const k of Object.keys(byArch)) {
      byArch[k].sort((a, b) => a.date.localeCompare(b.date));
    }
    return { dates, byArch, yMax: Math.ceil(yMax / 5) * 5 || 5 };
  }, [snapshots]);

  const W = 720;
  const H = 320;
  const padding = { top: 20, right: 100, bottom: 40, left: 40 };
  const plotW = W - padding.left - padding.right;
  const plotH = H - padding.top - padding.bottom;

  const xFor = (d: string) => {
    const i = dates.indexOf(d);
    return padding.left + (i * plotW) / Math.max(1, dates.length - 1);
  };
  const yFor = (v: number) =>
    padding.top + plotH - (v / yMax) * plotH;

  const yTicks = [0, yMax / 4, yMax / 2, (3 * yMax) / 4, yMax];

  const archs = Object.keys(byArch);

  return (
    <div className="overflow-x-auto">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full max-w-3xl text-neutral-500"
        role="img"
        aria-label="OCG representation by archetype over time"
      >
        {/* Y grid */}
        {yTicks.map((t) => (
          <g key={t}>
            <line
              x1={padding.left}
              x2={W - padding.right}
              y1={yFor(t)}
              y2={yFor(t)}
              stroke="currentColor"
              strokeOpacity={0.1}
              strokeDasharray="2,3"
            />
            <text
              x={padding.left - 6}
              y={yFor(t) + 4}
              textAnchor="end"
              fontSize="10"
              fill="currentColor"
            >
              {t.toFixed(0)}%
            </text>
          </g>
        ))}

        {/* X labels */}
        {dates.map((d) => (
          <text
            key={d}
            x={xFor(d)}
            y={H - padding.bottom + 16}
            textAnchor="middle"
            fontSize="10"
            fill="currentColor"
          >
            {d.slice(5)}
          </text>
        ))}

        {/* Series */}
        {archs.map((arch, i) => {
          const color = SERIES_COLORS[i % SERIES_COLORS.length];
          const pts = byArch[arch];
          const dim = hovered && hovered !== arch;
          const path = pts
            .map((p, idx) => `${idx === 0 ? "M" : "L"}${xFor(p.date)},${yFor(p.pct)}`)
            .join(" ");
          return (
            <g
              key={arch}
              onMouseEnter={() => setHovered(arch)}
              onMouseLeave={() => setHovered(null)}
              style={{ cursor: "pointer" }}
              opacity={dim ? 0.25 : 1}
            >
              <path
                d={path}
                fill="none"
                stroke={color}
                strokeWidth={2.5}
                strokeLinecap="round"
              />
              {pts.map((p, idx) => (
                <circle
                  key={idx}
                  cx={xFor(p.date)}
                  cy={yFor(p.pct)}
                  r={3}
                  fill={color}
                />
              ))}
            </g>
          );
        })}

        {/* Legend */}
        {archs.map((arch, i) => {
          const color = SERIES_COLORS[i % SERIES_COLORS.length];
          return (
            <g
              key={arch}
              transform={`translate(${W - padding.right + 8},${padding.top + i * 18})`}
              onMouseEnter={() => setHovered(arch)}
              onMouseLeave={() => setHovered(null)}
              style={{ cursor: "pointer" }}
              opacity={hovered && hovered !== arch ? 0.4 : 1}
            >
              <rect width={10} height={10} y={-8} fill={color} />
              <text
                x={14}
                y={1}
                fontSize="11"
                fill="#e5e5e5"
                dominantBaseline="middle"
              >
                {arch}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
