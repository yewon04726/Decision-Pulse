"use client";

import { useState, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Folder, FolderPlus, GripVertical, Pencil, Trash2, Undo2, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ReviewStateBadge } from "./status-badge";
import { createDecisionFolder, renameDecisionFolder, deleteDecisionFolder, moveDecisions, undoDecisionMove } from "@/lib/client-api";
import { formatReviewTrigger } from "@/lib/metrics";
import type { DecisionFolder, DecisionView, FolderMoveResult } from "@/lib/types";
import { cn } from "@/lib/utils";

const input = "rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink";
const mime = "application/x-decision-pulse";

export function DecisionLibrary({ projectId, folders, decisions }: { projectId: number; folders: DecisionFolder[]; decisions: DecisionView[] }) {
  const router = useRouter();
  const [refreshing, startRefresh] = useTransition();
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [target, setTarget] = useState("");
  const [hover, setHover] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ id?: string; name: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [lastMove, setLastMove] = useState<FolderMoveResult | null>(null);
  const active = decisions.filter((d) => d.status === "active");
  const currentFilter = filter === "all" || filter === "unfiled" || folders.some((f) => f.id === filter) ? filter : "unfiled";
  const visible = active.filter((d) => (currentFilter === "all" || (currentFilter === "unfiled" ? !d.folder_id : d.folder_id === currentFilter)) && `${d.title} ${d.decision}`.toLocaleLowerCase().includes(query.toLocaleLowerCase()));
  const chosen = selected.filter((id) => visible.some((d) => d.id === id));
  const locked = busy || refreshing;
  const refresh = () => startRefresh(() => router.refresh());
  function openFolder(id: string) { setFilter(id); setSelected([]); setQuery(""); }
  async function perform(fn: () => Promise<void>) {
    if (locked) return;
    setBusy(true); setError("");
    try { await fn(); refresh(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  function move(ids: string[], folderId: string | null) {
    if (!ids.length) return;
    void perform(async () => {
      const result = await moveDecisions(projectId, ids, folderId);
      setLastMove(result); setSelected([]); setNotice(`${ids.length}개 결정을 이동했습니다.`);
    });
  }
  function drop(e: React.DragEvent, folderId: string | null) {
    e.preventDefault(); setHover(null);
    if (locked) return;
    try {
      const data = JSON.parse(e.dataTransfer.getData(mime));
      if (data.projectId !== projectId || !Array.isArray(data.ids) || !data.ids.length || !data.ids.every((id: string) => active.some((d) => d.id === id))) return;
      move(data.ids, folderId);
    } catch { setError("결정 목록에서 항목을 끌어와 주세요."); }
  }
  function dropProps(id: string, folderId: string | null) {
    return { onDragOver: (e: React.DragEvent) => { if (!locked && e.dataTransfer.types.includes(mime)) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; setHover(id); } }, onDragLeave: () => setHover(null), onDrop: (e: React.DragEvent) => drop(e, folderId) };
  }
  const exportQuery = new URLSearchParams({ project_id: String(projectId) });
  if (currentFilter === "unfiled") exportQuery.set("unfiled", "true");
  else if (currentFilter !== "all") exportQuery.set("folder_id", currentFilter);

  return <div className="space-y-7">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex gap-2">
        <Button variant={currentFilter === "all" ? "primary" : "secondary"} onClick={() => openFolder("all")}>전체 {active.length}</Button>
        <div {...dropProps("unfiled", null)} className={cn("rounded-lg", hover === "unfiled" && "ring-2 ring-ink")}>
          <Button variant={currentFilter === "unfiled" ? "primary" : "secondary"} onClick={() => openFolder("unfiled")}>미분류 {active.filter((d) => !d.folder_id).length}</Button>
        </div>
      </div>
      <Button variant="secondary" onClick={() => setEditing({ name: "" })} disabled={locked}><FolderPlus className="size-4" />새 폴더</Button>
    </div>
    {editing && <form className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-surface p-4" onSubmit={(e) => { e.preventDefault(); void perform(async () => {
      if (editing.id) await renameDecisionFolder(projectId, editing.id, editing.name.trim());
      else await createDecisionFolder(projectId, editing.name.trim());
      setEditing(null); setNotice("폴더를 저장했습니다.");
    }); }}>
      <label className="text-sm">{editing.id ? "폴더 이름 변경" : "새 폴더 이름"} <input className={input} autoFocus maxLength={80} value={editing.name} disabled={locked} onChange={(e) => setEditing({ ...editing, name: e.target.value })} /></label>
      <Button type="submit" disabled={locked || !editing.name.trim()}>저장</Button>
      <Button type="button" variant="ghost" disabled={locked} onClick={() => setEditing(null)}>취소</Button>
    </form>}
    {/* 폴더는 카드 없이 폴더 모양만: 아이콘 + 이름 + 개수. 이름 변경·삭제는 마우스를 올리면 보인다 */}
    <div className="grid grid-cols-3 gap-x-4 gap-y-6 sm:grid-cols-4 lg:grid-cols-6">
      {(expanded ? folders : folders.slice(0, 12)).map((f) => {
        const on = currentFilter === f.id || hover === f.id;
        return <div key={f.id} {...dropProps(f.id, f.id)} className="group relative flex flex-col items-center text-center">
          <button onClick={() => openFolder(f.id)} className="flex w-full flex-col items-center" aria-pressed={currentFilter === f.id}>
            <Folder strokeWidth={1.1} className={cn("size-20 transition-colors", on ? "fill-ink/10 text-ink" : "fill-soft text-faint group-hover:text-ink-2")} />
            <span className={cn("mt-1 max-w-full truncate text-sm", on ? "font-semibold text-ink" : "font-medium text-ink-2")}>{f.name}</span>
            <span className="text-xs tabular-nums text-faint">{f.decision_count}</span>
          </button>
          <span className="absolute right-0 top-0 flex opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
            <button className="rounded p-1.5 text-muted hover:bg-soft hover:text-ink" disabled={locked} aria-label={`${f.name} 이름 변경`} onClick={() => setEditing({ id: f.id, name: f.name })}><Pencil className="size-3.5" /></button>
            <button className="rounded p-1.5 text-muted hover:bg-soft hover:text-danger" disabled={locked} aria-label={`${f.name} 폴더 삭제`} onClick={() => { if (window.confirm(`‘${f.name}’ 폴더를 삭제할까요? 결정은 삭제되지 않고 미분류로 이동합니다.`)) void perform(async () => { await deleteDecisionFolder(projectId, f.id); setLastMove(null); setNotice("폴더를 삭제했습니다. 결정은 미분류에 보관됩니다."); }); }}><Trash2 className="size-3.5" /></button>
          </span>
        </div>;
      })}
    </div>
    {folders.length > 12 && <Button variant="ghost" size="sm" onClick={() => setExpanded(!expanded)}>{expanded ? "폴더 접기" : `모든 폴더 보기 (${folders.length})`}</Button>}
    {!folders.length && <p className="rounded-xl border border-dashed border-line-strong p-5 text-sm text-muted">폴더를 만들어 DB 정책, 배포 기준처럼 원하는 이름으로 정리해보세요.</p>}
    {error && <p role="alert" className="rounded-lg bg-danger-soft p-3 text-sm text-danger">{error}</p>}
    {notice && <div role="status" className="flex flex-wrap items-center gap-3 text-sm text-muted">{notice}{lastMove && <Button variant="ghost" size="sm" disabled={locked} onClick={() => void perform(async () => { await undoDecisionMove(projectId, lastMove); setLastMove(null); setNotice("이동을 취소했습니다."); })}><Undo2 className="size-3.5" />이동 실행 취소</Button>}</div>}
    <section className="overflow-hidden rounded-xl border border-line bg-surface" aria-label="보관된 결정">
      <div className="flex flex-wrap items-center gap-3 border-b border-line p-4">
        <h2 className="mr-auto font-semibold">{currentFilter === "all" ? "전체 결정" : currentFilter === "unfiled" ? "미분류" : folders.find((f) => f.id === currentFilter)?.name} <span className="text-muted">{visible.length}</span></h2>
        <input className={input} placeholder="제목·결정 내용 검색" aria-label="결정 검색" value={query} onChange={(e) => { setQuery(e.target.value); setSelected([]); }} />
        <a className="flex items-center gap-1 text-xs text-muted hover:text-ink" href={`/api/decision-folders/export?${exportQuery}`}><Download className="size-3.5" />현재 폴더 Markdown</a>
      </div>
      <div className="flex flex-wrap items-center gap-3 border-b border-line bg-soft p-3 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" disabled={locked || !visible.length} checked={visible.length > 0 && chosen.length === visible.length} onChange={(e) => setSelected(e.target.checked ? visible.map((d) => d.id) : [])} />전체 선택</label>
        <span className="text-muted">{chosen.length}개 선택</span>
        <select aria-label="이동할 폴더" className={input} value={target} disabled={locked} onChange={(e) => setTarget(e.target.value)}><option value="">미분류</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select>
        <Button size="sm" variant="secondary" disabled={locked || !chosen.length} onClick={() => move(chosen, target || null)}>폴더로 이동</Button>
      </div>
      <ul className="divide-y divide-line">
        {visible.map((d) => <li key={d.id} draggable={!locked} onDragStart={(e) => { const ids = chosen.includes(d.id) ? chosen : [d.id]; e.dataTransfer.setData(mime, JSON.stringify({ projectId, ids })); e.dataTransfer.effectAllowed = "move"; }} onDragEnd={() => setHover(null)} className={cn("flex items-start gap-3 p-4", chosen.includes(d.id) && "bg-soft")}>
          <GripVertical aria-hidden className="mt-1 size-4 shrink-0 cursor-grab text-faint" />
          <input type="checkbox" className="mt-1" aria-label={`${d.title} 선택`} disabled={locked} checked={chosen.includes(d.id)} onChange={(e) => setSelected(e.target.checked ? [...chosen, d.id] : chosen.filter((id) => id !== d.id))} />
          <div className="min-w-0 flex-1"><Link href={`/decisions/${d.id}`} draggable={false} className="font-medium hover:underline">{d.title}</Link><p className="mt-1 text-sm text-muted">{formatReviewTrigger(d.review_trigger)}</p><p className="mt-1 text-xs text-faint">{folders.find((f) => f.id === d.folder_id)?.name ?? "미분류"}{d.supersedes && " · 변경 이력 있음"}</p></div>
          <ReviewStateBadge decision={d} />
        </li>)}
      </ul>
      {!visible.length && <p className="p-10 text-center text-sm text-muted">{query ? "검색 결과가 없습니다." : "이곳에 보관된 현재 결정이 없습니다."} <Link href="/review" className="underline">후보 검토하기</Link></p>}
    </section>
    <p className="text-xs text-faint">현재 유효한 결정만 표시합니다. 이전 버전은 결정 상세의 변경 이력에서 확인할 수 있습니다.</p>
  </div>;
}
