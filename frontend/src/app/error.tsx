"use client";

import { TriangleAlert } from "lucide-react";
import Link from "next/link";

import { Button, buttonClass } from "@/components/ui/Button";

export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center px-6 text-center">
      <span className="flex h-16 w-16 items-center justify-center rounded-full bg-amber-50">
        <TriangleAlert className="h-8 w-8 text-amber-500" aria-hidden />
      </span>
      <h1 className="mt-4 text-xl font-bold">Có lỗi xảy ra</h1>
      <p className="mt-2 text-sm text-slate-500">Máy chủ đang bận hoặc mất kết nối. Vui lòng thử lại.</p>
      <div className="mt-6 grid w-full gap-2">
        <Button size="lg" onClick={reset}>
          Thử lại
        </Button>
        <Link href="/" className={buttonClass("secondary", "lg")}>
          Về trang chủ
        </Link>
      </div>
    </main>
  );
}
