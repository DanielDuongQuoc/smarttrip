import { ArrowLeft, Sparkles, Users, Wand } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/Badge";
import { GROUP_LABEL } from "@/lib/constants";
import { formatDateRange } from "@/lib/format";
import type { TripSummary } from "@/lib/types";

interface TripHeaderProps {
  summary: TripSummary;
  shareCode: string;
}

export function TripHeader({ summary: s, shareCode }: TripHeaderProps) {
  return (
    <header className="px-4 pt-4">
      <div className="flex items-center justify-between">
        <Link
          href="/"
          className="-ml-2 inline-flex min-h-10 items-center gap-1 rounded-xl px-2 text-sm font-medium text-slate-600 active:bg-slate-100"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden /> Tạo mới
        </Link>
        <span className="rounded-lg bg-slate-100 px-2 py-1 font-mono text-xs font-semibold text-slate-600">
          {shareCode}
        </span>
      </div>
      <h1 className="mt-2 text-2xl font-extrabold leading-tight text-slate-900">
        {s.destination.name} · {s.num_days} ngày
      </h1>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm text-slate-600">
        <span>{formatDateRange(s.start_date, s.end_date)}</span>
        <span className="inline-flex items-center gap-1">
          <Users className="h-3.5 w-3.5" aria-hidden />
          {s.num_travelers} người · {GROUP_LABEL[s.travel_group_type]}
        </span>
        {s.generated_by === "AI" ? (
          <Badge tone="green" icon={<Sparkles className="h-3 w-3" aria-hidden />}>
            AI sắp xếp
          </Badge>
        ) : (
          <Badge tone="slate" icon={<Wand className="h-3 w-3" aria-hidden />}>
            Gợi ý tự động
          </Badge>
        )}
      </div>
    </header>
  );
}
