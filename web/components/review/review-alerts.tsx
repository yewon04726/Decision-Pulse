"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BellRing, Check, Loader2 } from "lucide-react";
import { acknowledgeReviewEvent, getOpenReviewAlerts } from "@/lib/client-api";
import { formatReviewTrigger } from "@/lib/metrics";
import type { ReviewEvent } from "@/lib/types";

const POLL_MS = 10_000;

/**
 * backend review monitor가 감지한 REVIEW_DUE 알림 (새로고침 없이 10초마다 polling).
 * 새 알림이 오면 router.refresh()로 서버 컴포넌트(Dashboard 상태 등)도 다시 그린다.
 */
export function ReviewAlerts({ projectId }: { projectId: number }) {
  const router = useRouter();
  const [events, setEvents] = useState<ReviewEvent[]>([]);
  const [busy, setBusy] = useState<number | null>(null);
  const seen = useRef<Set<number> | null>(null);

  const poll = useCallback(async () => {
    if (document.hidden) return; // 탭이 안 보일 때는 건너뛴다
    try {
      const next = await getOpenReviewAlerts(projectId);
      const ids = new Set(next.map((e) => e.id));
      const fresh = seen.current !== null && next.some((e) => !seen.current!.has(e.id));
      seen.current = ids;
      setEvents(next);
      if (fresh) router.refresh(); // 새 REVIEW_DUE → 화면의 결정 상태도 갱신 (브라우저 새로고침 아님)
    } catch {
      // backend가 잠시 꺼져 있어도 다음 주기에 다시 시도한다 (서버 상태 안내는 각 페이지에서 표시)
    }
  }, [projectId, router]);

  useEffect(() => {
    const first = setTimeout(poll, 0);
    const timer = setInterval(poll, POLL_MS);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [poll]);

  async function acknowledge(id: number) {
    setBusy(id);
    try {
      await acknowledgeReviewEvent(id);
      setEvents((prev) => prev.filter((e) => e.id !== id));
    } finally {
      setBusy(null);
    }
  }

  if (events.length === 0) return null;
  // 가장 최근에 감지된 알림이 왼쪽
  const sorted = [...events].sort((a, b) => b.detected_at.localeCompare(a.detected_at));

  return (
    <section className="animate-rise mb-12 rounded-2xl border border-accent/40 bg-surface px-6 pb-3 pt-5" role="alert" aria-label="재검토가 필요한 결정">
      <div className="flex items-center gap-2.5 text-sm font-semibold text-ink">
        <BellRing className="size-4 text-accent-ink" />
        재검토가 필요한 결정이 있습니다
        <span className="rounded-full bg-accent px-2 py-0.5 text-[14.5px] font-semibold tabular-nums text-white">{events.length}</span>
      </div>
      {/* 제목 너비 정도의 네모를 한 줄로. 네모를 누르면 Review Memo, 오른쪽 아래 체크 = 확인 */}
      <ul className="-mx-1 mt-3 flex gap-4 overflow-x-auto px-1 pb-3 pt-1 [scrollbar-width:thin]">
        {sorted.map((e) => (
          <li key={e.id} className="relative flex w-fit min-w-44 max-w-xs shrink-0 flex-col rounded-xl border border-accent/40 bg-surface transition-colors hover:border-ink">
            <Link href={`/decisions/${e.decision_id}#review-memo`} className="group block px-5 pb-10 pt-4">
              <span className="block text-lg font-semibold leading-snug tracking-[-0.02em] text-ink group-hover:underline group-hover:underline-offset-4">
                {e.decision_title ?? e.decision_id}
              </span>
              {e.trigger && (
                <span className="mt-1.5 block truncate font-mono text-xs text-muted" title={formatReviewTrigger(e.trigger)}>
                  {formatReviewTrigger(e.trigger)}
                </span>
              )}
            </Link>
            <button
              type="button"
              onClick={() => acknowledge(e.id)}
              disabled={busy !== null}
              aria-label={`${e.decision_title ?? e.decision_id} 확인`}
              title="확인"
              className="absolute bottom-2.5 right-3 rounded-full p-1 text-muted transition-colors hover:bg-ok/10 hover:text-ok disabled:opacity-50"
            >
              {busy === e.id ? <Loader2 className="size-4 animate-spin" /> : <Check className="size-4" />}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
