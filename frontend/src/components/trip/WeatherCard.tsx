import { clsx } from "clsx";
import { Droplets, Lightbulb, Umbrella } from "lucide-react";

import { SESSION_SHORT } from "@/lib/constants";
import { dayAdvice, summarizeDay, weatherInfo } from "@/lib/weather";
import type { DailyWeather } from "@/lib/types";

/** Thẻ thời tiết đầu ngày: nhiệt độ, xác suất mưa theo buổi + lời khuyên trang phục / di chuyển. */
export function WeatherCard({ weather }: { weather: DailyWeather }) {
  const sum = summarizeDay(weather);
  const main = weatherInfo(sum.worstCode);
  const MainIcon = main.icon;
  const advice = dayAdvice(weather);

  return (
    <section
      aria-label="Thời tiết"
      className={clsx(
        "rounded-3xl p-4 ring-1",
        sum.rainySessions.length ? "bg-sky-50 ring-sky-200" : "bg-gradient-to-br from-amber-50 to-white ring-amber-100",
      )}
    >
      {sum.available ? (
        <>
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white shadow-sm">
                <MainIcon className="h-7 w-7 text-sky-600" aria-hidden />
              </span>
              <div>
                <p className="text-xl font-extrabold tabular text-slate-900">
                  {sum.minTemp}° – {sum.maxTemp}°C
                </p>
                <p className="text-xs text-slate-600">{main.label}</p>
              </div>
            </div>
            <div className="text-right">
              <p className="flex items-center justify-end gap-1 text-lg font-bold tabular text-sky-700">
                <Droplets className="h-4 w-4" aria-hidden /> {sum.maxRain ?? 0}%
              </p>
              <p className="text-[11px] text-slate-500">khả năng mưa cao nhất</p>
            </div>
          </div>

          <ul className="mt-3 grid grid-cols-3 gap-2">
            {weather.sessions.map((s) => {
              const info = weatherInfo(s.worst_weather_code);
              const Icon = info.icon;
              return (
                <li
                  key={s.session}
                  className={clsx(
                    "flex flex-col items-center rounded-2xl bg-white/80 px-2 py-2 text-center",
                    s.prefer_indoor && "ring-2 ring-sky-300",
                  )}
                >
                  <span className="text-[11px] font-semibold text-slate-500">{SESSION_SHORT[s.session]}</span>
                  <Icon className="my-1 h-5 w-5 text-slate-600" aria-label={info.label} />
                  <span className="text-sm font-bold tabular">
                    {s.avg_temperature_c !== null ? `${Math.round(s.avg_temperature_c)}°` : "–"}
                  </span>
                  <span
                    className={clsx(
                      "flex items-center gap-0.5 text-[11px] tabular",
                      s.prefer_indoor ? "font-semibold text-sky-700" : "text-slate-500",
                    )}
                  >
                    {s.prefer_indoor && <Umbrella className="h-3 w-3" aria-hidden />}
                    {s.avg_precipitation_probability !== null ? `${Math.round(s.avg_precipitation_probability)}%` : "–"}
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      ) : (
        <p className="text-sm font-semibold text-slate-700">Chưa có dự báo thời tiết cho ngày này</p>
      )}

      <ul className="mt-3 space-y-1.5">
        {advice.map((a) => (
          <li key={a} className="flex items-start gap-2 text-xs text-slate-700">
            <Lightbulb className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" aria-hidden />
            {a}
          </li>
        ))}
      </ul>
    </section>
  );
}
