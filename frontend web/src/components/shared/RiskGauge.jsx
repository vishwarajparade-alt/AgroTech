import { motion } from 'framer-motion'

function toneFor(value) {
  if (value <= 30) return { stroke: 'var(--app-primary)', label: 'Low Risk', text: 'text-agri' }
  if (value <= 60) return { stroke: 'var(--app-accent)', label: 'Medium Risk', text: 'text-lime' }
  return { stroke: 'var(--app-danger)', label: 'High Risk', text: 'text-danger' }
}

export default function RiskGauge({ value = 18, size = 200 }) {
  const { stroke, label, text } = toneFor(value)
  const radius = (size - 24) / 2
  const circumference = Math.PI * radius // semicircle
  const offset = circumference - (value / 100) * circumference

  return (
    <div className="flex flex-col items-center">
      <div className="relative" style={{ width: size, height: size / 2 + 20 }}>
        <svg width={size} height={size / 2 + 20}>
          <path
            d={`M 12 ${size / 2 + 12} A ${radius} ${radius} 0 0 1 ${size - 12} ${size / 2 + 12}`}
            fill="none"
            stroke="var(--app-border)"
            strokeWidth={16}
            strokeLinecap="round"
          />
          <motion.path
            d={`M 12 ${size / 2 + 12} A ${radius} ${radius} 0 0 1 ${size - 12} ${size / 2 + 12}`}
            fill="none"
            stroke={stroke}
            strokeWidth={16}
            strokeLinecap="round"
            strokeDasharray={circumference}
            initial={{ strokeDashoffset: circumference }}
            animate={{ strokeDashoffset: offset }}
            transition={{ duration: 0.7, ease: 'easeOut' }}
          />
        </svg>
        <div className="absolute inset-x-0 bottom-0 flex flex-col items-center">
          <span className="font-display text-4xl font-extrabold text-ink">{value}%</span>
          <span className={`text-sm font-semibold ${text}`}>{label}</span>
        </div>
      </div>
    </div>
  )
}
