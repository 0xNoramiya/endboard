"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, postSse } from "@/lib/api";
import type {
  AnalyzeReport,
  CardSummary,
  PlannedStep,
  ToolCallEvent,
} from "@/lib/types";

type AgentDone = { agent: string } & Record<string, unknown>;

type StreamState = {
  plan: PlannedStep[];
  toolCalls: ToolCallEvent[];
  agentDone: AgentDone[];
  report: AnalyzeReport | null;
  refusal: string | null;
  error: string | null;
  running: boolean;
};

const initialState: StreamState = {
  plan: [],
  toolCalls: [],
  agentDone: [],
  report: null,
  refusal: null,
  error: null,
  running: false,
};

export function AnalyzeForm() {
  const [input, setInput] = useState("");
  const [suggestions, setSuggestions] = useState<CardSummary[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [state, setState] = useState<StreamState>(initialState);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!input.trim() || state.running) {
      setSuggestions([]);
      return;
    }
    const t = setTimeout(async () => {
      try {
        const hits = await apiGet<CardSummary[]>(
          `/cards/search?q=${encodeURIComponent(input)}&limit=6`,
        );
        setSuggestions(hits);
      } catch {
        setSuggestions([]);
      }
    }, 150);
    return () => clearTimeout(t);
  }, [input, state.running]);

  const handleAnalyze = useCallback(async (cardName: string) => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setState({ ...initialState, running: true });
    setShowSuggestions(false);

    try {
      for await (const evt of postSse(
        "/analyze",
        { card_name: cardName },
        ctrl.signal,
      )) {
        setState((s) => {
          switch (evt.event) {
            case "plan":
              return { ...s, plan: (evt.data as { steps: PlannedStep[] }).steps };
            case "tool_call":
              return {
                ...s,
                toolCalls: [...s.toolCalls, evt.data as ToolCallEvent],
              };
            case "agent_complete":
              return { ...s, agentDone: [...s.agentDone, evt.data as AgentDone] };
            case "report":
              return { ...s, report: evt.data as AnalyzeReport };
            case "final":
              // Refusal path: final fires without a subsequent "report".
              const finalData = evt.data as { final_result: unknown };
              if (
                finalData?.final_result &&
                typeof finalData.final_result === "object" &&
                "refusal" in (finalData.final_result as object)
              ) {
                return {
                  ...s,
                  refusal: (finalData.final_result as { refusal: string }).refusal,
                };
              }
              return s;
            case "error":
              return { ...s, error: (evt.data as { message: string }).message };
            default:
              return s;
          }
        });
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") {
        setState((s) => ({ ...s, error: (e as Error).message }));
      }
    } finally {
      setState((s) => ({ ...s, running: false }));
    }
  }, []);

  return (
    <div className="space-y-8">
      <div className="relative">
        <div className="flex gap-3">
          <input
            value={input}
            onChange={(e) => {
              setInput(e.target.value);
              setShowSuggestions(true);
            }}
            onFocus={() => setShowSuggestions(true)}
            onBlur={() => setTimeout(() => setShowSuggestions(false), 150)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && input.trim()) {
                e.preventDefault();
                handleAnalyze(input.trim());
              }
            }}
            placeholder="Paste a card name -- Snake-Eye Ash, Spirit of Yubel, Tenpai Dragon Paidra..."
            className="flex-1 bg-neutral-900 border border-neutral-800 focus:border-amber-500/60 focus:outline-none rounded-lg px-4 py-3 text-base text-neutral-100 placeholder:text-neutral-600"
            disabled={state.running}
          />
          <button
            onClick={() => input.trim() && handleAnalyze(input.trim())}
            disabled={!input.trim() || state.running}
            className="bg-amber-500 disabled:bg-neutral-800 disabled:text-neutral-600 text-neutral-950 font-semibold rounded-lg px-6 py-3 hover:bg-amber-400 transition disabled:cursor-not-allowed"
          >
            {state.running ? "Analyzing..." : "Analyze"}
          </button>
        </div>
        {showSuggestions && suggestions.length > 0 && (
          <ul className="absolute left-0 right-24 mt-1 bg-neutral-900 border border-neutral-800 rounded-lg overflow-hidden shadow-xl z-10">
            {suggestions.map((s) => (
              <li
                key={s.konami_id}
                className="px-4 py-2 hover:bg-neutral-800 cursor-pointer flex justify-between items-center text-sm"
                onMouseDown={() => {
                  setInput(s.name_en);
                  handleAnalyze(s.name_en);
                }}
              >
                <span className="text-neutral-100">{s.name_en}</span>
                <span className="text-xs text-neutral-500">
                  {s.archetypes.join(", ") || s.card_type}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {(state.running || state.plan.length > 0) && (
        <ProgressFeed state={state} />
      )}

      {state.refusal && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/5 p-4 text-amber-200 text-sm">
          {state.refusal}
        </div>
      )}

      {state.error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/5 p-4 text-red-300 text-sm">
          Error: {state.error}
        </div>
      )}

      {state.report && <Report report={state.report} />}
    </div>
  );
}

function ProgressFeed({ state }: { state: StreamState }) {
  const doneAgents = new Set(state.agentDone.map((a) => a.agent));
  return (
    <div className="rounded-xl border border-neutral-800 bg-neutral-900/40 p-5 space-y-4">
      <div className="flex items-center gap-3">
        <h3 className="text-sm font-semibold text-neutral-300 uppercase tracking-widest">
          Plan
        </h3>
        {state.running && (
          <span className="inline-block h-2 w-2 rounded-full bg-amber-400 animate-pulse" />
        )}
      </div>
      <ol className="space-y-2">
        {state.plan.map((step) => {
          const done = doneAgents.has(step.agent);
          return (
            <li
              key={step.order}
              className={`flex items-center gap-3 text-sm ${
                done ? "text-neutral-200" : "text-neutral-500"
              }`}
            >
              <span
                className={`h-5 w-5 rounded-full grid place-items-center text-[10px] ${
                  done
                    ? "bg-amber-500 text-neutral-950"
                    : "bg-neutral-800 text-neutral-500"
                }`}
              >
                {done ? "✓" : step.order}
              </span>
              <span className="font-medium">{step.agent}</span>
              <span className="text-neutral-500">— {step.intent}</span>
            </li>
          );
        })}
      </ol>

      {state.toolCalls.length > 0 && (
        <details className="text-xs text-neutral-500 pt-2">
          <summary className="cursor-pointer text-neutral-400">
            Tool calls ({state.toolCalls.length})
          </summary>
          <ul className="mt-2 space-y-1 font-mono max-h-72 overflow-y-auto pl-3">
            {state.toolCalls.map((tc, i) => (
              <li key={i} className="text-neutral-500">
                <span className="text-neutral-400">{tc.tool_name}</span>
                <span className="text-neutral-600"> {tc.duration_ms}ms</span>
                <span className="text-neutral-500"> · {tc.result_summary}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function Report({ report }: { report: AnalyzeReport }) {
  const e = report.efficiency;
  return (
    <div className="space-y-6">
      <header className="border border-neutral-800 rounded-xl p-5 bg-neutral-900/40">
        <div className="text-xs uppercase tracking-[0.2em] text-amber-400/70">
          Analyzed card
        </div>
        <h2 className="text-2xl font-semibold mt-1">{report.card.name_en}</h2>
        <p className="text-neutral-500 text-sm mt-1">{report.card.name_jp}</p>
        <div className="flex flex-wrap gap-2 mt-3 text-xs text-neutral-400">
          {report.card.mechanical_tags.map((t) => (
            <span
              key={t}
              className="rounded-full bg-neutral-800 px-2 py-1 text-[10px] uppercase tracking-wider"
            >
              {t.replace(/_/g, " ")}
            </span>
          ))}
        </div>
      </header>

      <section className="border border-neutral-800 rounded-xl p-5 bg-neutral-900/40">
        <h3 className="text-sm font-semibold uppercase tracking-widest text-neutral-300 mb-3">
          Archetype matches
        </h3>
        <ul className="space-y-2">
          {report.matches.map((m) => (
            <li key={m.archetype} className="flex items-baseline justify-between">
              <div>
                <span className="text-neutral-100 font-medium">
                  {m.archetype}
                </span>
                <span className="text-neutral-500 text-xs ml-2">
                  · {m.rationale.slice(0, 2).join("; ")}
                </span>
              </div>
              <span className="text-amber-400 font-mono text-sm">
                {m.score.toFixed(2)}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section className="grid md:grid-cols-2 gap-6">
        <div className="border border-neutral-800 rounded-xl p-5 bg-neutral-900/40">
          <h3 className="text-sm font-semibold uppercase tracking-widest text-neutral-300 mb-3">
            Decklist · {report.decklist.archetype}
          </h3>
          <div className="text-xs text-neutral-500 mb-3">{report.decklist.name}</div>
          <DeckSection label="Main" slots={report.decklist.main} />
          <DeckSection label="Extra" slots={report.decklist.extra} />
        </div>

        <div className="border border-neutral-800 rounded-xl p-5 bg-neutral-900/40">
          <h3 className="text-sm font-semibold uppercase tracking-widest text-neutral-300 mb-3">
            Combo · {report.combo.pattern.signature}
          </h3>
          {!report.combo.validation.ok && (
            <div className="rounded border border-red-500/40 bg-red-500/5 p-2 mb-3 text-xs text-red-300">
              Validator flagged {report.combo.validation.failures.length} issue(s):
              <ul className="list-disc pl-4 mt-1">
                {report.combo.validation.failures.map((f, i) => (
                  <li key={i}>
                    Step {f.step}: {f.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <ol className="space-y-2 text-sm">
            {report.combo.pattern.steps.map((s) => (
              <li key={s.order} className="flex gap-3">
                <span className="text-amber-400 font-mono text-xs pt-0.5">
                  {s.order}.
                </span>
                <span className="text-neutral-300">{s.description}</span>
              </li>
            ))}
          </ol>
          <div className="mt-4 pt-4 border-t border-neutral-800">
            <div className="text-xs uppercase tracking-widest text-neutral-500 mb-2">
              End board
            </div>
            <ul className="space-y-1 text-sm">
              {report.combo.pattern.resulting_board.map((p, i) => (
                <li key={i} className="text-neutral-200">
                  <span className="text-amber-400">●</span> {p.card_name}
                  {p.negates.length > 0 && (
                    <span className="text-neutral-500 text-xs ml-2">
                      negates: {p.negates.join(", ")}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section className="border border-neutral-800 rounded-xl p-5 bg-neutral-900/40">
        <div className="flex items-baseline justify-between mb-4">
          <h3 className="text-sm font-semibold uppercase tracking-widest text-neutral-300">
            Hand efficiency · Monte Carlo
          </h3>
          <span className="text-xs text-neutral-500">
            {e.sample_size.toLocaleString()} hands
          </span>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
          <Stat label="Brick rate" value={pct(e.brick_rate)} tone="warn" />
          <Stat
            label="Starters / hand"
            value={e.starter_density.toFixed(2)}
          />
          <Stat
            label="Ash through"
            value={pct(e.ash_through_rate)}
            tone="good"
          />
          <Stat label="Maxx C through" value={pct(e.maxxc_through_rate)} />
          <Stat label="Droll through" value={pct(e.droll_through_rate)} />
        </div>
      </section>

      <footer className="text-xs text-neutral-500">
        mission_id <span className="font-mono">{report.mission_id}</span> ·
        full audit trail at <a href={`/missions/${report.mission_id}`} className="text-amber-400 hover:underline ml-1">/missions/{report.mission_id.slice(0, 8)}…</a>
      </footer>
    </div>
  );
}

function pct(v: number): string {
  return `${(v * 100).toFixed(1)}%`;
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "warn" | "good";
}) {
  const valueColor =
    tone === "warn"
      ? "text-rose-300"
      : tone === "good"
        ? "text-emerald-300"
        : "text-neutral-100";
  return (
    <div>
      <div className="text-[10px] uppercase tracking-widest text-neutral-500">
        {label}
      </div>
      <div className={`text-xl font-mono font-semibold ${valueColor} mt-1`}>
        {value}
      </div>
    </div>
  );
}

function DeckSection({
  label,
  slots,
}: {
  label: string;
  slots: { card_name: string; count: number; role_justification?: string | null }[];
}) {
  if (slots.length === 0) return null;
  const total = slots.reduce((s, x) => s + x.count, 0);
  return (
    <div className="mb-4 last:mb-0">
      <div className="text-[10px] uppercase tracking-widest text-neutral-500 mb-1">
        {label} ({total})
      </div>
      <ul className="text-sm space-y-0.5">
        {slots.map((s, i) => (
          <li
            key={`${s.card_name}-${i}`}
            className="flex justify-between text-neutral-300"
          >
            <span>
              <span className="text-amber-400 font-mono mr-2">×{s.count}</span>
              {s.card_name}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
