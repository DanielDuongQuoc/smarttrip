import type { ReactNode } from "react";

interface FormSectionProps {
  step: number;
  title: string;
  hint?: ReactNode;
  children: ReactNode;
}

export function FormSection({ step, title, hint, children }: FormSectionProps) {
  return (
    <section className="rounded-3xl bg-white p-4 shadow-sm ring-1 ring-slate-200/70">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[15px] font-bold text-slate-900">
          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-brand-50 text-xs font-bold text-brand-700">
            {step}
          </span>
          {title}
        </h2>
        {hint && <span className="text-xs text-slate-500">{hint}</span>}
      </div>
      {children}
    </section>
  );
}
