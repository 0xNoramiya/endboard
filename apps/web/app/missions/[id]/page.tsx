import { apiGet } from "@/lib/api";
import type { Mission } from "@/lib/types";
import Link from "next/link";
import { notFound } from "next/navigation";

export const dynamic = "force-dynamic";

export default async function MissionDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  let mission: Mission | null = null;
  try {
    mission = await apiGet<Mission>(`/missions/${id}`);
  } catch {
    notFound();
  }
  if (!mission) notFound();

  return (
    <main className="flex-1 w-full max-w-5xl mx-auto px-6 py-12 space-y-8">
      <header>
        <Link
          href="/missions"
          className="text-xs text-amber-400 hover:underline"
        >
          ← all missions
        </Link>
        <h1 className="text-3xl font-semibold tracking-tight mt-3">
          {mission.user_query.card_name ||
            mission.user_query.card_text ||
            "(empty)"}
        </h1>
        <div className="text-xs text-neutral-500 mt-2 font-mono">
          {mission.mission_id} · intent: {mission.intent} · duration{" "}
          {mission.duration_ms}ms · {mission.tool_calls.length} tool calls
        </div>
      </header>

      <section className="border border-neutral-800 rounded-xl p-5 bg-neutral-900/40">
        <h2 className="text-sm uppercase tracking-widest text-neutral-300 mb-3">
          Plan
        </h2>
        <ol className="space-y-1 text-sm">
          {mission.plan.map((s) => (
            <li key={s.order} className="flex gap-3">
              <span className="text-amber-400 font-mono text-xs pt-0.5">
                {s.order}.
              </span>
              <span className="text-neutral-200 font-medium">{s.agent}</span>
              <span className="text-neutral-500">— {s.intent}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="border border-neutral-800 rounded-xl p-5 bg-neutral-900/40">
        <h2 className="text-sm uppercase tracking-widest text-neutral-300 mb-3">
          Tool calls
        </h2>
        <ol className="space-y-1 text-xs font-mono">
          {mission.tool_calls.map((tc, i) => (
            <li key={i} className="text-neutral-500">
              <span className="text-neutral-600">{tc.timestamp.slice(11, 19)}</span>
              <span className="text-neutral-300 mx-2">{tc.tool_name}</span>
              <span className="text-neutral-600">{tc.duration_ms}ms</span>
              <div className="text-neutral-500 pl-12 break-words">
                {tc.result_summary}
              </div>
            </li>
          ))}
        </ol>
      </section>

      {mission.final_result && "decklist" in mission.final_result && (
        <section className="border border-neutral-800 rounded-xl p-5 bg-neutral-900/40">
          <h2 className="text-sm uppercase tracking-widest text-neutral-300 mb-3">
            Final report
          </h2>
          <pre className="text-xs text-neutral-400 overflow-auto max-h-96">
            {JSON.stringify(mission.final_result, null, 2)}
          </pre>
        </section>
      )}
    </main>
  );
}
