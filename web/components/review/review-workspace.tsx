"use client";

import { useState, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, Check, Loader2, Pencil, Sparkles, Trash2, X } from "lucide-react";
import { Card, CardHeader, Field } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { TopicTag } from "@/components/decision/status-badge";
import { ManualTriggerView, V2TriggerView } from "@/components/decision/trigger-gauge";
import {
  addProjectTerm,
  approveCandidate,
  approveSelectedCandidates,
  deleteIgnoredCandidates,
  ignoreCandidate,
  updateCandidate,
} from "@/lib/client-api";
import { buildCandidatePatch, toDraft, type TriggerKind } from "@/lib/candidate-edit";
import { formatTriggerRaw, METRIC_LABELS, metricKey } from "@/lib/metrics";
import { cn } from "@/lib/utils";
import type {
  Candidate,
  DecisionView, DecisionFolder,
  CandidateTermMarks,
  KnowledgeSyncStatus,
  MetricName,
  Operator,
  Project,
  ProjectTerm,
  TermMark,
} from "@/lib/types";
import { FolderSelect } from "@/components/decision/folder-select";
import { formatReviewTrigger } from "@/lib/metrics";
import { TermDictionary } from "./term-dictionary";
import { replaceMarked, TermText } from "./term-text";

// Review Queue 전용: 후보 검토(Edit / Ignore / Approve) + 처리 기록. 원문 입력은 Sources의 Add source에서 한다.
// 후보/처리 목록은 서버(backend) 데이터만 표시한다. 이 컴포넌트의 상태는 편집 폼과 진행 중 표시뿐이다.
// 모든 변경은 API 성공 후 router.refresh()로 서버에서 다시 읽어 반영한다.

const inputCls =
  "w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink outline-none transition-colors placeholder:text-faint focus:border-ink";

export function ReviewWorkspace({
  project,
  pending,
  processed,
  terms = [],
  termMarks = {},
  defaultTerms = {},
  folders = [],
  decisions = [],
}: {
  project: Project;
  pending: Candidate[];
  processed: Candidate[];
  terms?: ProjectTerm[];
  termMarks?: Record<string, CandidateTermMarks>;
  defaultTerms?: Record<string, string[]>;
  folders?: DecisionFolder[];
  decisions?: DecisionView[];
}) {
  const router = useRouter();
  const [refreshing, startRefresh] = useTransition();
  // 마지막 승인 결과 (Decision 저장 + Knowledge 동기화). 동기화 결과는 DB에 저장하지 않으므로 승인 직후에만 표시된다.
  const [approval, setApproval] = useState<{ decisionId: string; title: string; sync: KnowledgeSyncStatus } | null>(null);

  const refresh = () => startRefresh(() => router.refresh());

  return (
    <div className="space-y-16">
      {/* 1차: 검토 대기 후보 (Review Queue의 핵심) */}
      <section className="space-y-4" aria-labelledby="pending-heading">
        <h2 id="pending-heading" className="flex items-baseline gap-2.5 border-t border-ink pt-5 text-xl font-semibold tracking-tight text-ink">
          Pending review <span className="text-base font-medium tabular-nums text-faint">{pending.length}</span>
          {refreshing && <Loader2 className="size-3.5 animate-spin self-center text-faint" />}
        </h2>
        {approval && <ApprovalResult {...approval} onClose={() => setApproval(null)} />}
        {[...new Set(pending.map((c) => c.source_id))].map((sourceId) => (
          <MeetingReviewGroup key={sourceId} project={project}
            candidates={pending.filter((c) => c.source_id === sourceId)}
            folders={folders} decisions={decisions} termMarks={termMarks}
            onChanged={refresh}
            onApproved={(r) => setApproval({ decisionId: r.decision.id, title: r.decision.title, sync: r.knowledge_sync })}
          />
        ))}
        {pending.length === 0 && (
          <div className="rounded-xl border border-dashed border-line-strong p-8 text-center text-sm text-muted">
            대기 중인 후보가 없습니다. 원문을 추가하면 AI가 결정 후보를 추출합니다 —{" "}
            <Link href="/sources?add=1" className="font-medium text-ink underline underline-offset-4">
              Add source
            </Link>
          </div>
        )}
      </section>

      {/* 기술 용어 사전: 후보의 빨간 표시 기준 */}
      <TermDictionary projectId={project.id} terms={terms} defaults={defaultTerms} onChanged={refresh} />

      {/* 2차: 처리 기록 */}
      {processed.length > 0 && <details className="border-t border-line pt-4"><summary className="cursor-pointer text-sm font-medium">처리 기록 ({processed.length})</summary><div className="mt-4"><ProcessedList projectId={project.id} processed={processed} onChanged={refresh} /></div></details>}
    </div>
  );
}

