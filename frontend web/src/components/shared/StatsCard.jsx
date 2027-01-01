import GlassCard from './GlassCard.jsx'

export default function StatsCard({
  icon: Icon,
  label,
  title,
  value,
  trend,
  subtitle,
  tone = 'from-emerald to-forest',
}) {
  const displayLabel = label ?? title ?? ''
  const labelKey = String(displayLabel).toLowerCase()
  const valueTone = labelKey.includes('weather') || labelKey.includes('rain') ? 'text-info' : labelKey.includes('risk') ? 'text-lime' : 'text-agri'
  return (
    <GlassCard className="p-4">
      <div className="flex items-center justify-between">
        <span className="flex h-10 w-10 items-center justify-center rounded-[14px] border border-[var(--app-border)] bg-[var(--app-bg)]">
          {Icon && (
            <Icon className={`h-4.5 w-4.5 ${tone.includes('sky') ? 'text-info' : tone.includes('wheat') ? 'text-lime' : 'text-agri'}`} />
          )}
        </span>
        {trend && (
          <span className={`text-xs font-semibold ${String(trend).startsWith('-') ? 'text-danger' : 'text-agri'}`}>
            {trend}
          </span>
        )}
      </div>
      <p className={`mt-3 font-display text-xl font-bold ${valueTone}`}>{value}</p>
      <p className="text-xs text-ink-soft">{displayLabel}</p>
      {subtitle && <p className="mt-0.5 text-[11px] text-ink-soft">{subtitle}</p>}
    </GlassCard>
  )
}
