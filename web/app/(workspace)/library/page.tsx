import { Suspense } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { Skeleton } from "@/components/ui/card";
import { DecisionLibrary } from "@/components/decision/decision-library";
import { getDecisionFolders, getDecisions } from "@/lib/api";
import { getCurrentProject } from "@/lib/project";

export default function LibraryPage() {
  return <Suspense fallback={<Skeleton className="h-96" />}><LibraryContent /></Suspense>;
}
async function LibraryContent() {
  const { project } = await getCurrentProject();
  const [folders, decisions] = await Promise.all([getDecisionFolders(project.id), getDecisions(project.id)]);
  return <>
    <PageHeader eyebrow="Decision folders" title="Library" description="결정을 폴더에 모아두세요. 결정을 폴더로 끌어다 놓거나 이동 메뉴를 쓰고, 폴더를 누르면 안의 결정을 볼 수 있습니다." />
    <DecisionLibrary key={project.id} projectId={project.id} folders={folders} decisions={decisions} />
  </>;
}