function MeetingReviewGroup({ project, candidates, folders, decisions, termMarks, onChanged, onApproved }: {
  project: Project; candidates: Candidate[]; folders: DecisionFolder[]; decisions: DecisionView[];
  termMarks: Record<string, CandidateTermMarks>; onChanged: () => void;
  onApproved: (r: Awaited<ReturnType<typeof approveCandidate>>) => void;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [replacements, setReplacements] = useState<Record<string, string>>({});
  const [folderId, setFolderId] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const eligible = candidates.filter((c) => !replacements[c.id]);
  const chosen = selected.filter((id) => eligible.some((c) => c.id === id));
  async function approveSelected() {
    if (!chosen.length || busy) return;
    setBusy(true); setMessage("");
    try {
      const results = await approveSelectedCandidates(project.id, chosen, folderId || null);
      const failed = results.filter((r) => r.knowledge_sync.status === "failed").length;
      setMessage(`${results.length}개를 승인했습니다.${failed ? ` Knowledge 동기화 ${failed}건 실패. 결정은 저장되었습니다.` : ""}`);
      setSelected([]); onChanged();
    } catch (e) { setMessage(e instanceof Error ? e.message : String(e)); onChanged(); }
    finally { setBusy(false); }
  }
  return <section className="overflow-hidden rounded-xl border border-line bg-surface" aria-label={candidates[0].source_title}>
    <div className="flex flex-wrap items-center gap-2 border-b border-line p-4">
      <h3 className="min-w-0 flex-1 font-semibold">{candidates[0].source_title}</h3>
      <span className="text-xs text-muted">후보 {candidates.length}개 · 변경 선택 {candidates.filter((c) => replacements[c.id]).length}개</span>
    </div>
    <div className="flex flex-wrap items-center gap-3 border-b border-line bg-soft p-3">
      <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={eligible.length > 0 && chosen.length === eligible.length} disabled={busy || !eligible.length} onChange={(e) => setSelected(e.target.checked ? eligible.map((c) => c.id) : [])} />신규 후보 전체 선택</label>
      <FolderSelect projectId={project.id} folders={folders} value={folderId} onChange={setFolderId} disabled={busy} />
      <Button size="sm" disabled={busy || !chosen.length} onClick={approveSelected}>선택한 {chosen.length}개 신규 승인</Button>
    </div>
    {message && <p role="status" className="border-b border-line p-3 text-sm">{message}</p>}
    <ul className="divide-y divide-line">
      {candidates.map((c) => <li key={c.id}>
        <div className="flex items-start gap-3 px-4 py-3">
          <input className="mt-1" type="checkbox" aria-label={`${c.title} 승인 선택`} disabled={busy || !!replacements[c.id]} checked={chosen.includes(c.id)} onChange={(e) => setSelected(e.target.checked ? [...chosen, c.id] : chosen.filter((id) => id !== c.id))} />
          <button className="min-w-0 flex-1 text-left" aria-expanded={expanded === c.id} aria-controls={`candidate-${c.id}`} disabled={busy} onClick={() => setExpanded(expanded === c.id ? null : c.id)}>
            <span className="flex items-center gap-2 font-medium"><span className="text-xs text-muted">{expanded === c.id ? "▾" : "▸"}</span>{c.title}<span className="text-xs font-normal text-muted">{replacements[c.id] ? "변경 승인 대기" : "신규 후보"}</span></span>
            <span className="mt-1 block text-xs text-muted">{formatReviewTrigger(c.review_trigger)}</span>
            {(termMarks[c.id]?.decision.length ?? 0) > 0 && <span className="mt-1 block text-xs text-danger">확인할 기술용어 있음</span>}
          </button>
          <span className="text-xs text-muted">{c.evidence_in_source ? "원문 근거 있음" : "근거 확인 필요"}</span>
        </div>
        {expanded === c.id && <div id={`candidate-${c.id}`} className="border-t border-line p-3"><CandidateCard candidate={c} project={project} marks={termMarks[c.id]} folders={folders} decisions={decisions} defaultFolder={folderId}
          supersedes={replacements[c.id] ?? ""} onSupersedes={(id) => { setReplacements({ ...replacements, [c.id]: id }); setSelected((prev) => prev.filter((v) => v !== c.id)); }}
          blocked={busy} onBusy={setBusy} onChanged={onChanged} onApproved={onApproved} /></div>}
      </li>)}
    </ul>
  </section>;
}

const SYNC_LABEL: Record<KnowledgeSyncStatus["status"], string> = {
  synced: "Knowledge 동기화 완료",
  already_exists: "Knowledge 동기화 완료 (기존 문서)",
  failed: "Knowledge 동기화 실패",
  not_connected: "Knowledge 미연결 프로젝트",
};

/** 승인 직후 결과: Decision 저장은 항상 성공한 상태, Knowledge 동기화는 성공/실패/미연결 */
function ApprovalResult({
  decisionId,
  title,
  sync,
  onClose,
}: {
  decisionId: string;
  title: string;
  sync: KnowledgeSyncStatus;
  onClose: () => void;
}) {
  const tone =
    sync.status === "failed"
      ? "border-accent bg-accent-soft text-ink"
      : sync.status === "not_connected"
        ? "border-line-strong bg-surface text-ink-2"
        : "border-ok bg-surface text-ink";
  return (
    <div className={cn("animate-rise border-l-2 px-4 py-3 text-sm", tone)} role="status">
      <div className="flex items-start gap-2">
        {sync.status === "failed" ? <AlertTriangle className="mt-0.5 size-4 shrink-0" /> : <Check className="mt-0.5 size-4 shrink-0" />}
        <div className="min-w-0 flex-1">
          <p className="font-semibold">
            Decision Memory 저장됨 · {SYNC_LABEL[sync.status]}
          </p>
          <p className="mt-0.5 text-xs">
            <Link href={`/decisions/${decisionId}`} className="font-medium underline">
              {title}
            </Link>{" "}
            <span className="font-mono opacity-70">({decisionId})</span>
          </p>
          {sync.status !== "synced" && sync.status !== "already_exists" && <p className="mt-1 text-xs">{sync.message}</p>}
          {sync.document_name && sync.status !== "failed" && (
            <p className="mt-1 font-mono text-[14.5px] opacity-70">Dify 문서: {sync.document_name}</p>
          )}
        </div>
        <button onClick={onClose} className="shrink-0 opacity-60 hover:opacity-100" aria-label="닫기">
          <X className="size-4" />
        </button>
      </div>
    </div>
  );
}

/** 처리된 후보 목록. 편집 모드에서 Ignored 기록을 여러 개 골라 한 번에 삭제한다. */
function ProcessedList({
  projectId,
  processed,
  onChanged,
}: {
  projectId: number;
  processed: Candidate[];
  onChanged: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const deletable = processed.filter((c) => c.status === "ignored").map((c) => c.id);
  // 서버에서 목록이 갱신돼 사라진 항목은 선택에서 제외
  const chosen = [...selected].filter((id) => deletable.includes(id));
  const allChosen = deletable.length > 0 && chosen.length === deletable.length;

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function exitEdit() {
    setEditing(false);
    setSelected(new Set());
    setError(null);
  }

  async function onDelete() {
    if (chosen.length === 0) return;
    if (!window.confirm(`Ignored 기록 ${chosen.length}개를 삭제할까요? 되돌릴 수 없습니다.`)) return;
    setDeleting(true);
    setError(null);
    try {
      const { skipped } = await deleteIgnoredCandidates(projectId, chosen);
      if (skipped.length > 0) setError(`${skipped.length}개는 삭제하지 못했습니다 (이미 처리 상태가 바뀌었거나 없음).`);
      setSelected(new Set());
      if (skipped.length === 0) setEditing(false);
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setDeleting(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Processed"
        description={editing ? "삭제할 Ignored 기록을 선택하세요 (승인 기록은 삭제 불가)" : "처리된 후보 (backend 저장 기준)"}
        action={
          editing ? (
            <div className="flex items-center gap-1.5">
              <Button variant="ghost" size="sm" onClick={exitEdit} disabled={deleting}>
                취소
              </Button>
              <Button variant="danger" size="sm" onClick={onDelete} disabled={deleting || chosen.length === 0}>
                {deleting ? <Loader2 className="size-3.5 animate-spin" /> : <Trash2 className="size-3.5" />}
                삭제 ({chosen.length})
              </Button>
            </div>
          ) : (
            <Button variant="secondary" size="sm" onClick={() => setEditing(true)} disabled={deletable.length === 0}>
              <Pencil className="size-3.5" />
              편집
            </Button>
          )
        }
      />
      {editing && (
        <label className="flex cursor-pointer items-center gap-3 border-b border-line bg-soft px-5 py-2 text-xs text-ink-2">
          <input
            type="checkbox"
            className="size-4 accent-ink"
            checked={allChosen}
            onChange={() => setSelected(allChosen ? new Set() : new Set(deletable))}
          />
          Ignored 전체 선택 ({deletable.length})
        </label>
      )}
      {error && <p className="border-b border-danger/25 bg-danger-soft px-5 py-2 text-xs text-danger">{error}</p>}
      <ul className="divide-y divide-line">
        {processed.map((c) => {
          const canDelete = c.status === "ignored";
          const isChosen = selected.has(c.id);
          const row = (
            <>
              {editing && (
                <input
                  type="checkbox"
                  className="size-4 shrink-0 accent-ink disabled:opacity-30"
                  checked={isChosen}
                  disabled={!canDelete}
                  onChange={() => toggle(c.id)}
                  aria-label={canDelete ? "삭제 선택" : "승인 기록은 삭제할 수 없음"}
                />
              )}
              {c.status === "approved" ? (
                <Check className="size-4 shrink-0 text-ok" />
              ) : (
                <X className="size-4 shrink-0 text-faint" />
              )}
              <span className="min-w-0 flex-1">
                <span className={cn("block truncate", c.status === "ignored" && "text-faint line-through")}>
                  {c.decision}
                </span>
                <span className="block font-mono text-[14.5px] text-faint">
                  {c.source_title} · {c.resolved_at?.replace("T", " ")}
                </span>
              </span>
              {c.status === "approved" && c.decision_id ? (
                editing ? (
                  <span className="shrink-0 text-xs text-faint">승인 기록</span>
                ) : (
                  <Link href={`/decisions/${c.decision_id}`} className="shrink-0 text-xs font-medium text-ink hover:underline">
                    Decision Memory 저장됨
                  </Link>
                )
              ) : (
                <span className="shrink-0 text-xs text-faint">Ignored</span>
              )}
            </>
          );
          return (
            <li key={c.id}>
              {editing && canDelete ? (
                <label className={cn("flex cursor-pointer items-center gap-3 px-5 py-3 text-sm", isChosen && "bg-danger-soft")}>
                  {row}
                </label>
              ) : (
                <div className={cn("flex items-center gap-3 px-5 py-3 text-sm", editing && "opacity-60")}>{row}</div>
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}


function CandidateCard({
  candidate: c,
  project,
  marks,
  folders,
  decisions,
  defaultFolder,
  supersedes,
  onSupersedes,
  blocked,
  onBusy,
  onChanged,
  onApproved,
}: {
  candidate: Candidate;
  project: Project;
  marks?: CandidateTermMarks;
  folders: DecisionFolder[];
  decisions: DecisionView[];
  defaultFolder: string;
  supersedes: string;
  onSupersedes: (id: string) => void;
  blocked: boolean;
  onBusy: (busy: boolean) => void;
  onChanged: () => void;
  onApproved: (result: Awaited<ReturnType<typeof approveCandidate>>) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState<null | "approve" | "ignore" | "save">(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState(() => toDraft(c));
  const [folderOverride, setFolderOverride] = useState<string | undefined>();
  const [replacementConfirmed, setReplacementConfirmed] = useState(false);
  const old = decisions.find((d) => d.id === supersedes);
  const folderId = folderOverride ?? (supersedes ? "inherit" : defaultFolder);

  async function run(kind: "approve" | "ignore" | "save", fn: () => Promise<unknown>) {
    if (blocked || busy) return;
    onBusy(true);
    setBusy(kind);
    setError(null);
    try {
      await fn();
      if (kind === "save") setEditing(false);
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
      onBusy(false);
    }
  }

  function save() {
    const result = buildCandidatePatch(c, draft);
    if ("error" in result) return setError(result.error);
    run("save", () => updateCandidate(c.id, result.patch));
  }

  // 빨간 표시 클릭 → 제목·결정·이유에서 같은 표기를 정식 표기로 바꾼다 (evidence 원문은 바꾸지 않음).
  // 사전 제안과 다른 정식 표기를 입력하면 그 쌍을 사전에 저장해 다음 후보부터 반영한다.
  async function replaceTerm(mark: TermMark, canonical: string) {
    if (!marks) return;
    if (blocked || busy) throw new Error("처리가 끝난 뒤 수정하세요");
    if (canonical !== mark.canonical) await addProjectTerm(project.id, { canonical, surface: mark.surface });
    const patch: { title?: string; decision?: string; rationale?: string } = {};
    for (const f of ["title", "decision", "rationale"] as const) {
      const next = replaceMarked(c[f], marks[f], mark, canonical);
      if (next !== c[f]) patch[f] = next;
    }
    if (Object.keys(patch).length > 0) await updateCandidate(c.id, patch);
    onChanged();
  }

  const t = c.review_trigger;
  const markCount = marks ? marks.decision.length + marks.rationale.length + marks.title.length : 0;

  return (
    <Card className="overflow-hidden">
      <div className="flex items-center gap-2 border-b border-line bg-soft px-5 py-2.5 text-xs text-muted">
        <Sparkles className="size-3.5 text-ink" />
        Decision Candidate
        <span className="font-mono">{c.id}</span>
        {c.edited && <span className="rounded bg-surface px-1.5 py-0.5 text-[14px] font-medium text-ink-2">edited</span>}
        {markCount > 0 && (
          <span className="rounded bg-danger-soft px-1.5 py-0.5 text-[14px] font-medium text-danger" title="빨간 글씨를 클릭해 정식 표기로 바꿀 수 있습니다">
            기술 용어 {markCount}
          </span>
        )}
        <span className="ml-auto font-mono">{c.extractor}</span>
      </div>

      {editing ? (
        <div className="grid gap-3 p-5 sm:grid-cols-2">
          <label className="text-xs text-muted">
            Topic
            <input value={draft.topic} onChange={(e) => setDraft({ ...draft, topic: e.target.value })} className={cn(inputCls, "mt-1")} />
          </label>
          <label className="text-xs text-muted">
            Title
            <input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} className={cn(inputCls, "mt-1")} />
          </label>
          <label className="text-xs text-muted sm:col-span-2">
            Decision
            <input value={draft.decision} onChange={(e) => setDraft({ ...draft, decision: e.target.value })} className={cn(inputCls, "mt-1")} />
          </label>
          <label className="text-xs text-muted sm:col-span-2">
            Reason
            <input value={draft.rationale} onChange={(e) => setDraft({ ...draft, rationale: e.target.value })} className={cn(inputCls, "mt-1")} />
          </label>
          {draft.kind === "readonly" && c.review_trigger ? (
            <div className="space-y-2 text-xs text-muted sm:col-span-2">
              Review Trigger
              <div className="rounded-md border border-line bg-soft p-3">
                <V2TriggerView trigger={c.review_trigger} size="sm" />
              </div>
              <p className="text-[14.5px] text-faint">
                이 조건 형식(event, duration, date, compound, 매핑 안 된 지표)은 아직 화면에서 수정할 수 없습니다. 저장해도 그대로 유지됩니다.
              </p>
            </div>
          ) : (
            <div className="space-y-2 text-xs text-muted sm:col-span-2">
              Review Trigger
              <select
                value={draft.kind}
                onChange={(e) => setDraft({ ...draft, kind: e.target.value as TriggerKind })}
                className={cn(inputCls, "mt-1")}
              >
                <option value="none">없음</option>
                <option value="manual">사람이 확인 (manual)</option>
                {project.metrics_connected && <option value="metric">metric 자동 판정</option>}
              </select>
              {draft.kind === "metric" && (
                <div className="grid grid-cols-[1fr_auto_1fr] gap-2">
                  <select value={draft.metric} onChange={(e) => setDraft({ ...draft, metric: e.target.value as MetricName })} className={inputCls}>
                    {(Object.keys(METRIC_LABELS) as MetricName[]).map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                  <select value={draft.operator} onChange={(e) => setDraft({ ...draft, operator: e.target.value as Operator })} className={inputCls}>
                    {[">", ">=", "<", "<=", "==", "!="].map((op) => (
                      <option key={op}>{op}</option>
                    ))}
                  </select>
                  <input
                    type="number"
                    value={draft.threshold}
                    onChange={(e) => setDraft({ ...draft, threshold: e.target.value })}
                    className={inputCls}
                  />
                </div>
              )}
              {draft.kind !== "none" && (
                <input
                  value={draft.description}
                  onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                  placeholder="원문 조건 문장"
                  className={inputCls}
                />
              )}
            </div>
          )}
        </div>
      ) : (
        <dl className="grid gap-4 p-5 sm:grid-cols-2">
          <Field label="Topic">
            <TopicTag topic={c.topic} />
          </Field>
          <Field label="Source">
            <span className="font-mono text-xs">{c.source_title}</span>
          </Field>
          <Field label="Decision" className="sm:col-span-2">
            <span className="font-medium text-ink">
              <TermText text={c.decision} marks={marks?.decision ?? []} onReplace={replaceTerm} />
            </span>
          </Field>
          <Field label="Reason">
            {c.rationale ? (
              <TermText text={c.rationale} marks={marks?.rationale ?? []} onReplace={replaceTerm} />
            ) : (
              <span className="text-faint">문서에 이유 없음</span>
            )}
          </Field>
          <Field label="Review Trigger">
            {t === null ? (
              <span className="text-faint">없음</span>
            ) : t.type === "metric" && metricKey(t) ? (
              <span className="font-mono text-xs">{formatTriggerRaw(t)}</span>
            ) : t.type === "manual" ? (
              <ManualTriggerView trigger={t} size="sm" />
            ) : (
              <V2TriggerView trigger={t} size="sm" />
            )}
          </Field>
          <Field label="Evidence" className="sm:col-span-2">
            {/* 원문 문장들이 줄바꿈으로 구분되어 저장된다 (서로 떨어진 문장을 이어 붙이지 않음) */}
            <span className="block space-y-1 border-l-2 border-ink py-1 pl-4 text-ink">
              {evidenceLines(c.evidence, marks?.evidence ?? []).map(({ line, lineMarks }, i) => (
                <span key={i} className="block">
                  “<TermText text={line} marks={lineMarks} readOnly />”
                </span>
              ))}
            </span>
            {!c.evidence_in_source && (
              <span className="mt-1.5 flex items-center gap-1 text-xs text-accent-ink">
                <AlertTriangle className="size-3.5" />
                이 문장이 원문에 그대로 있지 않습니다. 원문과 비교해 확인하세요.
              </span>
            )}
          </Field>
        </dl>
      )}

      {!editing && <div className="space-y-4 border-t border-line bg-soft p-5">
        <label className="block text-xs text-muted">승인 방식
          <select aria-label="대체할 기존 결정" className={cn(inputCls, "mt-1")} value={supersedes} disabled={blocked || busy !== null}
            onChange={(e) => { onSupersedes(e.target.value); setReplacementConfirmed(false); setFolderOverride(undefined); }}>
            <option value="">새 결정으로 승인</option>
            {decisions.filter((d) => d.status === "active").map((d) => <option key={d.id} value={d.id}>기존 결정 변경: {d.title} ({d.id})</option>)}
          </select>
        </label>
        {old && <div className="space-y-3 rounded-lg border border-line-strong bg-surface p-4 text-sm">
          <p className="font-medium">변경 전후 확인</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <div><p className="text-xs text-muted">기존 결정 · {old.human_verified ? "사람 승인됨" : "문서에서 가져온 결정"}</p><Link href={`/decisions/${old.id}`} className="underline">{old.title}</Link><p className="mt-1">{old.decision}</p><p className="mt-2 text-xs">{formatReviewTrigger(old.review_trigger)}</p></div>
            <div><p className="text-xs text-muted">이번 회의의 후보</p><p>{c.decision}</p><p className="mt-2 text-xs">{formatReviewTrigger(c.review_trigger)}</p></div>
          </div>
          <p className="text-xs text-muted">이전 결정과 근거는 이력에 남고 새 버전만 모니터링합니다. 단순 제안이나 과거 회고가 아닌, 변경에 합의한 회의인지 확인하세요.</p>
          <label className="flex items-start gap-2"><input type="checkbox" checked={replacementConfirmed} disabled={blocked || busy !== null} onChange={(e) => setReplacementConfirmed(e.target.checked)} />이 후보가 선택한 기존 결정을 대체하는 변경임을 확인했습니다.</label>
        </div>}
        <FolderSelect projectId={project.id} folders={folders} value={folderId} inherit={!!supersedes} onChange={setFolderOverride} disabled={blocked || busy !== null} />
      </div>}
      {error && <p className="border-t border-danger/25 bg-danger-soft px-5 py-2 text-xs text-danger">{error}</p>}

      <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
        {editing ? (
          <>
            <Button variant="ghost" size="sm" disabled={busy !== null || blocked} onClick={() => (setDraft(toDraft(c)), setEditing(false))}>
              Cancel
            </Button>
            <Button size="sm" disabled={busy !== null || blocked} onClick={save}>
              {busy === "save" && <Loader2 className="size-3.5 animate-spin" />}
              Save
            </Button>
          </>
        ) : (
          <>
            <Button variant="danger" size="sm" disabled={busy !== null || blocked} onClick={() => run("ignore", () => ignoreCandidate(c.id))}>
              {busy === "ignore" ? <Loader2 className="size-3.5 animate-spin" /> : <X className="size-3.5" />}
              Ignore
            </Button>
            <Button variant="secondary" size="sm" disabled={busy !== null || blocked} onClick={() => (setDraft(toDraft(c)), setEditing(true))}>
              <Pencil className="size-3.5" />
              Edit
            </Button>
            <Button size="sm" disabled={busy !== null || blocked || (!!supersedes && !replacementConfirmed)} onClick={() => run("approve", async () => onApproved(await approveCandidate(c.id, {
              ...(folderId === "inherit" ? {} : { folder_id: folderId || null }),
              ...(supersedes ? { supersedes } : {}),
            })))}>
              {busy === "approve" ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
              {supersedes ? "변경 승인" : "승인"}
            </Button>
          </>
        )}
      </div>
    </Card>
  );
}

/** evidence를 줄 단위로 나누고, 전체 문자열 기준 표시 위치를 각 줄 기준으로 옮긴다 (빈 줄 제외) */
function evidenceLines(evidence: string, marks: TermMark[]) {
  const out: { line: string; lineMarks: TermMark[] }[] = [];
  let offset = 0;
  for (const line of evidence.split("\n")) {
    const start = offset;
    offset += line.length + 1;
    if (!line.trim()) continue;
    const lineMarks = marks
      .filter((m) => m.start >= start && m.end <= start + line.length)
      .map((m) => ({ ...m, start: m.start - start, end: m.end - start }));
    out.push({ line, lineMarks });
  }
  return out;
}
