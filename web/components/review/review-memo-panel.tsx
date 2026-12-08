"use client";

import { useCallback, useEffect, useState } from "react";
import { Loader2, RefreshCw, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { MemoMarkdown, inline } from "@/components/review/memo-markdown";
import { CheckList, Fold, HistorySelect, PanelShell, PointList, shortDate } from "@/components/review/review-blocks";
import { generateReviewMemo, getReviewMemo, getReviewMemos, ReviewMemoApiError } from "@/lib/client-api";
import type { ReviewMemo } from "@/lib/types";

const POLL_MS = 3000;

/**
 * REVIEW_DUE 결정의 Review Memo (Hermes가 Decision Debt read-only MCP + gbrain read-only MCP로 작성).
 * advisory 산출물 — 이 패널은 Decision / review 상태를 바꾸지 않는다. 최종 판단은 사람이 한다.
 * 결정·근거·조건 같은 기록 사실은 같은 페이지 아래에 이미 있으므로, 여기서는 AI 검토 의견을 앞에 보여준다.
 */
export function ReviewMemoPanel({ decisionId, reviewDue }: { decisionId: string; reviewDue: boolean }) {
  const [memos, setMemos] = useState<ReviewMemo[] | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [requesting, setRequesting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const list = await getReviewMemos(decisionId);
      setMemos(list);
      return list;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return null;
    }
  }, [decisionId]);

  useEffect(() => {
    const first = setTimeout(load, 0);
    return () => clearTimeout(first);
  }, [load]);

  const generating = memos?.find((m) => m.status === "generating") ?? null;
  const generatingId = generating?.id ?? null;

  // 작성 중이면 끝날 때까지 polling → 끝나면 목록을 다시 읽고 새 memo를 연다
  useEffect(() => {
    if (generatingId === null) return;
    const timer = setInterval(async () => {
      try {
        const m = await getReviewMemo(generatingId);
        if (m.status !== "generating") {
          await load();
          setSelectedId(m.id);
        }
      } catch {
        // 다음 주기에 다시 확인
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [generatingId, load]);

  async function request(regenerate: boolean) {
    setRequesting(true);
    setError(null);
    try {
      const memo = await generateReviewMemo(decisionId, regenerate);
      await load();
      setSelectedId(memo.id);
    } catch (e) {
      if (e instanceof ReviewMemoApiError && e.code === "memo_generating") {
        await load(); // 이미 작성 중 → 그 memo를 기다린다 (중복 실행 없음)
      } else {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      setRequesting(false);
    }
  }

  if (memos === null && !error) {
    return <div className="mb-14 h-24 animate-pulse rounded-2xl bg-soft" />;
  }
  if (!reviewDue && (memos?.length ?? 0) === 0) return null;

  const finished = memos?.filter((m) => m.status !== "generating") ?? [];
  const hasCompleted = finished.some((m) => m.status === "completed");
  const selected = finished.find((m) => m.id === selectedId) ?? finished[0] ?? null;
  const busy = requesting || generating !== null;

  return (
    <PanelShell
      id="review-memo"
      title="Review Memo"
      aside={
        <>
          {selected && !generating && <span className="text-sm text-muted">{shortDate(selected.generated_at ?? selected.created_at)}</span>}
          <HistorySelect
            value={selected?.id}
            options={finished.map((m, i) => ({
              id: m.id,
              label: `${i === 0 ? "최신" : shortDate(m.generated_at ?? m.created_at)}${m.status === "failed" ? " (실패)" : ""}`,
            }))}
            onChange={setSelectedId}
          />
          {reviewDue && (
            <Button size="md" variant={hasCompleted ? "secondary" : "primary"} disabled={busy} onClick={() => request(hasCompleted)}>
              {busy ? <Loader2 className="size-4 animate-spin" /> : hasCompleted ? <RefreshCw className="size-4" /> : <Sparkles className="size-4" />}
              {busy ? "작성 중" : hasCompleted ? "다시 작성" : "메모 작성"}
            </Button>
          )}
        </>
      }
    >
      {error && <p className="rounded-lg bg-danger-soft px-4 py-3 text-sm text-danger">{error}</p>}

      {generating && (
        <div className="flex items-center gap-3 rounded-xl bg-soft px-5 py-5 text-[18.5px] text-ink">
          <Loader2 className="size-5 shrink-0 animate-spin" />
          메모를 작성하고 있습니다. 1~2분 정도 걸립니다.
        </div>
      )}

      {!generating && !selected && <p className="text-[18.5px] text-ink-2">아직 작성된 메모가 없습니다.</p>}

      {!generating && selected && <MemoView memo={selected} />}
    </PanelShell>
  );
}

function MemoView({ memo }: { memo: ReviewMemo }) {
  if (memo.status === "failed") {
    return (
      <div className="rounded-xl bg-danger-soft px-5 py-4 text-danger">
        <p className="text-[18.5px] font-medium">메모 작성에 실패했습니다. 다시 작성해 주세요.</p>
        {memo.error && <p className="mt-2 break-words font-mono text-xs">{memo.error}</p>}
      </div>
    );
  }

  const content = memo.content ?? "";
  const parsed = parseMemo(content);
  if (!parsed) {
    // 형식이 예상과 다르면 원문 그대로
    return <MemoMarkdown content={content} />;
  }

  return (
    <>
      <CheckList title="사람이 확인할 것" items={parsed.checks.map((c) => ({ main: inline(c) }))} />
      <div className="grid gap-8 lg:grid-cols-2 lg:gap-10">
        <PointList title="달라진 점" items={parsed.changed.map(inline)} />
        <PointList title="아직 모르는 것" items={parsed.unknown.map(inline)} tone="muted" />
      </div>
      <PointList title="그대로인 것" items={parsed.still.map(inline)} tone="muted" />
      {parsed.related && (
        <Fold label="관련 과거 결정">
          <MemoMarkdown content={parsed.related} />
        </Fold>
      )}
      <Fold label="메모 전문">
        <MemoMarkdown content={content} />
      </Fold>
    </>
  );
}

interface ParsedMemo {
  checks: string[];
  changed: string[];
  unknown: string[];
  still: string[];
  related: string;
}

/** backend memo 형식(## AI 검토 의견 아래 ### 소제목별 목록)을 읽어 화면 블록으로 나눈다. 못 읽으면 null */
function parseMemo(md: string): ParsedMemo | null {
  const out: ParsedMemo = { checks: [], changed: [], unknown: [], still: [], related: "" };
  let h2 = "";
  let h3 = "";
  const related: string[] = [];
  for (const raw of md.split("\n")) {
    const line = raw.trimEnd();
    const m2 = /^##\s+(.*)$/.exec(line);
    const m3 = /^###\s+(.*)$/.exec(line);
    if (m2) {
      h2 = m2[1].trim();
      h3 = "";
      continue;
    }
    if (m3) {
      h3 = m3[1].trim();
      if (h2.startsWith("관련 과거")) related.push(line);
      continue;
    }
    if (h2.startsWith("관련 과거")) {
      related.push(line);
      continue;
    }
    if (!h2.includes("검토 의견")) continue;
    const bullet = /^\s*(?:[-*]|\d+[.)])\s+(.*)$/.exec(line);
    if (!bullet) continue;
    const text = bullet[1].trim();
    if (h3.includes("확인할")) out.checks.push(text);
    else if (h3.includes("달라진")) out.changed.push(text);
    else if (h3.includes("확인되지 않은") || h3.includes("모르는")) out.unknown.push(text);
    else if (h3.includes("현재도") || h3.includes("그대로")) out.still.push(text);
  }
  out.related = related.join("\n").trim();
  const any = out.checks.length + out.changed.length + out.unknown.length + out.still.length;
  return any > 0 ? out : null;
}
