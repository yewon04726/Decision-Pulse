"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Check, Loader2, Pencil, X } from "lucide-react";
import { updateProject } from "@/lib/client-api";
import type { Project } from "@/lib/types";

const field =
  "w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-ink outline-none transition-colors placeholder:text-faint focus:border-ink";

/** Overview 제목: 마우스를 올리면 연필이 보이고, 누르면 이름·설명을 그 자리에서 고친다 */
export function ProjectTitleEditor({ project }: { project: Pick<Project, "id" | "name" | "description"> }) {
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function start() {
    setName(project.name);
    setDescription(project.description);
    setError(null);
    setEditing(true);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || saving) return;
    setSaving(true);
    setError(null);
    try {
      await updateProject(project.id, { name: name.trim(), description: description.trim() });
      setEditing(false);
      router.refresh(); // 제목, 상단 프로젝트 선택 메뉴 갱신
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  if (editing)
    return (
      <form onSubmit={save} onKeyDown={(e) => e.key === "Escape" && setEditing(false)} className="max-w-2xl space-y-2.5">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={80}
          autoFocus
          aria-label="프로젝트 이름"
          className={`${field} text-[30px] font-semibold tracking-[-0.03em] sm:text-[36px]`}
        />
        <input
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          maxLength={500}
          placeholder="설명 (선택)"
          aria-label="프로젝트 설명"
          className={`${field} text-[18.5px]`}
        />
        {error && <p className="text-sm text-danger">{error}</p>}
        <div className="flex gap-2">
          <button
            type="submit"
            disabled={saving || !name.trim()}
            className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-ink px-4 text-sm font-medium text-white transition-colors hover:bg-ink-2 disabled:bg-line-strong"
          >
            {saving ? <Loader2 className="size-4 animate-spin" /> : <Check className="size-4" />}
            저장
          </button>
          <button
            type="button"
            onClick={() => setEditing(false)}
            disabled={saving}
            className="inline-flex h-10 items-center gap-1.5 rounded-lg px-4 text-sm text-muted transition-colors hover:bg-soft hover:text-ink"
          >
            <X className="size-4" />
            취소
          </button>
        </div>
      </form>
    );

  return (
    <div className="group">
      <h1 className="flex items-center gap-3 text-[34px] font-semibold leading-[1.04] tracking-[-0.035em] text-ink sm:text-[44px]">
        <span className="min-w-0">{project.name}</span>
        <button
          type="button"
          onClick={start}
          aria-label="프로젝트 이름 변경"
          className="shrink-0 rounded-lg p-2 text-muted opacity-0 transition-opacity hover:bg-soft hover:text-ink focus:opacity-100 group-hover:opacity-100"
        >
          <Pencil className="size-5" />
        </button>
      </h1>
      {project.description && <p className="mt-3 max-w-2xl text-[18.5px] leading-relaxed text-muted">{project.description}</p>}
    </div>
  );
}
