"use client";

import { CloudSun, Route, Sparkles, Wallet, WandSparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { AdvancedOptions } from "@/components/home/AdvancedOptions";
import { BudgetField } from "@/components/home/BudgetField";
import { DateRangeFields } from "@/components/home/DateRangeFields";
import { DestinationPicker } from "@/components/home/DestinationPicker";
import { FormSection } from "@/components/home/FormSection";
import { GroupTypePicker } from "@/components/home/GroupTypePicker";
import { TravelerStepper } from "@/components/home/TravelerStepper";
import { Button } from "@/components/ui/Button";
import { ProgressOverlay, type ProgressStep } from "@/components/ui/ProgressOverlay";
import { useToast } from "@/components/ui/Toast";
import { api, errorMessage } from "@/lib/api";
import { BUDGET_MAX, BUDGET_MIN, GROUP_LABEL, GROUP_OPTIONS, MAX_TRAVELERS } from "@/lib/constants";
import { addDays, diffDays, formatDateRange, formatVND, todayVN } from "@/lib/format";
import { addRecentTrip, saveOwnerToken } from "@/lib/storage";
import type { Destination, Pace, TravelGroupType } from "@/lib/types";

const GENERATE_STEPS: ProgressStep[] = [
  { label: "Đang lấy dữ liệu thời tiết...", icon: CloudSun },
  { label: "Đang lọc giờ mở cửa & tuyến đường...", icon: Route },
  { label: "Đang cân đối ngân sách...", icon: Wallet },
  { label: "AI đang viết gợi ý kiểu người địa phương...", icon: Sparkles },
];

interface TripFormProps {
  initialDestinations: Destination[];
}

export function TripForm({ initialDestinations }: TripFormProps) {
  const router = useRouter();
  const { toast } = useToast();

  const [destinations, setDestinations] = useState(initialDestinations);
  const [loadingDest, setLoadingDest] = useState(false);
  const [slug, setSlug] = useState(initialDestinations[0]?.slug ?? "");

  const today = useMemo(() => todayVN(), []);
  const [startDate, setStartDate] = useState(() => addDays(todayVN(), 7));
  const [endDate, setEndDate] = useState(() => addDays(todayVN(), 9));
  const [group, setGroup] = useState<TravelGroupType>("COUPLE");
  const [travelers, setTravelers] = useState(2);
  const [budget, setBudget] = useState(5_000_000);
  const [pace, setPace] = useState<Pace>("balanced");
  const [roomPrice, setRoomPrice] = useState(0);
  const [phase, setPhase] = useState<"idle" | "loading" | "done">("idle");

  const loadDestinations = useCallback(async () => {
    setLoadingDest(true);
    try {
      const list = await api.listDestinations();
      setDestinations(list);
      setSlug((s) => s || list[0]?.slug || "");
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setLoadingDest(false);
    }
  }, [toast]);

  useEffect(() => {
    if (!initialDestinations.length) void loadDestinations();
  }, [initialDestinations.length, loadDestinations]);

  const groupOpt = GROUP_OPTIONS.find((g) => g.value === group) ?? GROUP_OPTIONS[0]!;
  const days = diffDays(startDate, endDate) + 1;
  const destination = destinations.find((d) => d.slug === slug);

  function changeGroup(g: TravelGroupType) {
    setGroup(g);
    const opt = GROUP_OPTIONS.find((o) => o.value === g);
    if (opt?.fixedCount) setTravelers(opt.fixedCount);
    else if (travelers < 2) setTravelers(opt?.defaultCount ?? 2);
  }

  function validate(): string | null {
    if (!slug) return "Hãy chọn điểm đến";
    if (startDate < today) return "Ngày đi không được ở quá khứ";
    if (days < 1 || days > 7) return "Chuyến đi từ 1 đến 7 ngày";
    if (budget < 100_000) return "Ngân sách tối thiểu 100.000đ";
    return null;
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const err = validate();
    if (err) return toast(err, "error");

    setPhase("loading");
    try {
      const res = await api.generate({
        destination_slug: slug,
        start_date: startDate,
        end_date: endDate,
        num_travelers: travelers,
        travel_group_type: group,
        budget_target_vnd: budget,
        accommodation_per_room_night_vnd: roomPrice,
        pace,
      });
      if (res.owner_token) saveOwnerToken(res.share_code, res.owner_token);
      const s = res.trip_summary;
      addRecentTrip({
        share_code: res.share_code,
        title: `${s.destination.name} · ${s.num_days} ngày`,
        subtitle: `${formatDateRange(s.start_date, s.end_date)} · ${s.num_travelers} người · ${formatVND(s.budget_target_vnd)}`,
      });
      setPhase("done");
      router.push(`/trip/${res.share_code}`);
    } catch (e2) {
      setPhase("idle");
      toast(errorMessage(e2), "error", 5000);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3" noValidate>
      <FormSection step={1} title="Bạn muốn đi đâu?">
        <DestinationPicker
          destinations={destinations}
          value={slug}
          onChange={setSlug}
          loading={loadingDest}
          onRetry={loadDestinations}
        />
      </FormSection>

      <FormSection step={2} title="Thời gian" hint={`${days} ngày ${Math.max(days - 1, 0)} đêm`}>
        <DateRangeFields
          today={today}
          startDate={startDate}
          endDate={endDate}
          onChange={(s, en) => {
            setStartDate(s);
            setEndDate(en);
          }}
        />
      </FormSection>

      <FormSection step={3} title="Đi cùng ai?">
        <GroupTypePicker value={group} onChange={changeGroup} />
        <div className="mt-3">
          <TravelerStepper
            value={travelers}
            min={2}
            max={MAX_TRAVELERS}
            locked={Boolean(groupOpt.fixedCount)}
            onChange={setTravelers}
          />
        </div>
      </FormSection>

      <FormSection step={4} title="Ngân sách dự kiến" hint="đã gồm ăn, vé, di chuyển">
        <BudgetField
          value={budget}
          onChange={setBudget}
          min={BUDGET_MIN}
          max={BUDGET_MAX}
          travelers={travelers}
          days={days}
        />
      </FormSection>

      <AdvancedOptions pace={pace} onPaceChange={setPace} roomPrice={roomPrice} onRoomPriceChange={setRoomPrice} />

      {/* CTA cố định đáy màn hình — trong tầm ngón cái */}
      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-slate-200/80 bg-white/95 backdrop-blur">
        <div className="mx-auto max-w-md px-4 pt-3 pb-safe">
          <p className="mb-2 truncate text-center text-xs text-slate-500">
            {destination?.name ?? "Chọn điểm đến"} · {days} ngày · {travelers} người ({GROUP_LABEL[group]}) ·{" "}
            <strong className="text-slate-700">{formatVND(budget)}</strong>
          </p>
          <Button
            type="submit"
            size="lg"
            className="w-full"
            loading={phase !== "idle"}
            icon={<WandSparkles className="h-5 w-5" aria-hidden />}
          >
            Tạo lịch trình
          </Button>
        </div>
      </div>

      <ProgressOverlay
        open={phase !== "idle"}
        done={phase === "done"}
        title={`Đang tạo lịch trình ${destination?.name ?? ""}`}
        subtitle="Thường mất 10–25 giây. Đừng tắt trang nhé!"
        steps={GENERATE_STEPS}
      />
    </form>
  );
}
