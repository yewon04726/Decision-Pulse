"use client";

import { useEffect, useRef, useState, useTransition } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Folder, FolderOpen, FolderPlus, GripVertical, Pencil, Trash2, Undo2, Download, X, ArrowUpRight } from "lucide-react";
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
  const [opened, setOpened] = useState<string | null>(null); // 팝업으로 연 폴더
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
    <div className="grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-x-6 gap-y-6">
      {(expanded ? folders : folders.slice(0, 12)).map((f) => {
        const on = opened === f.id || hover === f.id;
        return <div key={f.id} {...dropProps(f.id, f.id)} className={cn("group relative flex flex-col items-center rounded-xl px-2 pb-3 pt-2 text-center transition-colors hover:bg-soft", hover === f.id && "bg-soft ring-2 ring-ink")}>
          <button onClick={() => setOpened(f.id)} className="flex w-full flex-col items-center" aria-haspopup="dialog">
            <Folder strokeWidth={1} className={cn("size-28 transition-colors", on ? "fill-ink/10 text-ink" : "fill-soft text-faint group-hover:text-ink-2")} />
            <span className={cn("mt-0.5 max-w-full truncate text-base", on ? "font-semibold text-ink" : "font-medium text-ink-2")}>{f.name}</span>
            <span className="text-sm tabular-nums text-faint">{f.decision_count}개</span>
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
    {opened && folders.some((f) => f.id === opened) && <FolderWindow
      projectId={projectId}
      folder={folders.find((f) => f.id === opened)!}
      decisions={active.filter((d) => d.folder_id === opened)}
      locked={locked}
      onTakeOut={(id) => move([id], null)}
      onClose={() => setOpened(null)}
    />}
    <p className="text-xs text-faint">현재 유효한 결정만 표시합니다. 이전 버전은 결정 상세의 변경 이력에서 확인할 수 있습니다.</p>
  </div>;
}


/** 폴더를 클릭하면 뜨는 창: 폴더 안 결정 목록. 바깥 클릭 / Esc / X로 닫는다 */
function FolderWindow({ projectId, folder, decisions, locked, onTakeOut, onClose }: {
  projectId: number;
  folder: DecisionFolder;
  decisions: DecisionView[];
  locked: boolean;
  onTakeOut: (id: string) => void;
  onClose: () => void;
}) {
  const panel = useRef<HTMLDivElement>(null);
  // 열릴 때 한 번만 포커스 (preventScroll: 화면이 스크롤되지 않게)
  useEffect(() => panel.current?.focus({ preventScroll: true }), []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const exportQuery = new URLSearchParams({ project_id: String(projectId), folder_id: folder.id });

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/30 p-4" onClick={onClose}>
      <div
        ref={panel}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={`${folder.name} 폴더`}
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[80vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl bg-paper shadow-xl outline-none"
      >
        <header className="flex items-center gap-3 border-b border-line px-6 py-4">
          <FolderOpen strokeWidth={1.4} className="size-7 text-ink-2" />
          <h2 className="text-2xl font-semibold tracking-[-0.02em] text-ink">{folder.name}</h2>
          <span className="text-lg tabular-nums text-faint">{decisions.length}</span>
          <a className="ml-auto flex items-center gap-1 text-sm text-muted hover:text-ink" href={`/api/decision-folders/export?${exportQuery}`}>
            <Download className="size-4" />Markdown
          </a>
          <button type="button" onClick={onClose} aria-label="닫기" className="rounded-lg p-1.5 text-muted hover:bg-soft hover:text-ink">
            <X className="size-5" />
          </button>
        </header>
        {decisions.length ? (
          <ul className="divide-y divide-line overflow-y-auto">
            {decisions.map((d) => (
              <li key={d.id} className="group flex items-start gap-4 px-6 py-4">
                <div className="min-w-0 flex-1">
                  <Link href={`/decisions/${d.id}`} className="inline-flex items-center gap-1 text-lg font-semibold text-ink hover:underline hover:underline-offset-4">
                    {d.title}
                    <ArrowUpRight className="size-4 text-faint" />
                  </Link>
                  <p className="mt-1 text-[15px] leading-relaxed text-ink-2">{d.decision}</p>
                  <p className="mt-1.5 font-mono text-sm text-muted">{formatReviewTrigger(d.review_trigger)}</p>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-2">
                  <ReviewStateBadge decision={d} />
                  <button
                    type="button"
                    disabled={locked}
                    onClick={() => onTakeOut(d.id)}
                    className="text-xs text-muted opacity-0 transition-opacity hover:text-ink group-hover:opacity-100 focus:opacity-100 disabled:opacity-40"
                  >
                    폴더에서 빼기
                  </button>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="px-6 py-14 text-center text-muted">빈 폴더입니다. 아래 결정 목록에서 이 폴더로 끌어다 놓으세요.</p>
        )}
      </div>
    </div>,
    document.body,
  );
}
