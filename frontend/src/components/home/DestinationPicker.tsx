"use client";

import { clsx } from "clsx";
import { Check, MapPin, RotateCw } from "lucide-react";

import { Skeleton } from "@/components/ui/Skeleton";
import type { Destination } from "@/lib/types";

interface DestinationPickerProps {
  destinations: Destination[];
  value: string;
  onChange: (slug: string) => void;
  loading?: boolean;
  onRetry?: () => void;
}

export function DestinationPicker({ destinations, value, onChange, loading, onRetry }: DestinationPickerProps) {
  if (loading) {
    return (
      <div className="grid grid-cols-3 gap-2">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-20" />
        ))}
      </div>
    );
  }
  if (!destinations.length) {
    return (
      <button
        type="button"
        onClick={onRetry}
        className="flex w-full items-center justify-center gap-2 rounded-2xl border border-dashed border-slate-300 p-4 text-sm text-slate-600"
      >
        <RotateCw className="h-4 w-4" aria-hidden /> Không tải được điểm đến — chạm để thử lại
      </button>
    );
  }
  return (
    <div role="radiogroup" aria-label="Điểm đến" className="grid grid-cols-3 gap-2">
      {destinations.map((d) => {
        const selected = d.slug === value;
        return (
          <button
            key={d.slug}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onChange(d.slug)}
            className={clsx(
              "relative flex min-h-20 flex-col items-start justify-between rounded-2xl p-3 text-left transition",
              selected
                ? "bg-brand-600 text-white shadow-md shadow-brand-600/20"
                : "bg-slate-50 text-slate-800 ring-1 ring-inset ring-slate-200 hover:bg-slate-100",
            )}
          >
            <MapPin className={clsx("h-4 w-4", selected ? "text-brand-100" : "text-brand-600")} aria-hidden />
            <span className="text-sm font-bold leading-tight">{d.name}</span>
            <span className={clsx("text-[11px]", selected ? "text-brand-100" : "text-slate-500")}>
              {d.place_count} địa điểm
            </span>
            {selected && <Check className="absolute right-2 top-2 h-4 w-4" aria-hidden />}
          </button>
        );
      })}
    </div>
  );
}
