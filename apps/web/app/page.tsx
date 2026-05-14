import { AnalyzeForm } from "@/components/AnalyzeForm";

export default function Home() {
  return (
    <main className="flex-1 w-full max-w-4xl mx-auto px-6 py-12">
      <header className="mb-10">
        <p className="text-xs uppercase tracking-[0.3em] text-amber-400/70">
          Agentic deckbuilder · OCG · Gemini 3 · MongoDB
        </p>
        <h1 className="text-4xl font-semibold tracking-tight mt-2">EndBoard</h1>
        <p className="text-neutral-400 mt-3 max-w-2xl">
          Paste a card. The Planner routes through Ingestor → Matcher → Builder
          → Combo → Simulator, with a live audit trail of every tool call. The
          Monte Carlo numbers are real (100k hands, three handtrap passes).
        </p>
      </header>
      <AnalyzeForm />
    </main>
  );
}
