"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { BookText, Loader2, Plus, Search, X } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  addProjectTerm,
  deleteProjectTerm,
  setDefaultTermEnabled,
} from "@/lib/client-api";
import { cn } from "@/lib/utils";
import type { ProjectTerm } from "@/lib/types";

const inputCls =
  "w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink outline-none transition-colors placeholder:text-faint focus:border-ink";

const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");
const MINE = "mine"; // 내 사전: 프로젝트에서 등록하거나 후보에서 고쳐 모인 용어
type IndexKey = string; // "A".."Z" | "#" | MINE

const ORIGIN_LABEL = {
  stack: "정식 표기",
  auto: "자동 발음 표기",
  user: "직접 입력 · 후보에서 수정",
} as const;

interface Entry {
  canonical: string;
  defaultSurfaces: string[]; // 기본 사전 표기
  isDefault: boolean;
  off: boolean; // 이 프로젝트에서 끈 기본 용어
  own: ProjectTerm[]; // 이 프로젝트의 표기 (off 제외)
}

const indexOf = (canonical: string): IndexKey => {
  const c = canonical.trim().charAt(0).toUpperCase();
  return c >= "A" && c <= "Z" ? c : "#";
};

// 기술 용어 사전. 왼쪽 = 사전 본문(오른쪽 끝 A–Z 인덱스로 넘김), 오른쪽 = 검색과 표기 추가.
// 사전에 있는 용어가 후보 문장에 다른 표기로 적히면 빨간 글씨로 표시된다.
export function TermDictionary({
  projectId,
  terms,
  defaults,
  onChanged,
}: {
  projectId: number;
  terms: ProjectTerm[];
  defaults: Record<string, string[]>;
  onChanged: () => void;
}) {
  const [page, setPage] = useState<IndexKey>("A");
  const [focus, setFocus] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [canonical, setCanonical] = useState("");
  const [surface, setSurface] = useState("");
  const [generate, setGenerate] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{
    tone: "ok" | "warn" | "error";
    text: string;
  } | null>(null);
  const pageRef = useRef<HTMLDivElement>(null);

  const entries = useMemo(() => {
    const map = new Map<string, Entry>();
    const get = (c: string) => {
      if (!map.has(c))
        map.set(c, {
          canonical: c,
          defaultSurfaces: [],
          isDefault: false,
          off: false,
          own: [],
        });
      return map.get(c)!;
    };
    for (const [c, vs] of Object.entries(defaults))
      Object.assign(get(c), { defaultSurfaces: vs, isDefault: true });
    for (const t of terms) {
      const e = get(t.canonical);
      if (t.origin === "off") e.off = true;
      else e.own.push(t);
    }
    return [...map.values()].sort((a, b) =>
      a.canonical.localeCompare(b.canonical, "en", { sensitivity: "base" }),
    );
  }, [terms, defaults]);

  const mineCount = entries.filter((e) => e.own.length > 0).length;
  const countOf = (k: IndexKey) =>
    k === MINE
      ? mineCount
      : entries.filter((e) => indexOf(e.canonical) === k).length;
  const shown =
    page === MINE
      ? entries.filter((e) => e.own.length > 0)
      : entries.filter((e) => indexOf(e.canonical) === page);

  const q = query.trim().toLowerCase();
  const results = q
    ? entries
        .filter(
          (e) =>
            e.canonical.toLowerCase().includes(q) ||
            e.defaultSurfaces.some((s) => s.toLowerCase().includes(q)) ||
            e.own.some((t) => t.surface.toLowerCase().includes(q)),
        )
        .slice(0, 30)
    : [];

  // 검색 결과를 누르면 그 용어가 있는 페이지로 넘기고 그 줄로 스크롤
  useEffect(() => {
    if (!focus) return;
    pageRef.current
      ?.querySelector(`[data-term="${CSS.escape(focus)}"]`)
      ?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focus, page]);

  function jump(c: string, mine = false) {
    setPage(mine ? MINE : indexOf(c));
    setFocus(c);
  }

  async function add() {
    const c = canonical.trim();
    if (!c) return;
    setBusy(true);
    setMessage(null);
    try {
      const r = await addProjectTerm(projectId, {
        canonical: c,
        surface: surface.trim() || undefined,
        generate_variants: generate,
      });
      const variants = r.added
        .filter((t) => t.origin !== "stack")
        .map((t) => t.surface);
      setMessage(
        r.warning
          ? { tone: "warn", text: r.warning }
          : {
              tone: "ok",
              text:
                r.added.length === 0
                  ? "이미 등록된 용어입니다."
                  : `${c} 등록${variants.length ? ` · ${variants.join(", ")}` : ""}`,
            },
      );
      setCanonical("");
      setSurface("");
      jump(c, true);
      onChanged();
    } catch (e) {
      setMessage({
        tone: "error",
        text: e instanceof Error ? e.message : String(e),
      });
    } finally {
      setBusy(false);
    }
  }

  async function act(fn: () => Promise<unknown>) {
    try {
      await fn();
      onChanged();
    } catch (e) {
      setMessage({
        tone: "error",
        text: e instanceof Error ? e.message : String(e),
      });
    }
  }

  return (
    <Card>
      <div className="flex items-center gap-2.5 border-b border-line px-5 py-2.5">
        <BookText className="size-5" />
        <h2 className="text-xl font-semibold text-ink">기술 용어 사전</h2>
        <span className="text-xl font-medium tabular-nums text-faint">
          {entries.filter((e) => !e.off || e.own.length).length}
        </span>
      </div>
      <div className="grid lg:grid-cols-[minmax(0,1fr)_20rem]">
        {/* 왼쪽: 인덱스 + 사전 본문 */}
        <div className="flex min-w-0 border-b border-line lg:border-b-0 lg:border-r">
          <div
            ref={pageRef}
            className="[scrollbar-width:none] [&::-webkit-scrollbar]:hidden h-[32rem] min-w-0 flex-1 overflow-y-auto px-5 py-3"
          >
            <div className="flex items-baseline gap-3 border-b border-ink pb-3">
              <h3 className="text-3xl font-semibold tracking-[-0.03em]">
                {page === MINE ? "내 사전" : page}
              </h3>
              <span className="text-sm tabular-nums text-faint">
                {shown.length}
              </span>
            </div>
            {shown.length === 0 ? (
              <p className="py-8 text-sm text-muted">
                {page === MINE
                  ? "아직 직접 추가하거나 후보에서 고친 용어가 없습니다."
                  : "이 글자로 시작하는 용어가 없습니다."}
              </p>
            ) : (
              <dl className="divide-y divide-line">
                {shown.map((e) => (
                  <div
                    key={e.canonical}
                    data-term={e.canonical}
                    className={cn(
                      "flex items-start gap-4 py-3",
                      e.off && "opacity-45",
                      focus === e.canonical && "bg-accent-soft",
                    )}
                  >
                    <dt
                      className="w-40 shrink-0 truncate pt-0.5 font-mono text-[16.5px] font-semibold text-ink"
                      title={e.canonical}
                    >
                      {e.canonical}
                    </dt>
                    <dd className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5 text-sm text-ink-2">
                      {e.defaultSurfaces.length > 0 && page !== MINE && (
                        <span>{e.defaultSurfaces.join(", ")}</span>
                      )}
                      {e.own
                        .filter((t) => t.surface !== e.canonical)
                        .map((t) => (
                          <span
                            key={t.id}
                            title={
                              ORIGIN_LABEL[
                                t.origin as keyof typeof ORIGIN_LABEL
                              ]
                            }
                            className="inline-flex items-center gap-1 rounded-md border border-line-strong px-1.5 py-0.5 text-xs text-ink"
                          >
                            {t.surface}
                            <button
                              onClick={() =>
                                act(() => deleteProjectTerm(projectId, t.id))
                              }
                              className="opacity-50 hover:opacity-100"
                              aria-label={`${t.surface} 삭제`}
                            >
                              <X className="size-3" />
                            </button>
                          </span>
                        ))}
                    </dd>
                    {e.isDefault && (
                      <label
                        className="flex shrink-0 items-center gap-1.5 pt-0.5 text-xs text-muted"
                        title="이 프로젝트에서 이 용어 표시"
                      >
                        <input
                          type="checkbox"
                          className="size-3.5 accent-ink"
                          checked={!e.off}
                          onChange={(ev) =>
                            act(() =>
                              setDefaultTermEnabled(
                                projectId,
                                e.canonical,
                                ev.target.checked,
                              ),
                            )
                          }
                        />
                        사용
                      </label>
                    )}
                  </div>
                ))}
              </dl>
            )}
          </div>
          <nav
            aria-label="사전 인덱스"
            className="[scrollbar-width:none] [&::-webkit-scrollbar]:hidden order-first flex h-[32rem] w-11 shrink-0 flex-col items-center overflow-y-auto border-r border-line py-2"
          >
            {[...LETTERS, "#"].map((k) => {
              const n = countOf(k);
              return (
                <button
                  key={k}
                  type="button"
                  disabled={n === 0}
                  onClick={() => (setPage(k), setFocus(null))}
                  aria-current={page === k}
                  className={cn(
                    "w-8 shrink-0 rounded py-0.5 text-[14.5px] font-semibold tabular-nums transition-colors",
                    page === k
                      ? "bg-ink text-white"
                      : n
                        ? "text-ink-2 hover:bg-soft hover:text-ink"
                        : "text-line-strong",
                  )}
                >
                  {k}
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => (setPage(MINE), setFocus(null))}
              aria-current={page === MINE}
              className={cn(
                "mt-2 w-9 shrink-0 rounded px-0.5 py-1 text-[14px] font-semibold leading-tight transition-colors",
                page === MINE
                  ? "bg-ink text-white"
                  : "text-accent-ink hover:bg-soft",
              )}
            >
              MY
              <span className="block tabular-nums opacity-70">{mineCount}</span>
            </button>
          </nav>
        </div>

        {/* 오른쪽: 검색 + 표기 추가 */}
        <div className="space-y-7 p-5">
          <div>
            <label className="relative block">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="검색 (kafka, 쿠버…)"
                className={cn(inputCls, "pl-9")}
              />
            </label>
            {q && (
              <ul className="[scrollbar-width:none] [&::-webkit-scrollbar]:hidden mt-2 max-h-56 divide-y divide-line overflow-y-auto">
                {results.length === 0 ? (
                  <li className="py-3 text-sm text-muted">
                    사전에 없습니다. 아래에서 추가하세요.
                  </li>
                ) : (
                  results.map((e) => (
                    <li key={e.canonical}>
                      <button
                        type="button"
                        onClick={() => jump(e.canonical)}
                        className="flex w-full items-baseline gap-2 py-2 text-left text-sm hover:text-ink"
                      >
                        <span className="font-mono font-semibold">
                          {e.canonical}
                        </span>
                        <span className="truncate text-xs text-muted">
                          {[
                            ...e.defaultSurfaces,
                            ...e.own.map((t) => t.surface),
                          ]
                            .filter((s) => s !== e.canonical)
                            .join(", ")}
                        </span>
                      </button>
                    </li>
                  ))
                )}
              </ul>
            )}
          </div>

          <form
            className="space-y-2.5"
            onSubmit={(e) => {
              e.preventDefault();
              add();
            }}
          >
            <h4 className="text-sm font-semibold">표기 추가</h4>
            <input
              value={canonical}
              onChange={(e) => setCanonical(e.target.value)}
              placeholder="정식 표기 (예: Karpenter)"
              className={inputCls}
            />
            <input
              value={surface}
              onChange={(e) => setSurface(e.target.value)}
              placeholder="들린 표기 (선택, 예: 카펜터)"
              className={inputCls}
            />
            <label className="flex items-center gap-2 text-xs text-muted">
              <input
                type="checkbox"
                className="size-3.5 accent-ink"
                checked={generate}
                onChange={(e) => setGenerate(e.target.checked)}
              />
              한국어 발음 표기 자동 생성
            </label>
            <Button
              type="submit"
              size="sm"
              disabled={busy || !canonical.trim()}
              className="w-full"
            >
              {busy ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Plus className="size-3.5" />
              )}
              추가
            </Button>
            {message && (
              <p
                className={cn(
                  "text-xs",
                  message.tone === "ok" && "text-ok",
                  message.tone === "warn" && "text-accent-ink",
                  message.tone === "error" && "text-danger",
                )}
              >
                {message.text}
              </p>
            )}
          </form>
        </div>
      </div>
    </Card>
  );
}
