"use client";

import { useState } from "react";
import { createDecisionFolder } from "@/lib/client-api";
import type { DecisionFolder } from "@/lib/types";
import { Button } from "@/components/ui/button";

export function FolderSelect({ projectId, folders, value, onChange, disabled = false, inherit = false }: {
  projectId: number; folders: DecisionFolder[]; value: string;
  onChange: (id: string) => void; disabled?: boolean; inherit?: boolean;
}) {
  const [created, setCreated] = useState<DecisionFolder[]>([]);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const all = [...folders, ...created.filter((c) => !folders.some((f) => f.id === c.id))];
  async function create() {
    setBusy(true); setError("");
    try {
      const folder = await createDecisionFolder(projectId, name.trim());
      setCreated((prev) => [...prev, folder]); onChange(folder.id); setAdding(false); setName("");
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  return <div className="space-y-2">
    <div className="flex flex-wrap items-center gap-2">
      <label className="flex items-center gap-2 text-xs text-muted">저장 위치
        <select aria-label="저장 폴더" className="max-w-64 rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink" value={value} disabled={disabled || busy} onChange={(e) => onChange(e.target.value)}>
          {inherit && <option value="inherit">이전 결정의 폴더 유지</option>}
          <option value="">미분류</option>
          {all.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
        </select>
      </label>
      <Button type="button" variant="ghost" size="sm" disabled={disabled || busy} onClick={() => setAdding(!adding)}>+ 새 폴더</Button>
    </div>
    {adding && <div className="flex flex-wrap gap-2">
      <input aria-label="새 폴더 이름" autoFocus maxLength={80} value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && name.trim() && !busy) { e.preventDefault(); void create(); } }} className="rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm" placeholder="폴더 이름" disabled={busy || disabled} />
      <Button type="button" size="sm" onClick={create} disabled={busy || disabled || !name.trim()}>만들기</Button>
      <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => setAdding(false)}>취소</Button>
    </div>}
    {error && <p role="alert" className="text-xs text-danger">{error}</p>}
  </div>;
}
