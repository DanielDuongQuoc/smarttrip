"use client";

import { ChevronRight, History } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { getRecentTrips, type RecentTrip } from "@/lib/storage";

/** Lịch trình đã tạo trên thiết bị này (localStorage — không cần tài khoản). */
export function RecentTrips() {
  const [trips, setTrips] = useState<RecentTrip[]>([]);

  useEffect(() => setTrips(getRecentTrips()), []);

  if (!trips.length) return null;
  return (
    <section className="mt-8">
      <h2 className="mb-2 flex items-center gap-1.5 text-sm font-bold text-slate-700">
        <History className="h-4 w-4" aria-hidden /> Lịch trình gần đây
      </h2>
      <ul className="divide-y divide-slate-100 overflow-hidden rounded-2xl bg-white ring-1 ring-slate-200/70">
        {trips.map((t) => (
          <li key={t.share_code}>
            <Link
              href={`/trip/${t.share_code}`}
              className="flex min-h-14 items-center justify-between gap-3 px-4 py-2.5 active:bg-slate-50"
            >
              <span className="min-w-0">
                <span className="block truncate text-sm font-semibold text-slate-900">{t.title}</span>
                <span className="block truncate text-xs text-slate-500">{t.subtitle}</span>
              </span>
              <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
