import { Suspense } from "react";
import Link from "next/link";
import { ChevronDown, ExternalLink } from "lucide-react";
import { PageHeader } from "@/components/layout/page-header";
import { EmptyState, Section, Skeleton } from "@/components/ui/card";
import { HumanAuthoredTag, SourceTypeBadge } from "@/components/decision/status-badge";
import { AudioStatus } from "@/components/sources/audio-status";
import { AddSourceButton } from "@/components/sources/add-source";
import { GitHubConnect } from "@/components/sources/github-connect";
import { MeetingCalendar } from "@/components/sources/meeting-calendar";
import { getCandidates, getDecisions, getScheduledMeetings, getSourceLinks, getSources } from "@/lib/api";
import { buildMeetingEntries, sourceLinks, writtenDate } from "@/lib/meeting-date";
import { getCurrentProject } from "@/lib/project";

const TITLE = { eyebrow: "Evidence", title: "Sources", description: "결정의 근거가 되는 원문과 회의 기록. 모든 원문 입력은 여기서 시작합니다." };

// Sources = 모든 원문 입력(Add source) + 원문 archive. ?add=1이면 Add source를 열고 시작한다
export default function SourcesPage({ searchParams }: PageProps<"/sources">) {
  return (
    <Suspense
      fallback={
        <>
          <PageHeader {...TITLE} />
          <Skeleton className="h-96" />
        </>
      }
    >
      {searchParams.then((sp) => (
        <SourcesContent openAdd={sp.add === "1"} />
      ))}
    </Suspense>
  );
}

