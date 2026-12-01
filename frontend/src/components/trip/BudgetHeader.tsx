import { clsx } from "clsx";
import { BedDouble, Car, SlidersHorizontal, Ticket, Utensils, type LucideIcon } from "lucide-react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { formatVND } from "@/lib/format";
import type { BudgetStatus, TripSummary } from "@/lib/types";

const STATUS: Record<BudgetStatus, { label: string; bar: string; tone: "green" | "amber" | "red"; text: string }> = {
  WITHIN: { label: "Trong ngân sách", bar: "bg-emerald-500", tone: "green", text: "text-emerald-700" },
  TIGHT: { label: "Sát ngân sách", bar: "bg-amber-500", tone: "amber", text: "text-amber-700" },
  OVER: { label: "Vượt ngân sách", bar: "bg-red-500", tone: "red", text: "text-red-600" },
};

interface BudgetHeaderProps {
  summary: TripSummary;
  onAdjust: () => void;
  disabled?: boolean;
}

/** Thanh tiến độ chi phí + phân bổ Ăn uống / Vé tham quan / Di chuyển (số liệu do backend tính). */
export function BudgetHeader({ summary: s, onAdjust, disabled }: BudgetHeaderProps) {
  const st = STATUS[s.budget_status];
  const cb = s.cost_breakdown;
  const pct = s.budget_target_vnd > 0 ? (s.estimated_total_vnd / s.budget_target_vnd) * 100 : 0;
  const total = Math.max(cb.total_vnd, 1);

  const rows: { label: string; value: number; icon: LucideIcon; color: string }[] = [
    { label: "Ăn uống", value: cb.food_vnd, icon: Utensils, color: "bg-orange-400" },
    { label: "Vé tham quan", value: cb.tickets_vnd, icon: Ticket, color: "bg-sky-500" },
    { label: "Di chuyển", value: cb.transit_vnd, icon: Car, color: "bg-violet-500" },
  ];
  if (cb.accommodation_vnd > 0) {
    rows.push({ label: "Lưu trú", value: cb.accommodation_vnd, icon: BedDouble, color: "bg-slate-400" });
  }

  return (
    <section aria-label="Ngân sách" className="rounded-3xl bg-white p-4 shadow-sm ring-1 ring-slate-200/70">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium text-slate-500">Chi phí dự kiến</p>
          <p className="mt-0.5 text-[26px] font-extrabold leading-none tabular text-slate-900">
            {formatVND(s.estimated_total_vnd)}
          </p>
          <p className="mt-1 text-xs text-slate-500">≈ {formatVND(s.per_person_vnd)} / người</p>
        </div>
        <div className="text-right">
          <p className="text-xs font-medium text-slate-500">Ngân sách</p>
          <p className="mt-0.5 font-bold tabular text-slate-800">{formatVND(s.budget_target_vnd)}</p>
          <Badge tone={st.tone} className="mt-1">
            {st.label}
          </Badge>
        </div>
      </div>

      <div
        className="mt-4 h-3 overflow-hidden rounded-full bg-slate-100"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(Math.min(pct, 100))}
        aria-label="Tỷ lệ chi phí so với ngân sách"
      >
        <div className={clsx("h-full rounded-full transition-[width] duration-700", st.bar)} style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
      <p className={clsx("mt-1.5 text-sm font-semibold", st.text)}>
        {s.remaining_vnd >= 0
          ? `Còn dư ${formatVND(s.remaining_vnd)} (${Math.round(pct)}%)`
          : `Vượt ${formatVND(-s.remaining_vnd)} (${Math.round(pct)}%)`}
      </p>

      {/* Thanh phân bổ chồng */}
      <div className="mt-4 flex h-2 overflow-hidden rounded-full bg-slate-100" aria-hidden>
        {rows.map((r) => (
          <div key={r.label} className={r.color} style={{ width: `${(r.value / total) * 100}%` }} />
        ))}
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2.5">
        {rows.map(({ label, value, icon: Icon, color }) => (
          <div key={label} className="flex items-center gap-2">
            <span className={clsx("flex h-7 w-7 items-center justify-center rounded-lg text-white", color)}>
              <Icon className="h-3.5 w-3.5" aria-hidden />
            </span>
            <div className="min-w-0">
              <dt className="text-[11px] text-slate-500">{label}</dt>
              <dd className="text-sm font-bold tabular text-slate-800">{formatVND(value)}</dd>
            </div>
          </div>
        ))}
      </dl>

      <Button
        variant="secondary"
        className="mt-4 w-full"
        onClick={onAdjust}
        disabled={disabled}
        icon={<SlidersHorizontal className="h-4 w-4" aria-hidden />}
      >
        Điều chỉnh ngân sách
      </Button>
    </section>
  );
}
