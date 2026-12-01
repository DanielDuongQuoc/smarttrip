/** Diễn giải thời tiết (mã WMO của Open-Meteo) + lời khuyên trang phục / di chuyển. */

import {
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudRain,
  CloudSun,
  Snowflake,
  Sun,
  type LucideIcon,
} from "lucide-react";

import { SESSION_SHORT } from "@/lib/constants";
import type { DailyWeather, SessionWeather } from "@/lib/types";

export function weatherInfo(code: number | null): { label: string; icon: LucideIcon } {
  if (code === null) return { label: "Chưa rõ", icon: Cloud };
  if (code === 0) return { label: "Trời quang", icon: Sun };
  if (code <= 2) return { label: "Ít mây", icon: CloudSun };
  if (code === 3) return { label: "Nhiều mây", icon: Cloud };
  if (code === 45 || code === 48) return { label: "Sương mù", icon: CloudFog };
  if (code >= 51 && code <= 57) return { label: "Mưa phùn", icon: CloudDrizzle };
  if ((code >= 61 && code <= 67) || (code >= 80 && code <= 82)) return { label: "Có mưa", icon: CloudRain };
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return { label: "Tuyết", icon: Snowflake };
  if (code >= 95) return { label: "Dông", icon: CloudLightning };
  return { label: "Nhiều mây", icon: Cloud };
}

function values(sessions: SessionWeather[], pick: (s: SessionWeather) => number | null): number[] {
  return sessions.map(pick).filter((v): v is number => v !== null);
}

export interface DaySummary {
  available: boolean;
  minTemp: number | null;
  maxTemp: number | null;
  maxRain: number | null;
  worstCode: number | null;
  rainySessions: SessionWeather[];
}

export function summarizeDay(day: DailyWeather): DaySummary {
  const s = day.sessions;
  const mins = values(s, (x) => x.min_temperature_c);
  const maxs = values(s, (x) => x.max_temperature_c);
  const rains = values(s, (x) => x.max_precipitation_probability);
  const codes = values(s, (x) => x.worst_weather_code);
  return {
    available: day.status === "FORECAST",
    minTemp: mins.length ? Math.round(Math.min(...mins)) : null,
    maxTemp: maxs.length ? Math.round(Math.max(...maxs)) : null,
    maxRain: rains.length ? Math.round(Math.max(...rains)) : null,
    worstCode: codes.length ? Math.max(...codes) : null,
    rainySessions: s.filter((x) => x.prefer_indoor),
  };
}

/** Lời khuyên ngắn gọn cho ngày đó. */
export function dayAdvice(day: DailyWeather): string[] {
  const sum = summarizeDay(day);
  if (!sum.available) {
    return ["Chưa có dự báo (chỉ có trong 16 ngày tới) — mang theo áo mưa mỏng cho chắc."];
  }
  const tips: string[] = [];
  if (sum.rainySessions.length) {
    const when = sum.rainySessions.map((s) => SESSION_SHORT[s.session].toLowerCase()).join(", ");
    tips.push(`Mưa nhiều buổi ${when}: mang áo mưa/ô, ưu tiên taxi thay vì xe máy; lịch đã chọn điểm trong nhà.`);
  } else if ((sum.maxRain ?? 0) >= 30) {
    tips.push("Có thể mưa rải rác — bỏ sẵn áo mưa mỏng trong balo.");
  }
  if (sum.minTemp !== null && sum.minTemp < 14) tips.push("Trời lạnh: mặc áo ấm, khăn quàng khi ra ngoài buổi tối.");
  else if (sum.minTemp !== null && sum.minTemp < 19) tips.push("Se lạnh sáng/tối: mang áo khoác mỏng.");
  if (sum.maxTemp !== null && sum.maxTemp >= 33) tips.push("Nắng nóng: kem chống nắng, mũ rộng vành, uống đủ nước.");
  if (!tips.length) tips.push("Thời tiết thuận lợi — trang phục thoải mái, giày đi bộ êm chân.");
  return tips;
}
