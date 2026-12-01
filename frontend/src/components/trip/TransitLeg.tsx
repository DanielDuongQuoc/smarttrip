import { TRANSIT_META } from "@/lib/constants";
import { formatDuration, formatKm, formatVND } from "@/lib/format";
import type { TransitFromPrev } from "@/lib/types";

/** Chặng di chuyển từ điểm trước (km, phương tiện, thời gian, cước cả nhóm). */
export function TransitLeg({ transit }: { transit: TransitFromPrev }) {
  const meta = TRANSIT_META[transit.mode];
  const Icon = meta.icon;
  const vehicles = transit.mode !== "WALK" && transit.vehicles > 1 ? ` · ${transit.vehicles} xe` : "";
  return (
    <div className="relative flex items-center gap-2 py-2 pl-[3px] text-xs text-slate-500">
      <span className="z-10 flex h-6 w-6 items-center justify-center rounded-full bg-white ring-1 ring-slate-200">
        <Icon className="h-3.5 w-3.5 text-slate-600" aria-hidden />
      </span>
      <span>
        <span className="font-semibold text-slate-700">{meta.label}</span> · {formatKm(transit.distance_km)} ·{" "}
        {formatDuration(transit.duration_mins)}
        {vehicles} ·{" "}
        <span className="font-semibold text-slate-700">
          {transit.cost_vnd > 0 ? formatVND(transit.cost_vnd) : "Miễn phí"}
        </span>
      </span>
    </div>
  );
}
