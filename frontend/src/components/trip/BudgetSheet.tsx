"use client";

import { Lock, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import { BudgetField } from "@/components/home/BudgetField";
import { BottomSheet } from "@/components/ui/BottomSheet";
import { Button } from "@/components/ui/Button";
import { BUDGET_MAX, BUDGET_MIN } from "@/lib/constants";
import { formatVND } from "@/lib/format";
import type { TripSummary } from "@/lib/types";

interface BudgetSheetProps {
  open: boolean;
  onClose: () => void;
  summary: TripSummary;
  lockedCount: number;
  onApply: (budget: number, useAi: boolean) => void;
}

export function BudgetSheet({ open, onClose, summary, lockedCount, onApply }: BudgetSheetProps) {
  const [budget, setBudget] = useState(summary.budget_target_vnd);
  const [useAi, setUseAi] = useState(false);

  useEffect(() => {
    if (open) setBudget(summary.budget_target_vnd);
  }, [open, summary.budget_target_vnd]);

  const max = Math.max(BUDGET_MAX, summary.budget_target_vnd * 2);
  const delta = budget - summary.budget_target_vnd;

  return (
    <BottomSheet
      open={open}
      onClose={onClose}
      title="Điều chỉnh ngân sách"
      description={`Hiện tại: ${formatVND(summary.budget_target_vnd)} · Dự kiến: ${formatVND(summary.estimated_total_vnd)}`}
      footer={
        <Button size="lg" className="w-full" disabled={budget < 100_000} onClick={() => onApply(budget, useAi)}>
          Áp dụng {delta !== 0 && `(${delta > 0 ? "+" : "−"}${formatVND(Math.abs(delta))})`}
        </Button>
      }
    >
      <BudgetField
        value={budget}
        onChange={setBudget}
        min={BUDGET_MIN}
        max={max}
        travelers={summary.num_travelers}
        days={summary.num_days}
        label="Ngân sách mục tiêu mới"
      />
      <p className="mt-4 flex items-start gap-2 rounded-2xl bg-slate-50 p-3 text-xs text-slate-600">
        <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-600" aria-hidden />
        {lockedCount > 0
          ? `${lockedCount} ô đã khóa được giữ nguyên; các ô còn lại sẽ được tối ưu theo ngân sách mới.`
          : "Mẹo: khóa các điểm bạn thích trước khi đổi ngân sách để giữ chúng lại."}
      </p>
      <label className="mt-3 flex cursor-pointer items-start gap-3 rounded-2xl p-3 ring-1 ring-slate-200">
        <input
          type="checkbox"
          className="mt-0.5 h-5 w-5 rounded border-slate-300 text-brand-600 focus:ring-brand-600"
          checked={useAi}
          onChange={(e) => setUseAi(e.target.checked)}
        />
        <span className="text-sm">
          <span className="flex items-center gap-1 font-semibold text-slate-800">
            <Sparkles className="h-3.5 w-3.5 text-brand-600" aria-hidden /> Nhờ AI sắp xếp lại
          </span>
          <span className="text-xs text-slate-500">
            Chậm hơn và tính vào giới hạn 10 lượt/giờ. Bỏ chọn để tối ưu nhanh tức thì.
          </span>
        </span>
      </label>
    </BottomSheet>
  );
}
