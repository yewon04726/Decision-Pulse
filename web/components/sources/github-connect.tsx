"use client";

import { useEffect, useState } from "react";
import { ExternalLink, GitBranch, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { connectGitHub, disconnectGitHub, getGitHubConnection } from "@/lib/client-api";
import type { GitHubConnection } from "@/lib/types";

const LABEL: Record<string, string> = { ci_failure_rate: "CI 실패율", ci_duration_minutes: "CI 소요 시간" };

/** 프로젝트에 GitHub 저장소 하나를 연결한다. 연결하면 최근 7일 CI 실패율 / 소요 시간이 재검토 조건 지표로 쓰인다 */
export function GitHubConnect({ projectId }: { projectId: number }) {
  const [conn, setConn] = useState<GitHubConnection | null>(null);
  const [editing, setEditing] = useState(false);
  const [repo, setRepo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getGitHubConnection(projectId)
      .then(setConn)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [projectId]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      setConn(await connectGitHub(projectId, repo));
      setEditing(false);
      setRepo("");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await disconnectGitHub(projectId);
      setConn((c) => (c ? { ...c, link: null, metrics: [], error: null } : c));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const link = conn?.link ?? null;

  return (
    <div className="mb-16 rounded-xl border border-line bg-surface px-5 py-4">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
        <span className="inline-flex items-center gap-2 text-[19px] font-semibold text-ink">
          <GitBranch className="size-5" />
          GitHub
        </span>

        {conn === null && !error && <Loader2 className="size-4 animate-spin text-muted" />}

        {link && !editing && (
          <>
            <a href={link.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm font-medium text-ink underline-offset-4 hover:underline">
              {link.repo}
              <ExternalLink className="size-3.5" />
            </a>
            {conn?.metrics.map((m) => (
              <span key={m.metric_name} className="text-sm text-ink-2">
                {LABEL[m.metric_name] ?? m.metric_name} <b className="tabular-nums text-ink">{m.value}</b>
                {m.unit === "%" ? "%" : ` ${m.unit}`}
              </span>
            ))}
            {conn?.metrics.length ? <span className="text-sm text-muted">최근 7일</span> : null}
            <span className="ml-auto flex gap-2">
              <Button size="sm" variant="ghost" onClick={() => (setRepo(link.repo), setEditing(true))}>
                변경
              </Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={remove}>
                연결 해제
              </Button>
            </span>
          </>
        )}

        {conn !== null && (!link || editing) && (
          <form
            className="flex min-w-0 flex-1 flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (repo.trim()) save();
            }}
          >
            <input
              value={repo}
              onChange={(e) => setRepo(e.target.value)}
              placeholder="owner/repo 또는 저장소 링크"
              className="h-10 min-w-0 flex-1 rounded-lg border border-line-strong bg-surface px-3 text-sm outline-none focus:border-ink sm:max-w-md"
            />
            <Button type="submit" size="md" disabled={busy || !repo.trim()}>
              {busy && <Loader2 className="size-4 animate-spin" />}
              연결
            </Button>
            {editing && (
              <Button type="button" size="md" variant="ghost" onClick={() => setEditing(false)}>
                취소
              </Button>
            )}
          </form>
        )}
      </div>
      {(error || conn?.error) && <p className="mt-3 text-sm text-danger">{error ?? conn?.error}</p>}
    </div>
  );
}
