"use client";

import { CloudSun, Route, Sparkles, Wallet } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { AlternativesSheet } from "@/components/trip/AlternativesSheet";
import { BudgetHeader } from "@/components/trip/BudgetHeader";
import { BudgetSheet } from "@/components/trip/BudgetSheet";
import { DayTabs } from "@/components/trip/DayTabs";
import { OptimizationNotice } from "@/components/trip/OptimizationNotice";
import { StickyActionBar } from "@/components/trip/StickyActionBar";
import { Timeline } from "@/components/trip/Timeline";
import { TipsCard } from "@/components/trip/TipsCard";
import { TripHeader } from "@/components/trip/TripHeader";
import { WeatherCard } from "@/components/trip/WeatherCard";
import { ProgressOverlay, type ProgressStep } from "@/components/ui/ProgressOverlay";
import { useToast } from "@/components/ui/Toast";
import { api, errorMessage } from "@/lib/api";
import { formatDateRange, formatVND } from "@/lib/format";
import { addRecentTrip, getLocalLocks, getOwnerToken, saveLocalLocks, saveOwnerToken } from "@/lib/storage";
import type { Activity, Alternative, Itinerary, RecalculateRequest } from "@/lib/types";

const RECALC_AI_STEPS: ProgressStep[] = [
  { label: "Giữ nguyên các ô đã khóa...", icon: Route },
  { label: "Cập nhật thời tiết & giờ mở cửa...", icon: CloudSun },
  { label: "AI đang xếp lại các ô còn lại...", icon: Sparkles },
  { label: "Đang cân đối ngân sách...", icon: Wallet },
];
const RECALC_FAST_STEPS: ProgressStep[] = [
  { label: "Đang tính lại chặng đi & giờ giấc...", icon: Route },
  { label: "Đang cân đối ngân sách...", icon: Wallet },
];

type BusyKind = null | "ai" | "fast";

function lockedFromItinerary(it: Itinerary): Set<string> {
  return new Set(it.days.flatMap((d) => d.activities.filter((a) => a.is_locked).map((a) => a.slot_id)));
}

