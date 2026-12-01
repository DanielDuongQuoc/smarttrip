"use client";

import { clsx } from "clsx";
import { ArrowRight, MapPin, SearchX, Star } from "lucide-react";
import { useEffect, useState } from "react";

import { BottomSheet } from "@/components/ui/BottomSheet";
import { Skeleton } from "@/components/ui/Skeleton";
import { api, errorMessage } from "@/lib/api";
import { CATEGORY_META, SESSION_META, WEATHER_TAG_META } from "@/lib/constants";
import { formatKm, formatVND } from "@/lib/format";
import type { Activity, Alternative } from "@/lib/types";

interface AlternativesSheetProps {
  shareCode: string;
  activity: Activity | null;
  onClose: () => void;
  onPick: (activity: Activity, alt: Alternative) => void;
}

/** Bottom sheet 4–5 điểm thay thế cùng buổi, ≤ 3 km — chạm để đổi ngay. */
export function AlternativesSheet({ shareCode, activity, onClose, onPick }: AlternativesSheetProps) {
  const [items, setItems] = useState<Alternative[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activity) return;
    const ctrl = new AbortController();
    setItems(null);
    setError(null);
    api
      .alternatives(shareCode, activity.slot_id, ctrl.signal)
      .then((r) => setItems(r.alternatives))
      .catch((e) => {
        if (!ctrl.signal.aborted) setError(errorMessage(e));
      });
    return () => ctrl.abort();
  }, [activity, shareCode]);

  return (
    <BottomSheet
      open={activity !== null}
      onClose={onClose}
      title="Đổi điểm khác"
      description={
        activity ? `Thay “${activity.name}” · ${SESSION_META[activity.session].label.toLowerCase()} · trong 3 km` : undefined
      }
    >
      {error && <p className="rounded-2xl bg-red-50 p-4 text-sm text-red-700">{error}</p>}

      {!error && items === null && (
        <div className="space-y-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-24 w-full rounded-2xl" />
          ))}
        </div>
      )}

      {items !== null && items.length === 0 && (
        <div className="flex flex-col items-center py-8 text-center text-sm text-slate-500">
          <SearchX className="mb-2 h-8 w-8 text-slate-300" aria-hidden />
          Không có điểm thay thế phù hợp (đang mở cửa, hợp thời tiết) trong bán kính 3 km.
        </div>
      )}

      {items !== null && items.length > 0 && activity && (
        <ul className="space-y-2">
          {items.map((alt) => {
            const cat = CATEGORY_META[alt.category];
            const tag = WEATHER_TAG_META[alt.weather_tag];
            const cheaper = alt.cost_delta_total_vnd < 0;
            return (
              <li key={alt.place_id}>
                <button
                  type="button"
                  onClick={() => onPick(activity, alt)}
                  className="w-full rounded-2xl p-3 text-left ring-1 ring-slate-200 transition hover:bg-slate-50 active:scale-[0.99]"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-[15px] font-bold leading-snug text-slate-900">{alt.name}</span>
                    <ArrowRight className="mt-1 h-4 w-4 shrink-0 text-brand-600" aria-hidden />
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
                    <span>{cat.label}</span>
                    <span className="inline-flex items-center gap-0.5">
                      <MapPin className="h-3 w-3" aria-hidden />
                      {formatKm(alt.distance_km)}
                    </span>
                    {alt.rating !== null && (
                      <span className="inline-flex items-center gap-0.5">
                        <Star className="h-3 w-3 fill-amber-400 text-amber-400" aria-hidden />
                        {alt.rating.toFixed(1)}
                      </span>
                    )}
                    <span className={clsx("rounded-full px-1.5 py-0.5 text-[10px] font-semibold ring-1 ring-inset", tag.className)}>
                      {tag.label}
                    </span>
                  </div>
                  {alt.short_description && (
                    <p className="mt-1.5 line-clamp-2 text-xs text-slate-600">{alt.short_description}</p>
                  )}
                  <div className="mt-2 flex items-center justify-between text-sm">
                    <span className="font-semibold text-slate-800">
                      {alt.cost_per_person_vnd > 0 ? `${formatVND(alt.cost_per_person_vnd)}/người` : "Miễn phí"}
                    </span>
                    {alt.cost_delta_total_vnd !== 0 && (
                      <span className={clsx("text-xs font-bold", cheaper ? "text-emerald-600" : "text-amber-700")}>
                        {cheaper ? "−" : "+"}
                        {formatVND(Math.abs(alt.cost_delta_total_vnd))} cả nhóm
                      </span>
                    )}
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </BottomSheet>
  );
}
