import { ActivityCard } from "@/components/trip/ActivityCard";
import { TransitLeg } from "@/components/trip/TransitLeg";
import { SESSION_META } from "@/lib/constants";
import type { Activity, SessionName } from "@/lib/types";

interface TimelineProps {
  activities: Activity[];
  lockedIds: Set<string>;
  disabled?: boolean;
  onToggleLock: (slotId: string) => void;
  onReplace: (activity: Activity) => void;
}

const ORDER: SessionName[] = ["MORNING", "AFTERNOON", "EVENING"];

/** Dòng thời gian theo buổi: [chặng di chuyển] → [thẻ hoạt động]. */
export function Timeline({ activities, lockedIds, disabled, onToggleLock, onReplace }: TimelineProps) {
  if (!activities.length) {
    return (
      <p className="rounded-2xl bg-white p-6 text-center text-sm text-slate-500 ring-1 ring-slate-200">
        Ngày này chưa có hoạt động phù hợp. Thử “Tạo lại các ô chưa khóa” hoặc tăng ngân sách.
      </p>
    );
  }

  return (
    <div className="space-y-5">
      {ORDER.map((session) => {
        const items = activities.filter((a) => a.session === session);
        if (!items.length) return null;
        const meta = SESSION_META[session];
        const Icon = meta.icon;
        return (
          <section key={session} aria-label={meta.label}>
            <h3 className="mb-2 flex items-center gap-2 text-sm font-bold text-slate-800">
              <Icon className="h-4 w-4 text-amber-500" aria-hidden />
              {meta.label}
              <span className="text-xs font-medium text-slate-400">{meta.time}</span>
            </h3>
            <ol className="ml-2 space-y-1 border-l-2 border-dashed border-slate-200 pl-4">
              {items.map((a) => (
                <li key={a.slot_id}>
                  {a.transit_from_prev && (
                    <div className="-ml-[29px]">
                      <TransitLeg transit={a.transit_from_prev} />
                    </div>
                  )}
                  <div className="relative pb-2">
                    <span
                      className="absolute -left-[23px] top-5 h-3 w-3 rounded-full border-2 border-white bg-brand-500 shadow"
                      aria-hidden
                    />
                    <ActivityCard
                      activity={a}
                      locked={lockedIds.has(a.slot_id)}
                      disabled={disabled}
                      onToggleLock={() => onToggleLock(a.slot_id)}
                      onReplace={() => onReplace(a)}
                    />
                  </div>
                </li>
              ))}
            </ol>
          </section>
        );
      })}
    </div>
  );
}
