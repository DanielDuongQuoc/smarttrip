import { CloudSun, Clock, Wallet } from "lucide-react";

import { RecentTrips } from "@/components/home/RecentTrips";
import { TripForm } from "@/components/home/TripForm";
import { fetchDestinationsServer } from "@/lib/api";
import type { Destination } from "@/lib/types";

// Luôn render theo yêu cầu: danh sách điểm đến lấy trực tiếp từ API (không phụ thuộc backend lúc build)
export const dynamic = "force-dynamic";

const PILLARS = [
  { icon: Wallet, label: "Vừa ngân sách" },
  { icon: CloudSun, label: "Né mưa" },
  { icon: Clock, label: "Đúng giờ mở cửa" },
];

export default async function HomePage() {
  let destinations: Destination[] = [];
  try {
    destinations = await fetchDestinationsServer();
  } catch {
    // TripForm sẽ thử tải lại từ trình duyệt
  }

  return (
    <main className="mx-auto max-w-md px-4 pb-36 pt-5">
      <header className="mb-5">
        <div className="flex items-center gap-2">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-600 text-lg font-extrabold text-white">
            S
          </span>
          <span className="text-lg font-extrabold tracking-tight text-slate-900">
            SmartTrip <span className="text-brand-600">AI</span>
          </span>
        </div>
        <h1 className="mt-4 text-[26px] font-extrabold leading-tight text-slate-900">
          Lịch trình tự túc
          <br />
          <span className="text-brand-600">xong trong 20 giây</span>
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          Chỉ chọn nơi đến, ngày đi và ngân sách — không cần đăng nhập, chia sẻ link cho cả nhóm.
        </p>
        <ul className="mt-3 flex flex-wrap gap-2">
          {PILLARS.map(({ icon: Icon, label }) => (
            <li
              key={label}
              className="inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1 text-xs font-medium text-slate-700 ring-1 ring-slate-200"
            >
              <Icon className="h-3.5 w-3.5 text-brand-600" aria-hidden />
              {label}
            </li>
          ))}
        </ul>
      </header>

      <TripForm initialDestinations={destinations} />
      <RecentTrips />

      <footer className="mt-10 text-center text-xs text-slate-400">
        Dữ liệu thời tiết: Open-Meteo · Địa điểm đã kiểm duyệt, không do AI bịa ra
      </footer>
    </main>
  );
}
