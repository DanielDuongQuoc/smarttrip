/** Hằng số giao diện — nhãn tiếng Việt, icon, giới hạn input (đồng bộ backend). */

import {
  Baby,
  Bike,
  Car,
  Coffee,
  Footprints,
  Heart,
  PartyPopper,
  Sparkles,
  Sun,
  Sunrise,
  Sunset,
  Ticket,
  UserRound,
  Utensils,
  type LucideIcon,
} from "lucide-react";

import type { Pace, PlaceCategory, SessionName, TransitMode, TravelGroupType, WeatherTag } from "@/lib/types";

export const MAX_TRIP_DAYS = 7;
export const MAX_TRAVELERS = 20;
export const BUDGET_MIN = 500_000;
export const BUDGET_MAX = 50_000_000;
export const BUDGET_STEP = 100_000;

export interface GroupOption {
  value: TravelGroupType;
  label: string;
  hint: string;
  icon: LucideIcon;
  fixedCount?: number;
  defaultCount: number;
}

export const GROUP_OPTIONS: GroupOption[] = [
  { value: "COUPLE", label: "Cặp đôi", hint: "2 người", icon: Heart, fixedCount: 2, defaultCount: 2 },
  { value: "FAMILY", label: "Gia đình có trẻ nhỏ", hint: "Lịch nhẹ nhàng", icon: Baby, defaultCount: 4 },
  { value: "FRIENDS", label: "Nhóm bạn", hint: "Vui chơi, ăn uống", icon: PartyPopper, defaultCount: 4 },
  { value: "SOLO", label: "Đi một mình", hint: "1 người", icon: UserRound, fixedCount: 1, defaultCount: 1 },
];

export const GROUP_LABEL: Record<TravelGroupType, string> = {
  COUPLE: "Cặp đôi",
  FAMILY: "Gia đình",
  FRIENDS: "Nhóm bạn",
  SOLO: "Một mình",
};

export const PACE_OPTIONS: { value: Pace; label: string; hint: string }[] = [
  { value: "relaxed", label: "Thư thả", hint: "≤ 2 điểm/buổi" },
  { value: "balanced", label: "Vừa phải", hint: "≤ 3 điểm/buổi" },
  { value: "packed", label: "Dày đặc", hint: "≤ 4 điểm/buổi" },
];

export const SESSION_META: Record<SessionName, { label: string; time: string; icon: LucideIcon }> = {
  MORNING: { label: "Buổi sáng", time: "07:00 – 11:30", icon: Sunrise },
  AFTERNOON: { label: "Buổi chiều", time: "13:00 – 17:30", icon: Sun },
  EVENING: { label: "Buổi tối", time: "18:00 – 22:30", icon: Sunset },
};

export const SESSION_SHORT: Record<SessionName, string> = {
  MORNING: "Sáng",
  AFTERNOON: "Chiều",
  EVENING: "Tối",
};

export const CATEGORY_META: Record<PlaceCategory, { label: string; icon: LucideIcon }> = {
  ATTRACTION: { label: "Tham quan", icon: Ticket },
  RESTAURANT: { label: "Ăn uống", icon: Utensils },
  CAFE: { label: "Cà phê", icon: Coffee },
  NIGHTLIFE: { label: "Về đêm", icon: Sparkles },
};

export const WEATHER_TAG_META: Record<WeatherTag, { label: string; className: string }> = {
  INDOOR: { label: "Trong nhà", className: "bg-sky-50 text-sky-700 ring-sky-200" },
  COVERED: { label: "Có mái che", className: "bg-violet-50 text-violet-700 ring-violet-200" },
  OUTDOOR: { label: "Ngoài trời", className: "bg-amber-50 text-amber-700 ring-amber-200" },
};

export const TRANSIT_META: Record<TransitMode, { label: string; icon: LucideIcon }> = {
  WALK: { label: "Đi bộ", icon: Footprints },
  MOTORBIKE: { label: "Xe ôm", icon: Bike },
  TAXI: { label: "Taxi", icon: Car },
};

/** Cảnh báo nào đáng hiển thị cho người dùng (còn lại là log kỹ thuật). */
export const USER_FACING_WARNINGS = new Set([
  "BUDGET_EXCEEDED",
  "WEATHER_UNAVAILABLE",
  "WEATHER_API_ERROR",
  "AI_UNAVAILABLE_FALLBACK",
  "AI_DISABLED",
  "DAY_FILLED_BY_FALLBACK",
  "LOCKED_HOURS_CONFLICT",
  "LOCKED_PLACE_REMOVED",
  "OPENING_HOURS_CONFLICT_REMOVED",
]);
