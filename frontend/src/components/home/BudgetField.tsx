"use client";

import { Wallet } from "lucide-react";
import { useId } from "react";

import { BUDGET_STEP } from "@/lib/constants";
import { formatVND, formatVNDShort, parseVNDInput } from "@/lib/format";

interface BudgetFieldProps {
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
  /** Chia ra mức/người/ngày để người dùng dễ hình dung */
  travelers?: number;
  days?: number;
  label?: string;
}

/** Thanh kéo + ô nhập ngân sách (VNĐ), đồng bộ hai chiều. */
export function BudgetField({ value, onChange, min, max, travelers, days, label = "Ngân sách cả nhóm" }: BudgetFieldProps) {
  const id = useId();
  const clamped = Math.min(Math.max(value, min), max);
  const perPersonDay = travelers && days ? Math.round(value / travelers / days / 1000) * 1000 : null;

  return (
    <div>
      <label htmlFor={id} className="text-xs font-medium text-slate-500">
        {label}
      </label>
      <div className="mt-1 flex items-center rounded-2xl bg-slate-50 px-3 ring-1 ring-inset ring-slate-200 focus-within:ring-2 focus-within:ring-brand-600">
        <Wallet className="h-5 w-5 text-brand-600" aria-hidden />
        <input
          id={id}
          inputMode="numeric"
          autoComplete="off"
          className="min-h-12 w-full border-0 bg-transparent px-2 text-xl font-bold tabular text-slate-900 focus:outline-none focus:ring-0"
          value={value ? value.toLocaleString("vi-VN") : ""}
          onChange={(e) => onChange(Math.min(parseVNDInput(e.target.value), 1_000_000_000))}
          onBlur={() => onChange(Math.round(clamped / 10_000) * 10_000)}
          aria-describedby={`${id}-hint`}
        />
        <span className="text-sm font-semibold text-slate-500">đ</span>
      </div>

      <input
        type="range"
        className="range-thumb mt-4"
        min={min}
        max={max}
        step={BUDGET_STEP}
        value={clamped}
        onChange={(e) => onChange(Number(e.target.value))}
        aria-label="Kéo để chọn ngân sách"
        aria-valuetext={formatVND(clamped)}
      />
      <div className="mt-1 flex justify-between text-[11px] text-slate-400">
        <span>{formatVNDShort(min)}</span>
        <span>{formatVNDShort(max)}</span>
      </div>
      {perPersonDay !== null && (
        <p id={`${id}-hint`} className="mt-2 text-xs text-slate-500">
          ≈ <strong className="text-slate-700">{formatVND(perPersonDay)}</strong> / người / ngày
        </p>
      )}
    </div>
  );
}
