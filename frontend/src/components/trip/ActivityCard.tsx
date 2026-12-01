import { clsx } from "clsx";
import { Clock, Lock, LockOpen, Navigation, Shuffle, Sparkles, Star } from "lucide-react";

import { Badge } from "@/components/ui/Badge";
import { CATEGORY_META, WEATHER_TAG_META } from "@/lib/constants";
import { formatDuration, formatVND } from "@/lib/format";
import type { Activity } from "@/lib/types";

interface ActivityCardProps {
  activity: Activity;
  locked: boolean;
  disabled?: boolean;
  onToggleLock: () => void;
  onReplace: () => void;
}

function directionsUrl(lat: number, lng: number): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}&travelmode=driving`;
}

const actionBtn =
  "flex min-h-11 flex-1 items-center justify-center gap-1.5 rounded-xl text-[13px] font-semibold transition active:scale-[0.98] disabled:opacity-50";

export function ActivityCard({ activity: a, locked, disabled, onToggleLock, onReplace }: ActivityCardProps) {
  const cat = CATEGORY_META[a.category];
  const CatIcon = cat.icon;
  const tag = WEATHER_TAG_META[a.weather_tag];

  return (
    <article
      className={clsx(
        "rounded-2xl bg-white p-4 shadow-sm transition",
        locked ? "ring-2 ring-brand-500" : "ring-1 ring-slate-200/80",
      )}
      aria-label={`${a.start_time} ${a.name}`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-sm font-bold tabular text-slate-900">
          <Clock className="h-4 w-4 text-brand-600" aria-hidden />
          {a.start_time} – {a.end_time}
        </span>
        <div className="flex items-center gap-1.5">
          {locked && (
            <Badge tone="brand" icon={<Lock className="h-3 w-3" aria-hidden />}>
              Đã khóa
            </Badge>
          )}
          <span className={clsx("rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset", tag.className)}>
            {tag.label}
          </span>
        </div>
      </div>

      <h3 className="mt-2 text-[17px] font-bold leading-snug text-slate-900">{a.name}</h3>
      <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
        <span className="inline-flex items-center gap-1">
          <CatIcon className="h-3.5 w-3.5" aria-hidden />
          {cat.label}
        </span>
        {a.rating !== null && (
          <span className="inline-flex items-center gap-0.5">
            <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" aria-hidden />
            {a.rating.toFixed(1)}
          </span>
        )}
        <span>{formatDuration(a.duration_mins)}</span>
      </p>

      <p className="mt-2 text-sm">
        {a.cost_per_person_vnd > 0 ? (
          <>
            <span className="font-bold text-slate-900">{formatVND(a.cost_per_person_vnd)}</span>
            <span className="text-slate-500">/người · cả nhóm {formatVND(a.cost_total_vnd)}</span>
          </>
        ) : (
          <span className="font-bold text-emerald-600">Miễn phí</span>
        )}
      </p>

      {a.reason_to_visit && (
        <p className="mt-2 flex gap-2 rounded-xl bg-slate-50 p-2.5 text-[13px] leading-relaxed text-slate-700">
          <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-600" aria-hidden />
          {a.reason_to_visit}
        </p>
      )}

      <div className="mt-3 flex gap-2">
        <button
          type="button"
          onClick={onToggleLock}
          disabled={disabled}
          aria-pressed={locked}
          className={clsx(
            actionBtn,
            locked ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200",
          )}
        >
          {locked ? <Lock className="h-4 w-4" aria-hidden /> : <LockOpen className="h-4 w-4" aria-hidden />}
          {locked ? "Đã khóa" : "Khóa"}
        </button>
        <button
          type="button"
          onClick={onReplace}
          disabled={disabled}
          className={clsx(actionBtn, "bg-slate-100 text-slate-700 hover:bg-slate-200")}
        >
          <Shuffle className="h-4 w-4" aria-hidden /> Đổi điểm
        </button>
        <a
          href={directionsUrl(a.lat, a.lng)}
          target="_blank"
          rel="noopener noreferrer"
          className={clsx(actionBtn, "bg-sky-50 text-sky-700 hover:bg-sky-100")}
        >
          <Navigation className="h-4 w-4" aria-hidden /> Chỉ đường
        </a>
      </div>
    </article>
  );
}
