import { ChevronDown, PiggyBank, TriangleAlert } from "lucide-react";

import { USER_FACING_WARNINGS } from "@/lib/constants";
import { formatDayMonth, formatVND } from "@/lib/format";
import type { BudgetAdjustment, PlanWarning } from "@/lib/types";

interface OptimizationNoticeProps {
  adjustments: BudgetAdjustment[];
  warnings: PlanWarning[];
}

const LEVEL_LABEL: Record<number, string> = {
  1: "Đổi quán bình dân hơn",
  2: "Đổi taxi → xe ôm",
  3: "Đổi điểm miễn phí",
};

export function OptimizationNotice({ adjustments, warnings }: OptimizationNoticeProps) {
  const shown = warnings.filter((w) => USER_FACING_WARNINGS.has(w.code));
  const unique = shown.filter((w, i) => shown.findIndex((x) => x.message === w.message) === i);
  const saving = adjustments.reduce((sum, a) => sum + a.saving_vnd, 0);

  if (!adjustments.length && !unique.length) return null;
  return (
    <div className="space-y-2">
      {adjustments.length > 0 && (
        <details className="group rounded-2xl bg-emerald-50 p-3 ring-1 ring-emerald-200">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-sm font-semibold text-emerald-800">
            <span className="flex items-center gap-2">
              <PiggyBank className="h-4 w-4" aria-hidden />
              Đã tự tối ưu {adjustments.length} chỗ · tiết kiệm {formatVND(saving)}
            </span>
            <ChevronDown className="h-4 w-4 transition group-open:rotate-180" aria-hidden />
          </summary>
          <ul className="mt-2 space-y-1.5 text-xs text-emerald-900">
            {adjustments.map((a, i) => (
              <li key={`${a.date}-${i}`} className="flex justify-between gap-2">
                <span>
                  <span className="font-semibold">{LEVEL_LABEL[a.level] ?? "Tối ưu"}</span> ({formatDayMonth(a.date)}):{" "}
                  {a.before} → {a.after}
                </span>
                <span className="shrink-0 font-semibold">−{formatVND(a.saving_vnd)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {unique.length > 0 && (
        <ul className="space-y-1.5 rounded-2xl bg-amber-50 p-3 text-xs text-amber-900 ring-1 ring-amber-200">
          {unique.slice(0, 4).map((w) => (
            <li key={`${w.code}-${w.message}`} className="flex items-start gap-2">
              <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
              <span>{w.message}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