export function TripView({ initial }: { initial: Itinerary }) {
  const router = useRouter();
  const { toast } = useToast();

  const [it, setIt] = useState(initial);
  const [dayIdx, setDayIdx] = useState(0);
  const [locked, setLocked] = useState<Set<string>>(() => lockedFromItinerary(initial));
  const [busy, setBusy] = useState<BusyKind>(null);
  const [replacing, setReplacing] = useState<Activity | null>(null);
  const [budgetOpen, setBudgetOpen] = useState(false);

  const code = it.share_code;
  const allSlotIds = useMemo(() => new Set(it.days.flatMap((d) => d.activities.map((a) => a.slot_id))), [it]);

  // Khôi phục cờ khóa chưa "chốt" (đã bấm khóa nhưng chưa tạo lại) từ localStorage
  useEffect(() => {
    const local = getLocalLocks(code);
    if (local) setLocked(new Set(local.filter((id) => allSlotIds.has(id))));
  }, [code, allSlotIds]);

  const lockedIds = useMemo(() => Array.from(locked).filter((id) => allSlotIds.has(id)), [locked, allSlotIds]);
  const day = it.days[Math.min(dayIdx, it.days.length - 1)];

  const toggleLock = useCallback(
    (slotId: string) => {
      setLocked((prev) => {
        const next = new Set(prev);
        const nowLocked = !next.has(slotId);
        if (nowLocked) next.add(slotId);
        else next.delete(slotId);
        saveLocalLocks(code, next);
        toast(nowLocked ? "Đã khóa — giữ nguyên khi tạo lại" : "Đã mở khóa", "info", 1800);
        return next;
      });
    },
    [code, toast],
  );

  /** Gọi /recalculate. Chủ sở hữu -> cập nhật tại chỗ; người khác -> fork sang link mới. */
  const recalc = useCallback(
    async (body: RecalculateRequest, kind: Exclude<BusyKind, null>, successMsg: string) => {
      setBusy(kind);
      try {
        const res = await api.recalculate(code, body, getOwnerToken(code));
        const s = res.trip_summary;
        if (res.owner_token) saveOwnerToken(res.share_code, res.owner_token);
        const nextLocks = lockedFromItinerary(res);
        saveLocalLocks(res.share_code, nextLocks);
        addRecentTrip({
          share_code: res.share_code,
          title: `${s.destination.name} · ${s.num_days} ngày`,
          subtitle: `${formatDateRange(s.start_date, s.end_date)} · ${s.num_travelers} người · ${formatVND(s.budget_target_vnd)}`,
        });
        if (res.forked_from) {
          toast("Đã tạo bản sao lịch trình của bạn (link mới) — link gốc giữ nguyên.", "success", 4500);
          router.replace(`/trip/${res.share_code}`);
          return;
        }
        setIt(res);
        setLocked(nextLocks);
        toast(successMsg);
        router.refresh(); // làm mới metadata/OG của trang
      } catch (e) {
        toast(errorMessage(e), "error", 5000);
      } finally {
        setBusy(null);
      }
    },
    [code, router, toast],
  );

  const regenerate = () =>
    recalc({ locked_slot_ids: lockedIds, mode: "ai" }, "ai", "Đã tạo lại các ô chưa khóa");

  const applyBudget = (budget: number, useAi: boolean) => {
    setBudgetOpen(false);
    void recalc(
      { budget_target_vnd: budget, locked_slot_ids: lockedIds, mode: useAi ? "ai" : "fast" },
      useAi ? "ai" : "fast",
      `Đã cập nhật ngân sách ${formatVND(budget)}`,
    );
  };

  const pickAlternative = (activity: Activity, alt: Alternative) => {
    setReplacing(null);
    void recalc(
      {
        replacements: [{ slot_id: activity.slot_id, place_id: alt.place_id }],
        locked_slot_ids: lockedIds,
        keep_unlocked: true,
        mode: "fast",
      },
      "fast",
      `Đã đổi sang ${alt.name}`,
    );
  };

  const share = async () => {
    const url = `${window.location.origin}/trip/${code}`;
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = url;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    toast("Đã sao chép link! Dán vào nhóm Zalo / Messenger nhé.");
  };

  if (!day) return null;

  return (
    <main className="pb-40">
      <div className="mx-auto max-w-md">
        <TripHeader summary={it.trip_summary} shareCode={code} />
        <div className="space-y-3 px-4 pt-4">
          <BudgetHeader summary={it.trip_summary} onAdjust={() => setBudgetOpen(true)} disabled={busy !== null} />
          <OptimizationNotice adjustments={it.budget_adjustments} warnings={it.warnings} />
        </div>
      </div>

      <div className="mt-4">
        <DayTabs days={it.days} active={dayIdx} onChange={setDayIdx} />
      </div>

      <div className="mx-auto max-w-md space-y-4 px-4 pt-4" id={`day-panel-${dayIdx}`} role="tabpanel">
        <WeatherCard weather={day.weather_forecast} />
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="text-lg font-extrabold text-slate-900">
            {day.theme || `${day.weekday}`}
          </h2>
          <span className="shrink-0 text-xs text-slate-500">
            Ngày {day.day_index}: <strong className="text-slate-700">{formatVND(day.day_total_vnd)}</strong>
          </span>
        </div>
        <Timeline
          activities={day.activities}
          lockedIds={locked}
          disabled={busy !== null}
          onToggleLock={toggleLock}
          onReplace={setReplacing}
        />
        <TipsCard tips={it.trip_summary.general_tips} />
      </div>

      <StickyActionBar lockedCount={lockedIds.length} busy={busy === "ai"} onRegenerate={regenerate} onShare={share} />

      <AlternativesSheet shareCode={code} activity={replacing} onClose={() => setReplacing(null)} onPick={pickAlternative} />
      <BudgetSheet
        open={budgetOpen}
        onClose={() => setBudgetOpen(false)}
        summary={it.trip_summary}
        lockedCount={lockedIds.length}
        onApply={applyBudget}
      />
      <ProgressOverlay
        open={busy !== null}
        title={busy === "ai" ? "Đang sắp xếp lại lịch trình" : "Đang cập nhật lịch trình"}
        steps={busy === "ai" ? RECALC_AI_STEPS : RECALC_FAST_STEPS}
        stepMs={busy === "ai" ? 2200 : 600}
      />
    </main>
  );
}