async function SourcesContent({ openAdd }: { openAdd: boolean }) {
  const { project } = await getCurrentProject();
  const [sources, decisions, candidates, externalLinks, scheduled] = await Promise.all([
    getSources(project.id),
    getDecisions(project.id),
    getCandidates(project.id), // 전체 상태 (pending / approved / ignored)
    getSourceLinks(project.id), // 노션에서 가져온 원문의 원본 링크
    getScheduledMeetings(project.id), // 캘린더의 예정 회의
  ]);
  // 같은 노션 페이지를 여러 번 가져왔으면 가장 최근 것만 현재 버전
  const latestImport = new Map<string, string>();
  for (const l of Object.values(externalLinks)) {
    const cur = latestImport.get(l.external_id);
    if (!cur || externalLinks[cur].imported_at < l.imported_at) latestImport.set(l.external_id, l.source_id);
  }

  // Calendar = 결정 활동과 연결된 회의록만 / All sources = 모든 Source (필터 없음)
  const links = sourceLinks(candidates, decisions);
  const { approvedAt, decisionCount, candidateCount } = links;
  const entries = buildMeetingEntries(sources, links);

  // 전체 목록 날짜: 회의록 캘린더와 같은 규칙 (적힌 날짜 → Approve 날짜), 회의록이 아닌 문서는 Source 날짜. 최신순, 날짜 없는 것은 맨 뒤
  const entryById = new Map(entries.map((e) => [e.id, e]));
  const DATE_BASIS = { written: null, approved: "Approve 기준", source: "등록 날짜" } as const;
  const datedOf = (s: (typeof sources)[number]): { date: string; basis: keyof typeof DATE_BASIS } | null => {
    const written = entryById.get(s.id)?.basis === "approved" ? null : writtenDate(s.content ?? "")?.date;
    if (written) return { date: written, basis: "written" };
    const approvedDate = approvedAt.get(s.id)?.slice(0, 10);
    if (approvedDate) return { date: approvedDate, basis: "approved" };
    return s.date ? { date: s.date, basis: "source" } : null;
  };
  const dateOf = (s: (typeof sources)[number]) => datedOf(s)?.date ?? null;
  const sorted = [...sources].sort((a, b) => {
    const da = dateOf(a);
    const db = dateOf(b);
    if (da && db && da !== db) return db.localeCompare(da);
    if (!da !== !db) return da ? -1 : 1;
    return b.id.localeCompare(a.id);
  });

  // 캘린더 첫 화면: 항상 오늘이 있는 달
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const thisMonth = today.slice(0, 7);
  const initialMonth = thisMonth;

  return (
    <>
      <PageHeader {...TITLE} actions={<AddSourceButton project={project} defaultOpen={openAdd} />} />
      <Section
        eyebrow="Decision timeline"
        title="Calendar"
        count={entries.length}
        description="결정이나 후보가 나온 회의 기록만 날짜별로 보여 줍니다."
        className="mb-16"
      >
        <MeetingCalendar entries={entries} initialMonth={initialMonth} today={today} projectId={project.id} scheduled={scheduled} />
      </Section>

      <GitHubConnect projectId={project.id} />

      <h2 className="mb-4 flex items-baseline gap-2.5 text-xl font-semibold tracking-tight">
        All sources <span className="text-base font-medium tabular-nums text-faint">{sorted.length}</span>
        <span className="text-xs font-normal text-muted">프로젝트에 등록된 모든 원문 · 최신순</span>
      </h2>
      {sorted.length === 0 && (
        <EmptyState>이 프로젝트에 등록된 Source가 없습니다. Add source로 회의록 · 문서 · 오디오를 추가하세요.</EmptyState>
      )}
      <div className={sorted.length === 0 ? "hidden" : "divide-y divide-line border-y border-ink"}>
        {sorted.map((s) => {
          const linked = decisions.filter((d) => d.evidence.some((e) => e.source_id === s.id));
          const dated = datedOf(s);
          return (
            <details key={s.id} id={s.id} className="group scroll-mt-32 target:bg-soft">
              <summary className="flex cursor-pointer list-none items-center gap-3 px-1 py-5 transition-colors hover:bg-surface sm:px-3">
                <SourceTypeBadge type={s.type} />
                {s.audio && (
                  <span
                    className={
                      s.audio.transcription_status === "ready"
                        ? "text-[14px] font-semibold uppercase tracking-[0.08em] text-muted"
                        : s.audio.transcription_status === "failed"
                          ? "text-[14px] font-semibold uppercase tracking-[0.08em] text-danger"
                          : "animate-pulse text-[14px] font-semibold uppercase tracking-[0.08em] text-ink"
                    }
                  >
                    {{ uploaded: "Transcribing…", transcribing: "Transcribing…", ready: "Ready", failed: "Failed" }[
                      s.audio.transcription_status
                    ]}
                  </span>
                )}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[16.5px] font-medium text-ink">{s.title}</span>
                  <span className="block truncate text-xs text-muted">{s.summary}</span>
                </span>
                {externalLinks[s.id] && (
                  <span className="shrink-0 rounded border border-line-strong px-1.5 py-0.5 text-[14px] font-semibold text-ink-2">
                    Notion
                    {latestImport.get(externalLinks[s.id].external_id) !== s.id && <span className="ml-1 font-normal text-faint">이전 버전</span>}
                  </span>
                )}
                {s.human_authored && <HumanAuthoredTag />}
                <span className="hidden text-right text-xs tabular-nums text-faint sm:block">
                  {dated?.date ?? "날짜 없음"}
                  {dated && DATE_BASIS[dated.basis] && <span className="block text-[14px]">{DATE_BASIS[dated.basis]}</span>}
                </span>
                {/* 연결 상태 (Calendar 표시 기준과 같은 sourceLinks) */}
                <span className="shrink-0 text-right text-[14.5px] leading-snug tabular-nums text-muted">
                  {decisionCount.get(s.id) || candidateCount.get(s.id) ? (
                    <>
                      <span className="block">Decisions {decisionCount.get(s.id) ?? 0}</span>
                      <span className="block">Candidates {candidateCount.get(s.id) ?? 0}</span>
                    </>
                  ) : (
                    <span className="text-faint">Unlinked</span>
                  )}
                </span>
                <ChevronDown className="size-4 text-faint transition-transform group-open:rotate-180" />
              </summary>
              <div className="space-y-4 px-1 pb-6 sm:px-3">
                {s.audio && <AudioStatus sourceId={s.id} projectId={project.id} audio={s.audio} />}
                {externalLinks[s.id] && (
                  <a
                    href={externalLinks[s.id].url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-ink underline-offset-4 hover:underline"
                  >
                    <ExternalLink className="size-3.5" />
                    노션에서 열기
                    <span className="font-normal text-faint">
                      · 노션 수정일 {externalLinks[s.id].external_edited_at?.slice(0, 10) ?? "알 수 없음"} 기준
                    </span>
                  </a>
                )}
                {/* 오디오면 timestamp가 붙은 raw transcript (추출 전에 STT 결과 자체를 확인) */}
                {s.content ? (
                  <pre className="overflow-x-auto rounded-xl border border-line bg-surface p-5 font-sans text-sm leading-relaxed whitespace-pre-wrap text-ink-2">
                    {s.content}
                  </pre>
                ) : (
                  <p className="rounded-lg bg-soft p-4 text-sm text-faint">아직 transcript가 없습니다.</p>
                )}
                {linked.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {linked.map((d) => (
                      <Link
                        key={d.id}
                        href={`/decisions/${d.id}`}
                        className="rounded-md border border-line-strong px-2 py-1 font-mono text-xs text-ink transition-colors hover:border-ink"
                      >
                        {d.id}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            </details>
          );
        })}
      </div>
    </>
  );
}
