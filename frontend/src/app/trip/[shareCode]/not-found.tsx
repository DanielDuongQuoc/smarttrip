import { MapPinOff } from "lucide-react";
import Link from "next/link";

import { buttonClass } from "@/components/ui/Button";

export default function TripNotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center px-6 text-center">
      <span className="flex h-16 w-16 items-center justify-center rounded-full bg-slate-100">
        <MapPinOff className="h-8 w-8 text-slate-400" aria-hidden />
      </span>
      <h1 className="mt-4 text-xl font-bold">Không tìm thấy lịch trình</h1>
      <p className="mt-2 text-sm text-slate-500">Link có thể đã hết hạn (180 ngày) hoặc gõ sai mã chia sẻ.</p>
      <Link href="/" className={buttonClass("primary", "lg", "mt-6 w-full")}>
        Tạo lịch trình mới
      </Link>
    </main>
  );
}
