import { Inbox, AlertTriangle, RotateCcw } from 'lucide-react'

export function EmptyState({ title = 'Nothing here yet', description, icon: Icon = Inbox }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-[var(--app-border)] bg-[var(--app-surface)] px-6 py-14 text-center">
      <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-ink/5">
        <Icon className="h-5 w-5 text-ink-soft" />
      </span>
      <p className="font-display text-sm font-bold text-ink">{title}</p>
      {description && <p className="max-w-sm text-xs text-ink-soft">{description}</p>}
    </div>
  )
}

export function ErrorState({ title = 'Something went wrong', description, onRetry }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-[var(--app-danger)]/35 bg-danger/12 px-6 py-14 text-center">
      <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-danger/12">
        <AlertTriangle className="h-5 w-5 text-danger" />
      </span>
      <p className="font-display text-sm font-bold text-ink">{title}</p>
      {description && <p className="max-w-sm text-xs text-ink-soft">{description}</p>}
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-ink px-3 py-1.5 text-xs font-semibold text-white"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Retry
        </button>
      )}
    </div>
  )
}
