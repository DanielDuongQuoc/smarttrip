"use client";

import { CalendarDays } from "lucide-react";

import { MAX_TRIP_DAYS } from "@/lib/constants";
import { addDays, diffDays, shortWeekday } from "@/lib/format";

interface DateRangeFieldsProps {
  today: string;
  startDate: string;
  endDate: string;
  onChange: (start: string, end: string) => void;
}

const inputClass =
  "mt-1 block min-h-12 w-full rounded-2xl border-0 bg-slate-50 px-3 text-[15px] font-semibold text-slate-900 ring-1 ring-inset ring-slate-200 focus:ring-2 focus:ring-brand-600";

export function DateRangeFields({ today, startDate, endDate, onChange }: DateRangeFieldsProps) {
  const maxStart = addDays(today, 365);
  const maxEnd = addDays(startDate, MAX_TRIP_DAYS - 1);

  function changeStart(v: string) {
    if (!v) return;
    const span = Math.max(0, diffDays(startDate, endDate));
    let end = addDays(v, span);
    if (diffDays(v, end) > MAX_TRIP_DAYS - 1) end = addDays(v, MAX_TRIP_DAYS - 1);
    onChange(v, end);
  }

  function changeEnd(v: string) {
    if (!v) return;
    if (diffDays(startDate, v) < 0) return onChange(v, v);
    onChange(startDate, diffDays(startDate, v) > MAX_TRIP_DAYS - 1 ? maxEnd : v);
  }

  return (
    <div className="grid grid-cols-2 gap-2">
      <label className="block">
        <span className="flex items-center gap-1 text-xs font-medium text-slate-500">
          <CalendarDays className="h-3.5 w-3.5" aria-hidden /> Ngày đi · {shortWeekday(startDate)}
        </span>
        <input
          type="date"
          className={inputClass}
          value={startDate}
          min={today}
          max={maxStart}
          onChange={(e) => changeStart(e.target.value)}
          required
        />
      </label>
      <label className="block">
        <span className="flex items-center gap-1 text-xs font-medium text-slate-500">
          <CalendarDays className="h-3.5 w-3.5" aria-hidden /> Ngày về · {shortWeekday(endDate)}
        </span>
        <input
          type="date"
          className={inputClass}
          value={endDate}
          min={startDate}
          max={maxEnd}
          onChange={(e) => changeEnd(e.target.value)}
          required
        />
      </label>
    </div>
  );
}
