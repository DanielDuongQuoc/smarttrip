"use client";

import { clsx } from "clsx";

import { GROUP_OPTIONS } from "@/lib/constants";
import type { TravelGroupType } from "@/lib/types";

interface GroupTypePickerProps {
  value: TravelGroupType;
  onChange: (v: TravelGroupType) => void;
}

export function GroupTypePicker({ value, onChange }: GroupTypePickerProps) {
  return (
    <div role="radiogroup" aria-label="Nhóm đối tượng" className="grid grid-cols-2 gap-2">
      {GROUP_OPTIONS.map(({ value: v, label, hint, icon: Icon }) => {
        const selected = v === value;
        return (
          <button
            key={v}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onChange(v)}
            className={clsx(
              "flex min-h-16 items-center gap-2.5 rounded-2xl p-3 text-left transition",
              selected
                ? "bg-brand-50 ring-2 ring-inset ring-brand-600"
                : "bg-slate-50 ring-1 ring-inset ring-slate-200 hover:bg-slate-100",
            )}
          >
            <span
              className={clsx(
                "flex h-9 w-9 shrink-0 items-center justify-center rounded-xl",
                selected ? "bg-brand-600 text-white" : "bg-white text-slate-500 ring-1 ring-slate-200",
              )}
            >
              <Icon className="h-4 w-4" aria-hidden />
            </span>
            <span className="min-w-0">
              <span className="block text-[13px] font-bold leading-tight text-slate-900">{label}</span>
              <span className="block text-[11px] text-slate-500">{hint}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
