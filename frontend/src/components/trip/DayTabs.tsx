"use client";

import { clsx } from "clsx";
import { CloudRain } from "lucide-react";
import { useEffect, useRef } from "react";

import { formatDayMonth, shortWeekday } from "@/lib/format";
import type { Day } from "@/lib/types";

interface DayTabsProps {
  days: Day[];
  active: number;
  onChange: (index: number) => void;
}

export function DayTabs({ days, active, onChange }: DayTabsProps) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    refs.current[active]?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  }, [active]);

  return (
    <nav
      className="sticky top-0 z-20 -mx-0 border-b border-slate-200/70 bg-slate-50/95 backdrop-blur"
      aria-label="Chọn ngày"
    >
      <div role="tablist" className="no-scrollbar mx-auto flex max-w-md gap-2 overflow-x-auto px-4 py-2.5">
        {days.map((d, i) => {
          const selected = i === active;
          const rainy = d.weather_forecast.sessions.some((s) => s.prefer_indoor);
          return (
            <button
              key={d.date}
              ref={(el) => {
                refs.current[i] = el;
              }}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`day-panel-${i}`}
              onClick={() => onChange(i)}
              className={clsx(
                "flex min-h-11 shrink-0 items-center gap-1.5 rounded-full px-4 text-sm font-semibold transition",
                selected ? "bg-slate-900 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200",
              )}
            >
              Ngày {d.day_index}
              <span className={clsx("text-xs font-medium", selected ? "text-slate-300" : "text-slate-400")}>
                {shortWeekday(d.date)} {formatDayMonth(d.date)}
              </span>
              {rainy && <CloudRain className="h-3.5 w-3.5 text-sky-400" aria-label="Có mưa" />}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
