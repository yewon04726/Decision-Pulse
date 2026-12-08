"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, Check, CircleCheck, ExternalLink, Loader2, Play, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { CheckList, Fold, HistorySelect, PanelShell, PointList, shortDate } from "@/components/review/review-blocks";
import { DeepReviewApiError, getDeepReview, getDeepReviews, getDeepReviewStatus, startDeepReview } from "@/lib/client-api";
import type { DeepReviewAnalysis, DeepReviewArtifact, DeepReviewCritique, DeepReviewResearch, DeepReviewRun } from "@/lib/types";
import { cn } from "@/lib/utils";

const POLL_MS = 3000;
const ACTIVE = new Set(["PENDING", "RESEARCHING", "ANALYZING", "CRITIQUING", "REVISING"]);

export type DeepReviewMode = "REVIEW_DUE" | "ACTIVE" | "UNKNOWN" | "NEEDS_MAPPING" | "MANUAL";

/** 실행 전 한 줄 안내. REVIEW_DUE는 안내 없이 버튼만 강조한다 */
const MODE_TEXT: Record<DeepReviewMode, string | null> = {
  REVIEW_DUE: null,
  ACTIVE: "재검토 조건은 아직 충족되지 않았습니다. 필요하면 직접 실행할 수 있습니다.",
  UNKNOWN: "현재값을 읽지 못했습니다. 저장된 근거만으로 검토할 수 있습니다.",
  NEEDS_MAPPING: "관측 데이터가 연결되지 않아 저장된 근거만으로 검토합니다.",
  MANUAL: "재검토 시점을 사람이 판단하는 결정입니다.",
};

const STEP_LABEL: Record<string, string> = { research: "근거 수집", analysis: "분석", critique: "교차 검증" };

const CONFIDENCE: Record<DeepReviewAnalysis["implications"][number]["confidence"], { label: string; cls: string }> = {
  high: { label: "가능성 높음", cls: "bg-ink text-white" },
  medium: { label: "가능성 중간", cls: "bg-soft text-ink" },
  low: { label: "가능성 낮음", cls: "border border-line-strong text-muted" },
};

function latest<T>(run: DeepReviewRun, role: DeepReviewArtifact["role"]): T | null {
  const arts = run.artifacts.filter((a) => a.role === role).sort((a, b) => b.iteration - a.iteration);
  return (arts[0]?.payload as T | undefined) ?? null;
}

/**
 * Deep Review — Paperclip 조직(Evidence Researcher → Decision Analyst → Review Critic)의 교차 검증 검토.
 * Review Memo(single agent)와 별개. advisory 산출물: Decision / review 상태를 바꾸지 않는다. 최종 판단은 사람.
 */
