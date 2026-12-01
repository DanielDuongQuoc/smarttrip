"use client";

import { clsx } from "clsx";
import { Check, LoaderCircle, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";

export interface ProgressStep {
  label: string;
  icon: LucideIcon;
}

interface ProgressOverlayProps {
  open: boolean;
  title: string;
  subtitle?: string;
  steps: ProgressStep[];
  /** Đánh dấu hoàn tất tất cả bước (VD khi API trả về). */
  done?: boolean;
  stepMs?: number;
}

/** Loading đa bước: các bước lần lượt sáng lên theo thời gian, bước cuối chờ tới khi API xong. */
export function ProgressOverlay({ open, title, subtitle, steps, done = false, stepMs = 2200 }: ProgressOverlayProps) {
  const [active, setActive] = useState(0);

  useEffect(() => {
    if (!open) {
      setActive(0);
      return;
    }
    const timers = steps
      .slice(1)
      .map((_, i) => window.setTimeout(() => setActive((a) => Math.max(a, i + 1)), stepMs * (i + 1)));
    return () => timers.forEach(clearTimeout);
  }, [open, steps, stepMs]);

  useEffect(() => {
    if (done) setActive(steps.length);
  }, [done, steps.length]);

  if (!open) return null;
  const progress = Math.min(100, Math.round(((done ? steps.length : active + 0.5) / steps.length) * 100));

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/60 backdrop-blur-sm sm:items-center">
      <div
        role="dialog"
        aria-modal="true"
        aria-live="polite"
        aria-label={title}
        className="w-full max-w-md animate-sheet-up rounded-t-3xl bg-white px-6 pt-6 pb-safe shadow-2xl sm:rounded-3xl"
      >
        <h2 className="text-lg font-bold text-slate-900">{title}</h2>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}

        <div className="mt-4 h-2 overflow-hidden rounded-full bg-slate-100" aria-hidden>
          <div
            className="h-full rounded-full bg-gradient-to-r from-brand-500 to-teal-400 transition-[width] duration-700 ease-out"
            style={{ width: `${progress}%` }}
          />
        </div>

        <ol className="mt-5 space-y-3 pb-4">
          {steps.map((step, i) => {
            const state = i < active ? "done" : i === active ? "active" : "todo";
            const Icon = step.icon;
            return (
              <li key={step.label} className="flex items-center gap-3">
                <span
                  className={clsx(
                    "flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition-colors",
                    state === "done" && "bg-brand-600 text-white",
                    state === "active" && "bg-brand-50 text-brand-700 ring-2 ring-brand-500",
                    state === "todo" && "bg-slate-100 text-slate-400",
                  )}
                >
                  {state === "done" ? (
                    <Check className="h-4 w-4" aria-hidden />
                  ) : state === "active" ? (
                    <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden />
                  ) : (
                    <Icon className="h-4 w-4" aria-hidden />
                  )}
                </span>
                <span
                  className={clsx(
                    "text-sm",
                    state === "todo" ? "text-slate-400" : "font-medium text-slate-800",
                  )}
                >
                  {step.label}
                </span>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}
