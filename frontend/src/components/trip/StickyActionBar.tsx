import { RefreshCw, Share2 } from "lucide-react";

import { Button } from "@/components/ui/Button";

interface StickyActionBarProps {
  lockedCount: number;
  busy: boolean;
  onRegenerate: () => void;
  onShare: () => void;
}

/** Thanh công cụ cố định đáy màn hình — 2 hành động chính trong tầm ngón cái. */
export function StickyActionBar({ lockedCount, busy, onRegenerate, onShare }: StickyActionBarProps) {
  return (
    <div className="fixed inset-x-0 bottom-0 z-30 border-t border-slate-200/80 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-md gap-2 px-4 pt-3 pb-safe">
        <Button
          size="lg"
          className="flex-[1.4] flex-col !gap-0 leading-tight"
          onClick={onRegenerate}
          loading={busy}
          icon={busy ? undefined : <RefreshCw className="h-4 w-4" aria-hidden />}
        >
          <span className="text-[14px]">Tạo lại các ô chưa khóa</span>
          <span className="text-[11px] font-medium text-brand-100">
            {lockedCount > 0 ? `Giữ ${lockedCount} ô đã khóa` : "Chưa khóa ô nào"}
          </span>
        </Button>
        <Button
          size="lg"
          variant="secondary"
          className="flex-1 text-[14px]"
          onClick={onShare}
          icon={<Share2 className="h-4 w-4" aria-hidden />}
        >
          Chia sẻ link nhóm
        </Button>
      </div>
    </div>
  );
}
