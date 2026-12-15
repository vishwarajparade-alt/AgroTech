import { useId } from 'react'
import { motion } from 'framer-motion'

export default function ProgressRing({ value = 75, size = 88, stroke = 8, label, sublabel, tone = 'gradient' }) {
  const reactId = useId()
  const gradientId = `ring-${reactId.replace(/[^a-zA-Z0-9_-]/g, '')}`
  const radius = (size - stroke) / 2
  const circumference = 2 * Math.PI * radius
  const offset = circumference - (value / 100) * circumference

  return (
    <div className="flex flex-col items-center justify-center">
      <div className="relative" style={{ width: size, height: size }}>
        <svg width={size} height={size} className="-rotate-90">
          <defs>
            <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="var(--app-primary-bright)" />
              <stop offset="100%" stopColor="var(--app-accent)" />
            </linearGradient>
          </defs>
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="var(--app-border)"
            strokeWidth={stroke}
          />
          <motion.circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={tone === 'gradient' ? `url(#${gradientId})` : tone}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={circumference}
            initial={{ strokeDashoffset: circumference }}
            animate={{ strokeDashoffset: offset }}
            transition={{ duration: 0.7, ease: 'easeOut' }}
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="font-display text-lg font-extrabold tabular-nums text-ink">{value}</span>
          {label && (
            <span className="text-[9px] font-semibold uppercase tracking-wide text-ink-soft">{label}</span>
          )}
        </div>
      </div>
      {sublabel && <span className="mt-2 text-xs text-ink-soft">{sublabel}</span>}
    </div>
  )
}
