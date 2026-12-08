"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useRouter } from "next/navigation";
import { Loader2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { deleteDecision } from "@/lib/client-api";

/** 결정 삭제. 한 번 더 확인한 뒤 지운다 (재검토 알림, Review Memo, Deep Review 기록도 함께 삭제) */
export function DeleteDecisionButton({
  projectId,
  decisionId,
}: {
  projectId: number;
  decisionId: string;
}) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);

  // 포커스를 옮겨도 화면이 스크롤되지 않게 한다 (autoFocus는 요소 위치로 스크롤함)
  useEffect(() => {
    if (confirming) cancelRef.current?.focus({ preventScroll: true });
  }, [confirming]);

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await deleteDecision(projectId, decisionId);
      router.push("/decisions");
      router.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <>
      <Button variant="danger" onClick={() => setConfirming(true)}>
        <Trash2 className="size-4" />
        삭제
      </Button>
      {confirming &&
        createPortal(
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-ink/30 p-4"
            onClick={() => !busy && setConfirming(false)}
            onKeyDown={(e) =>
              e.key === "Escape" && !busy && setConfirming(false)
            }
          >
            <div
              role="alertdialog"
              aria-modal="true"
              aria-label="결정 삭제 확인"
              className="w-full max-w-md rounded-2xl bg-paper p-6 shadow-xl"
              onClick={(e) => e.stopPropagation()}
            >
              <p className="text-lg font-semibold text-ink">
                이 결정을 삭제할까요?
              </p>
              <p className="mt-2 text-sm leading-relaxed text-ink-2">
                재검토 알림, Review Memo, Deep Review 기록도 함께 지워지고
                되돌릴 수 없습니다. 원문은 남아 있어서 다시 추출할 수 있습니다.
              </p>
              {error && <p className="mt-3 text-sm text-danger">{error}</p>}
              <div className="mt-5 flex justify-end gap-2">
                <Button
                  variant="ghost"
                  onClick={() => setConfirming(false)}
                  disabled={busy}
                  ref={cancelRef}
                >
                  취소
                </Button>
                <Button
                  variant="danger"
                  onClick={remove}
                  disabled={busy}
                  className="border-danger"
                >
                  {busy ? (
                    <Loader2 className="size-4 animate-spin" />
                  ) : (
                    <Trash2 className="size-4" />
                  )}
                  삭제
                </Button>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
