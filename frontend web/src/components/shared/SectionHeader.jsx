export default function SectionHeader({ eyebrow, title, description, action }) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        {eyebrow && (
          <span className="inline-flex items-center rounded-full bg-emerald/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-agri">
            {eyebrow}
          </span>
        )}
        <h1 className="mt-2 font-display text-[30px] font-semibold tracking-tight text-ink sm:text-[32px]">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm text-ink-soft">{description}</p>}
      </div>
      {action && <div>{action}</div>}
    </div>
  )
}
