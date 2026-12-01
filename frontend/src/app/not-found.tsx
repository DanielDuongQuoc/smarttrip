import Link from "next/link";

import { buttonClass } from "@/components/ui/Button";

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center px-6 text-center">
      <p className="text-5xl font-extrabold text-brand-600">404</p>
      <h1 className="mt-3 text-xl font-bold">Trang không tồn tại</h1>
      <Link href="/" className={buttonClass("primary", "lg", "mt-6 w-full")}>
        Về trang chủ
      </Link>
    </main>
  );
}
