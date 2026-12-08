/** 화면 제목: 큰 타이포그래피 + 작은 eyebrow. 설명은 짧게 */
export function PageHeader({
  title,
  description,
  actions,
  eyebrow,
  heading,
}: {
  title?: React.ReactNode;
  /** 제목+설명 자리를 통째로 바꿀 때 (예: Overview의 프로젝트 이름 편집) */
  heading?: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  eyebrow?: React.ReactNode;
}) {
  return (
    <div className="mb-10 flex flex-col gap-5 sm:mb-12 lg:flex-row lg:items-end lg:justify-between">
      <div className="min-w-0">
        {eyebrow && <div className="eyebrow mb-3">{eyebrow}</div>}
        {heading ?? (
          <>
            <h1 className="text-[34px] font-semibold leading-[1.04] tracking-[-0.035em] text-ink sm:text-[44px]">{title}</h1>
            {description && <p className="mt-3 max-w-2xl text-[18.5px] leading-relaxed text-muted">{description}</p>}
          </>
        )}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
