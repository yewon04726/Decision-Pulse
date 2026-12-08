"use client";

import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";
import type { TermMark } from "@/lib/types";

// 후보 문장 속 기술 용어 표시. 프로젝트 사전에 있는 용어가 정식 표기와 다르게 적힌 곳만 빨간 글씨로 보여준다.
// 표시는 제안일 뿐이며 자동으로 바꾸지 않는다. 클릭 → 정식 표기 확인/수정 → "바꾸기"는 사람이 누를 때만 적용된다.
// readOnly(evidence 등 원문 근거)는 표시와 확인만 하고 바꾸지 않는다.

export function TermText({
  text,
  marks,
  readOnly = false,
  onReplace,
}: {
  text: string;
  marks: TermMark[];
  readOnly?: boolean;
  onReplace?: (mark: TermMark, canonical: string) => Promise<void>;
}) {
  if (marks.length === 0) return <>{text}</>;
  const parts: React.ReactNode[] = [];
  let pos = 0;
  for (const m of marks) {
    if (m.start < pos || m.end > text.length) continue; // 겹치거나 범위 밖이면 표시하지 않는다
    if (m.start > pos) parts.push(text.slice(pos, m.start));
    parts.push(<TermChip key={`${m.start}-${m.end}`} mark={m} readOnly={readOnly || !onReplace} onReplace={onReplace} />);
    pos = m.end;
  }
  parts.push(text.slice(pos));
  return <>{parts}</>;
}

function TermChip({
  mark,
  readOnly,
  onReplace,
}: {
  mark: TermMark;
  readOnly: boolean;
  onReplace?: (mark: TermMark, canonical: string) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(mark.canonical);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  async function apply() {
    const canonical = value.trim();
    if (!canonical || !onReplace) return;
    setBusy(true);
    setError(null);
    try {
      await onReplace(mark, canonical);
      setOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span ref={ref} className="relative inline">
      <button
        type="button"
        onClick={() => (setValue(mark.canonical), setError(null), setOpen((o) => !o))}
        className="rounded-sm text-danger underline decoration-danger/40 decoration-dotted underline-offset-4 hover:bg-danger-soft"
        title={`사전: ${mark.canonical}${mark.how === "fuzzy" ? " (비슷한 표기)" : ""}`}
      >
        {mark.surface}
      </button>
      {open && (
        <span
          role="dialog"
          className="absolute left-0 top-full z-20 mt-1 block w-64 rounded-lg border border-line-strong bg-surface p-3 text-left text-xs font-normal text-ink shadow-lg"
        >
          <span className="block text-muted">
            “{mark.surface}” → 사전의 정식 표기{mark.how === "fuzzy" && " (비슷한 표기로 찾음)"}
          </span>
          {readOnly ? (
            <>
              <span className="mt-1 block font-mono text-sm text-ink">{mark.canonical}</span>
              <span className="mt-2 block text-[14.5px] text-faint">원문 근거는 바꾸지 않습니다. 결정·이유에서 바꿀 수 있습니다.</span>
            </>
          ) : (
            <>
              <input
                value={value}
                onChange={(e) => setValue(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && apply()}
                className="mt-1.5 w-full rounded-md border border-line-strong bg-surface px-2 py-1 font-mono text-sm outline-none focus:border-ink"
                autoFocus
              />
              <span className="mt-1 block text-[14.5px] text-faint">
                제목·결정·이유의 같은 표기를 바꿉니다. 정식 표기를 고치면 사전에도 저장됩니다.
              </span>
              {error && <span className="mt-1 block text-[14.5px] text-danger">{error}</span>}
              <span className="mt-2 flex justify-end gap-1.5">
                <button type="button" onClick={() => setOpen(false)} className="rounded-md px-2 py-1 text-muted hover:text-ink">
                  닫기
                </button>
                <button
                  type="button"
                  onClick={apply}
                  disabled={busy || !value.trim()}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-md bg-ink px-2.5 py-1 font-medium text-white hover:bg-ink-2 disabled:opacity-50",
                  )}
                >
                  {busy && <Loader2 className="size-3 animate-spin" />}
                  바꾸기
                </button>
              </span>
            </>
          )}
        </span>
      )}
    </span>
  );
}

/** 같은 표기(surface)·정식 표기로 표시된 곳을 text에서 canonical로 바꾼다. 표시 위치만 바꾸고 나머지는 그대로 둔다. */
export function replaceMarked(text: string, marks: TermMark[], target: TermMark, canonical: string): string {
  const same = marks
    .filter((m) => m.surface === target.surface && m.canonical === target.canonical && text.slice(m.start, m.end) === m.surface)
    .sort((a, b) => b.start - a.start);
  let out = text;
  for (const m of same) out = out.slice(0, m.start) + canonical + out.slice(m.end);
  return out;
}
