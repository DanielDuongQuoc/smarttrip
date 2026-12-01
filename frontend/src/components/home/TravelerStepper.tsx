"use client";

import { Minus, Plus, Users } from "lucide-react";

interface TravelerStepperProps {
  value: number;
  min: number;
  max: number;
  locked?: boolean;
  onChange: (v: number) => void;
}

const btn =
  "flex h-11 w-11 items-center justify-center rounded-full bg-white text-slate-700 ring-1 ring-slate-200 transition active:scale-95 disabled:opacity-40";

export function TravelerStepper({ value, min, max, locked, onChange }: TravelerStepperProps) {
  return (
    <div className="flex items-center justify-between rounded-2xl bg-slate-50 p-2 ring-1 ring-inset ring-slate-200">
      <span className="flex items-center gap-2 pl-2 text-sm text-slate-600">
        <Users className="h-4 w-4 text-brand-600" aria-hidden />
        {locked ? "Cố định theo nhóm" : "Số người đi"}
      </span>
      <div className="flex items-center gap-3">
        <button
          type="button"
          className={btn}
          onClick={() => onChange(value - 1)}
          disabled={locked || value <= min}
          aria-label="Bớt 1 người"
        >
          <Minus className="h-4 w-4" />
        </button>
        <output className="w-8 text-center text-lg font-bold tabular" aria-live="polite">
          {value}
        </output>
        <button
          type="button"
          className={btn}
          onClick={() => onChange(value + 1)}
          disabled={locked || value >= max}
          aria-label="Thêm 1 người"
        >
          <Plus className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
