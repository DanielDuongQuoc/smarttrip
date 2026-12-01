/** Tiêu đề & mô tả chia sẻ (Open Graph / Zalo / Messenger / Facebook). */

import { GROUP_LABEL } from "@/lib/constants";
import { formatDateRange, formatVND } from "@/lib/format";
import type { Itinerary } from "@/lib/types";

/** VD: "Lịch trình Đà Lạt 3 ngày - Ngân sách 3.500.000đ" */
export function buildShareTitle(it: Itinerary): string {
  const s = it.trip_summary;
  return `Lịch trình ${s.destination.name} ${s.num_days} ngày - Ngân sách ${formatVND(s.budget_target_vnd)}`;
}

export function tripHighlights(it: Itinerary, limit = 3): string[] {
  return it.days
    .flatMap((d) => d.activities)
    .filter((a) => a.category === "ATTRACTION")
    .slice(0, limit)
    .map((a) => a.name.replace(/\s*\(.*?\)\s*/g, "").trim());
}

export function buildShareDescription(it: Itinerary): string {
  const s = it.trip_summary;
  const highlights = tripHighlights(it);
  return [
    `${formatDateRange(s.start_date, s.end_date)} · ${s.num_travelers} người (${GROUP_LABEL[s.travel_group_type]})`,
    highlights.length ? `Điểm nhấn: ${highlights.join(", ")}` : null,
    `Dự kiến ${formatVND(s.estimated_total_vnd)} (~${formatVND(s.per_person_vnd)}/người)`,
  ]
    .filter(Boolean)
    .join(" · ");
}
