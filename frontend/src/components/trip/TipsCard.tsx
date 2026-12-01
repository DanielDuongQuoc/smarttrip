import { Lightbulb } from "lucide-react";

export function TipsCard({ tips }: { tips: string[] }) {
  if (!tips.length) return null;
  return (
    <section className="rounded-3xl bg-white p-4 ring-1 ring-slate-200/70">
      <h2 className="mb-2 flex items-center gap-2 text-sm font-bold text-slate-800">
        <Lightbulb className="h-4 w-4 text-amber-500" aria-hidden /> Mẹo cho cả chuyến
      </h2>
      <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
        {tips.map((t) => (
          <li key={t}>{t}</li>
        ))}
      </ul>
    </section>
  );
}
