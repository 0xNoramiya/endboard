import Link from "next/link";

export function Nav() {
  return (
    <nav className="border-b border-neutral-800 bg-neutral-950/80 backdrop-blur sticky top-0 z-10">
      <div className="max-w-6xl mx-auto px-6 py-4 flex items-center justify-between">
        <Link href="/" className="flex items-baseline gap-2">
          <span className="text-xl font-semibold tracking-tight">EndBoard</span>
          <span className="text-[10px] uppercase tracking-[0.25em] text-amber-400/70">
            OCG
          </span>
        </Link>
        <div className="flex gap-6 text-sm text-neutral-400">
          <Link href="/" className="hover:text-neutral-100 transition">
            Analyze
          </Link>
          <Link href="/missions" className="hover:text-neutral-100 transition">
            Missions
          </Link>
          <Link href="/about" className="hover:text-neutral-100 transition">
            About
          </Link>
        </div>
      </div>
    </nav>
  );
}