export function DeepReviewPanel({
  decisionId,
  projectId,
  mode,
}: {
  decisionId: string;
  projectId: number;
  /** null = 실행할 수 없는 Decision (대체됨 / 승인 대기). 기존 결과는 계속 보여준다 */
  mode: DeepReviewMode | null;
}) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [runs, setRuns] = useState<DeepReviewRun[] | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [requesting, setRequesting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const list = await getDeepReviews(decisionId);
      setRuns(list);
      return list;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return null;
    }
  }, [decisionId]);

  useEffect(() => {
    const first = setTimeout(() => {
      load();
      getDeepReviewStatus()
        .then((s) => setEnabled(s.enabled))
        .catch(() => setEnabled(false));
    }, 0);
    return () => clearTimeout(first);
  }, [load]);

  const active = runs?.find((r) => ACTIVE.has(r.status)) ?? null;
  const activeId = active?.id ?? null;

  useEffect(() => {
    if (activeId === null) return;
    const timer = setInterval(async () => {
      try {
        const run = await getDeepReview(activeId);
        setRuns((prev) => prev?.map((r) => (r.id === run.id ? run : r)) ?? [run]);
      } catch {
        // 다음 주기에 다시 확인
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [activeId]);

  async function run() {
    setRequesting(true);
    setError(null);
    try {
      const started = await startDeepReview(decisionId, projectId);
      await load();
      setSelectedId(started.id);
    } catch (e) {
      if (e instanceof DeepReviewApiError && e.code === "deep_review_running") {
        await load(); // 이미 진행 중 → 그 run을 보여준다 (중복 실행 없음)
        if (e.runId) setSelectedId(e.runId);
      } else {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      setRequesting(false);
    }
  }

  if (runs === null && !error) return <div className="mb-14 h-24 animate-pulse rounded-2xl bg-soft" />;
  if ((runs?.length ?? 0) === 0 && (mode === null || enabled === false)) return null;

  const selected = runs?.find((r) => r.id === selectedId) ?? runs?.[0] ?? null;
  const busy = requesting || active !== null;
  const canRun = mode !== null && enabled === true;
  const hint = canRun && !active && mode ? MODE_TEXT[mode] : null;

  return (
    <PanelShell
      id="deep-review"
      title="Deep Review"
      aside={
        <>
          {selected && !ACTIVE.has(selected.status) && (
            <span className="text-sm text-muted">{shortDate(selected.completed_at ?? selected.created_at)}</span>
          )}
          <HistorySelect
            value={selected?.id}
            options={(runs ?? []).map((r, i) => ({
              id: r.id,
              label: `${i === 0 ? "최신" : shortDate(r.completed_at ?? r.created_at)}${r.status === "FAILED" ? " (실패)" : ""}`,
            }))}
            onChange={setSelectedId}
          />
          {canRun && (
            <Button size="md" variant={mode === "REVIEW_DUE" && !selected ? "primary" : "secondary"} disabled={busy} onClick={run}>
              {busy ? <Loader2 className="size-4 animate-spin" /> : selected ? <RefreshCw className="size-4" /> : <Play className="size-4" />}
              {busy ? "검토 중" : selected ? "다시 검토" : "검토 시작"}
            </Button>
          )}
        </>
      }
    >
      {error && <p className="rounded-lg bg-danger-soft px-4 py-3 text-sm text-danger">{error}</p>}
      {hint && <p className="text-[18.5px] text-ink-2">{hint}</p>}
      {!selected && !hint && <p className="text-[18.5px] text-ink-2">아직 실행한 검토가 없습니다.</p>}
      {selected && <RunView key={selected.id} run={selected} />}
    </PanelShell>
  );
}

function Steps({ run }: { run: DeepReviewRun }) {
  return (
    <ol className="grid gap-3 sm:grid-cols-3">
      {run.stages.map((s, i) => (
        <li
          key={s.key}
          className={cn(
            "flex items-center gap-3 rounded-xl border px-4 py-4",
            s.state === "running" && "border-ink bg-soft",
            s.state === "complete" && "border-line",
            s.state === "waiting" && "border-line text-faint",
            s.state === "failed" && "border-danger/40 bg-danger-soft text-danger",
          )}
        >
          <span
            className={cn(
              "flex size-8 shrink-0 items-center justify-center rounded-full text-[15px] font-semibold",
              s.state === "complete" ? "bg-ink text-white" : s.state === "running" ? "bg-surface text-ink" : "bg-soft",
            )}
          >
            {s.state === "complete" ? (
              <Check className="size-4" />
            ) : s.state === "running" ? (
              <Loader2 className="size-4 animate-spin" />
            ) : s.state === "failed" ? (
              <AlertTriangle className="size-4" />
            ) : (
              i + 1
            )}
          </span>
          <span className={cn("text-[18.5px] font-medium", s.state === "running" || s.state === "complete" ? "text-ink" : "")}>
            {STEP_LABEL[s.key] ?? s.label}
            {s.iteration > 0 && <span className="ml-1.5 text-sm font-normal text-muted">(수정 {s.iteration})</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

function RunView({ run }: { run: DeepReviewRun }) {
  const research = latest<DeepReviewResearch>(run, "researcher");
  const analysis = latest<DeepReviewAnalysis>(run, "analyst");
  const critique = latest<DeepReviewCritique>(run, "critic");
  const done = run.status === "COMPLETED" || run.status === "HUMAN_REVIEW_REQUIRED";

  if (ACTIVE.has(run.status)) return <Steps run={run} />;

  if (run.status === "FAILED") {
    return (
      <>
        <Steps run={run} />
        <div className="rounded-xl bg-danger-soft px-5 py-4 text-danger">
          <p className="text-[18.5px] font-medium">검토가 중간에 멈췄습니다. 다시 검토해 주세요.</p>
          {run.error && <p className="mt-2 break-words font-mono text-xs">{run.error}</p>}
        </div>
      </>
    );
  }

  if (!done || !analysis) return null;

  const issues = critique ? [...critique.unsupported_claims, ...critique.contradictions] : [];
  const passed = run.final_verdict === "PASS";
  const unknowns = [...new Set([...(research?.unknowns ?? []), ...analysis.unknowns])];
  const checks = [
    ...analysis.recommended_checks.map((c) => ({ main: c.check, sub: c.reason })),
    ...(critique?.missing_checks ?? []).map((c) => ({ main: c })),
  ];

  return (
    <>
      <Verdict passed={passed} issues={issues.length} revisions={run.revision_count} />

      {issues.length > 0 && (
        <PointList
          title="근거가 부족하거나 어긋난 내용"
          items={issues.map((c) => (
            <>
              {c.claim} <span className="text-muted">— {c.reason}</span>
            </>
          ))}
        />
      )}

      <CheckList title="사람이 확인할 것" items={checks} />

      <div className="grid gap-8 lg:grid-cols-2 lg:gap-10">
        <PointList title="달라진 점" items={analysis.known_changes.map((c) => c.statement)} />
        <Implications items={analysis.implications} />
      </div>

      <PointList title="아직 모르는 것" items={unknowns} tone="muted" />

      {research && (research.evidence.length > 0 || research.related_decisions.length > 0) && (
        <Fold label="근거 원문과 관련 결정">
          <div className="space-y-8">
            <PointList
              title="근거 원문"
              items={research.evidence.map((e) => (
                <>
                  “{e.text}”{e.source_title && <span className="ml-1.5 text-sm text-muted">{e.source_title}</span>}
                </>
              ))}
            />
            <PointList
              title="관련 결정"
              tone="muted"
              items={research.related_decisions.map((d) => (
                <>
                  <Link href={`/decisions/${d.decision_id}`} className="font-medium text-ink underline underline-offset-4">
                    {d.decision_id}
                  </Link>{" "}
                  {d.summary}
                </>
              ))}
            />
          </div>
        </Fold>
      )}

      {run.paperclip_url && (
        <a
          href={run.paperclip_url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 text-sm text-muted underline-offset-4 hover:text-ink hover:underline"
        >
          Paperclip에서 진행 기록 보기
          <ExternalLink className="size-3.5" />
        </a>
      )}
    </>
  );
}

function Verdict({ passed, issues, revisions }: { passed: boolean; issues: number; revisions: number }) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl px-5 py-4",
        passed ? "bg-ok/10 text-ink" : "bg-accent-soft text-accent-ink",
      )}
    >
      {passed ? <CircleCheck className="size-7 shrink-0 text-ok" /> : <AlertTriangle className="size-7 shrink-0 text-accent" />}
      <span className="text-[21px] font-semibold">{passed ? "교차 검증 통과" : "검증에서 문제가 남았습니다"}</span>
      <span className="text-[18.5px] text-ink-2">
        {issues === 0 ? "근거 없는 주장 없음" : `근거 부족 ${issues}건`}
        {revisions > 0 && ` · ${revisions}회 수정`}
      </span>
    </div>
  );
}

function Implications({ items }: { items: DeepReviewAnalysis["implications"] }) {
  if (items.length === 0) return null;
  const order = { high: 0, medium: 1, low: 2 } as const;
  const sorted = [...items].sort((a, b) => order[a.confidence] - order[b.confidence]);
  return (
    <div>
      <h3 className="text-[19px] font-semibold text-ink">예상되는 영향</h3>
      <ul className="mt-3 space-y-3.5">
        {sorted.map((c, i) => (
          <li key={i} className="text-[18.5px] leading-relaxed text-ink">
            <span className={cn("mr-2 inline-block rounded-md px-2 py-0.5 align-[2px] text-[15px] font-medium", CONFIDENCE[c.confidence].cls)}>
              {CONFIDENCE[c.confidence].label}
            </span>
            {c.statement}
          </li>
        ))}
      </ul>
    </div>
  );
}
