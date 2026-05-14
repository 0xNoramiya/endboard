import { apiGet } from "@/lib/api";
import type { MissionSummary } from "@/lib/types";
import Link from "next/link";

export const dynamic = "force-dynamic";

export default async function MissionsPage() {
  let missions: MissionSummary[] = [];
  let error: string | null = null;
  try {
    missions = await apiGet<MissionSummary[]>("/missions");
  } catch (e) {
    error = (e as Error).message;
  }

  return (
    <main className="flex-1 w-full max-w-5xl mx-auto px-6 py-12">
      <header className="mb-8">
        <p className="text-xs uppercase tracking-[0.3em] text-amber-400/70">
          Show your work
        </p>
        <h1 className="text-3xl font-semibold tracking-tight mt-2">
          Mission history
        </h1>
        <p className="text-neutral-400 text-sm mt-2 max-w-2xl">
          Every <code className="text-amber-400">/analyze</code> run is recorded
          as a Mission document with its plan, every tool call (with
          timestamps), and the final report.
        </p>
      </header>

      {error && (
        <div className="rounded border border-red-500/40 bg-red-500/5 p-3 text-red-300 text-sm">
          Couldn{"'"}t load missions: {error}
        </div>
      )}

      {!error && missions.length === 0 && (
        <div className="text-neutral-500 text-sm">
          No missions yet — run an analysis on the home page.
        </div>
      )}

      <ul className="space-y-3">
        {missions.map((m) => (
          <li key={m.mission_id}>
            <Link
              href={`/missions/${m.mission_id}`}
              className="block border border-neutral-800 hover:border-amber-500/50 rounded-lg p-4 bg-neutral-900/40 transition"
            >
              <div className="flex items-baseline justify-between">
                <div>
                  <div className="font-medium text-neutral-100">
                    {m.user_query.card_name ||
                      m.user_query.card_text?.slice(0, 60) ||
                      "(empty query)"}
                  </div>
                  <div className="text-xs text-neutral-500 mt-1">
                    {m.final_summary || m.intent}
                  </div>
                </div>
                <div className="text-right text-xs text-neutral-500 font-mono">
                  {m.tool_calls} calls · {m.duration_ms}ms
                  <div className="text-neutral-600 mt-1">
                    {m.mission_id.slice(0, 12)}…
                  </div>
                </div>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
