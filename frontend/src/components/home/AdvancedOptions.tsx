"use client";

import { clsx } from "clsx";
import { BedDouble, ChevronDown, Gauge } from "lucide-react";

import { PACE_OPTIONS } from "@/lib/constants";
import { parseVNDInput } from "@/lib/format";
import type { Pace } from "@/lib/types";

interface AdvancedOptionsProps {
  pace: Pace;
  onPaceChange: (p: Pace) => void;
  roomPrice: number;
  onRoomPriceChange: (v: number) => void;
}

export function AdvancedOptions({ pace, onPaceChange, roomPrice, onRoomPriceChange }: AdvancedOptionsProps) {
  return (
    <details className="group rounded-3xl bg-white p-4 shadow-sm ring-1 ring-slate-200/70">
      <summary className="flex cursor-pointer list-none items-center justify-between text-[15px] font-bold text-slate-900">
        Tùy chọn thêm
        <ChevronDown className="h-5 w-5 text-slate-400 transition group-open:rotate-180" aria-hidden />
      </summary>

      <div className="mt-4 space-y-4">
        <div>
          <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-500">
            <Gauge className="h-3.5 w-3.5" aria-hidden /> Nhịp độ chuyến đi
          </p>
          <div role="radiogroup" className="grid grid-cols-3 gap-1 rounded-2xl bg-slate-100 p-1">
            {PACE_OPTIONS.map((o) => (
              <button
                key={o.value}
                type="button"
                role="radio"
                aria-checked={pace === o.value}
                onClick={() => onPaceChange(o.value)}
                className={clsx(
                  "min-h-11 rounded-xl px-2 text-center transition",
                  pace === o.value ? "bg-white shadow-sm" : "text-slate-600",
                )}
              >
                <span className="block text-[13px] font-semibold">{o.label}</span>
                <span className="block text-[10px] text-slate-500">{o.hint}</span>
              </button>
            ))}
          </div>
        </div>

        <label className="block">
          <span className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
            <BedDouble className="h-3.5 w-3.5" aria-hidden /> Giá phòng / đêm (phòng 2 người) — để 0 nếu đã đặt riêng
          </span>
          <div className="mt-1 flex items-center rounded-2xl bg-slate-50 px-3 ring-1 ring-inset ring-slate-200 focus-within:ring-2 focus-within:ring-brand-600">
            <input
              inputMode="numeric"
              className="min-h-12 w-full border-0 bg-transparent text-[15px] font-semibold tabular focus:outline-none focus:ring-0"
              value={roomPrice ? roomPrice.toLocaleString("vi-VN") : ""}
              placeholder="0"
              onChange={(e) => onRoomPriceChange(Math.min(parseVNDInput(e.target.value), 50_000_000))}
            />
            <span className="text-sm text-slate-500">đ</span>
          </div>
        </label>
      </div>
    </details>
  );
}
