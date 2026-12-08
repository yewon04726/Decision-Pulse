// 서버 컴포넌트용 데이터 접근 계층. backend(FastAPI :8001)를 호출한다.
// 모든 목록 조회는 project 범위다. 현재 지표는 매 요청마다 새로 조회해야 하므로 캐시하지 않는다.

import type { DecisionFolder, Candidate, CandidateTermMarks, DecisionView, DemoState, MetricsResponse, Project, ReviewMemo, ScheduledMeeting, Source, SourceLink, ProjectTerm } from "./types";

export const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8001";

export class BackendUnavailableError extends Error {
  constructor(path: string, cause: unknown) {
    super(`backend(${BACKEND_URL})에 연결할 수 없습니다: GET ${path}`, { cause });
    this.name = "BackendUnavailableError";
  }
}

async function get<T>(path: string): Promise<T | null> {
  let res: Response;
  try {
    res = await fetch(`${BACKEND_URL}${path}`, { cache: "no-store" });
  } catch (e) {
    throw new BackendUnavailableError(path, e);
  }
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`GET ${path} → HTTP ${res.status}: ${await res.text()}`);
  return res.json() as Promise<T>;
}

export async function getProjects(): Promise<Project[]> {
  return (await get<Project[]>("/api/projects")) ?? [];
}

export async function getDecisions(projectId: number): Promise<DecisionView[]> {
  return (await get<DecisionView[]>(`/api/decisions?project_id=${projectId}`)) ?? [];
}

export async function getDecision(id: string): Promise<DecisionView | null> {
  return get<DecisionView>(`/api/decisions/${encodeURIComponent(id)}`);
}

export async function getMetrics(projectId: number): Promise<MetricsResponse> {
  return (await get<MetricsResponse>(`/api/metrics?project_id=${projectId}`))!;
}

export async function getSources(projectId: number): Promise<Source[]> {
  return (await get<Source[]>(`/api/sources?project_id=${projectId}`)) ?? [];
}

export async function getCandidates(
  projectId: number,
  status?: "pending" | "approved" | "ignored" | "processed",
): Promise<Candidate[]> {
  const q = status ? `&status=${status}` : "";
  return (await get<Candidate[]>(`/api/candidates?project_id=${projectId}${q}`)) ?? [];
}

/** Sources 캘린더의 예정 회의 */
export async function getScheduledMeetings(projectId: number): Promise<ScheduledMeeting[]> {
  return (await get<ScheduledMeeting[]>(`/api/scheduled-meetings?project_id=${projectId}`)) ?? [];
}

/** 외부(노션)에서 가져온 Source의 원본 링크: source_id → 링크 */
export async function getSourceLinks(projectId: number): Promise<Record<string, SourceLink>> {
  return (await get<Record<string, SourceLink>>(`/api/source-links?project_id=${projectId}`)) ?? {};
}

/** 프로젝트 기술 용어 사전 */
export async function getProjectTerms(projectId: number): Promise<ProjectTerm[]> {
  return (await get<ProjectTerm[]>(`/api/projects/${projectId}/terms`)) ?? [];
}

/** 기본 기술 용어 사전 (모든 프로젝트 공통): 정식 표기 → 발음 표기 */
export async function getDefaultTerms(): Promise<Record<string, string[]>> {
  return (await get<Record<string, string[]>>("/api/term-defaults")) ?? {};
}

/** 검토 대기 후보별 기술 용어 표시 위치 (후보 id → 필드별 표시). 표시만 하고 내용은 바꾸지 않는다 */
export async function getTermMarks(projectId: number): Promise<Record<string, CandidateTermMarks>> {
  return (await get<Record<string, CandidateTermMarks>>(`/api/projects/${projectId}/term-marks`)) ?? {};
}

/** 결정의 Review Memo 목록 (최신순). 읽기 전용 — Overview의 최근 메모 표시용 */
export async function getReviewMemos(decisionId: string): Promise<ReviewMemo[]> {
  return (await get<ReviewMemo[]>(`/api/decisions/${encodeURIComponent(decisionId)}/review-memos`)) ?? [];
}

/** Demo Mode가 켜져 있는지 (backend DEMO_MODE_ENABLED). 꺼져 있거나 backend에 연결할 수 없으면 false — 메뉴를 숨긴다 */
export async function isDemoEnabled(): Promise<boolean> {
  try {
    return (await get<{ enabled: boolean }>("/api/demo/status"))?.enabled === true;
  } catch {
    return false;
  }
}

/** Demo Control Center 상태. Demo Mode가 꺼져 있으면 null (404) */
export async function getDemoState(): Promise<DemoState | null> {
  return get<DemoState>("/api/demo/state");
}

export async function getDecisionFolders(projectId: number): Promise<DecisionFolder[]> {
  return (await get<DecisionFolder[]>(`/api/folders?project_id=${projectId}`)) ?? [];
}
