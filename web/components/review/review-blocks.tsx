"use client";

import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

/** Review Memo / Deep Review 공통 UI 조각 */

export function PanelShell({
  id,
  title,
  aside,
  children,
}: {
  id: string;
  title: string;
  aside?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section id={id} className="mb-14 scroll-mt-32 rounded-2xl border border-line bg-surface">
      <header className="flex flex-wrap items-center justify-between gap-3 px-6 pt-6 sm:px-8">
        <h2 className="text-[22px] font-semibold tracking-tight text-ink">{title}</h2>
        {aside && <div className="flex flex-wrap items-center gap-2">{aside}</div>}
      </header>
      <div className="space-y-8 px-6 pb-7 pt-5 sm:px-8">{children}</div>
    </section>
  );
}

/** 번호 매긴 "확인할 것" 목록. 가장 먼저 눈에 들어와야 하는 블록 */
export function CheckList({ title, items }: { title: string; items: { main: React.ReactNode; sub?: React.ReactNode }[] }) {
  if (items.length === 0) return null;
  return (
    <div className="rounded-xl bg-accent-soft px-5 py-5 sm:px-6">
      <h3 className="text-[19px] font-semibold text-accent-ink">{title}</h3>
      <ol className="mt-4 space-y-4">
        {items.map((it, i) => (
          <li key={i} className="flex gap-3.5">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-accent text-[15px] font-semibold text-white">
              {i + 1}
            </span>
            <div className="min-w-0 pt-0.5">
              <p className="text-[18.5px] leading-relaxed text-ink">{it.main}</p>
              {it.sub && <p className="mt-1 text-sm leading-relaxed text-muted">{it.sub}</p>}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** 제목 + 점 목록. 비어 있으면 숨긴다 */
export function PointList({ title, items, tone = "default" }: { title: string; items: React.ReactNode[]; tone?: "default" | "muted" }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h3 className="text-[19px] font-semibold text-ink">{title}</h3>
      <ul className="mt-3 space-y-2.5">
        {items.map((it, i) => (
          <li key={i} className="flex gap-3 text-[18.5px] leading-relaxed">
            <span className={cn("mt-[0.7em] size-1.5 shrink-0 rounded-full", tone === "muted" ? "bg-faint" : "bg-ink")} />
            <span className={tone === "muted" ? "text-ink-2" : "text-ink"}>{it}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 접어 두는 부가 정보 */
export function Fold({ label, children }: { label: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-t border-line pt-5">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-2 hover:text-ink"
      >
        <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} />
        {label}
      </button>
      {open && <div className="mt-5">{children}</div>}
    </div>
  );
}

/** 이전 결과 선택 (2개 이상일 때만) */
export function HistorySelect({
  value,
  options,
  onChange,
}: {
  value: number | undefined;
  options: { id: number; label: string }[];
  onChange: (id: number) => void;
}) {
  if (options.length < 2) return null;
  return (
    <select
      value={value}
      onChange={(e) => onChange(Number(e.target.value))}
      className="h-8 rounded-lg border border-line-strong bg-surface px-2 text-xs text-ink-2 hover:border-ink"
      aria-label="이전 결과"
    >
      {options.map((o) => (
        <option key={o.id} value={o.id}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

export function shortDate(iso: string | null | undefined) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16).replace("T", " ");
  return `${d.getMonth() + 1}월 ${d.getDate()}일 ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
