import { motion } from 'framer-motion'
import {
  Database,
  CloudSun,
  Droplets,
  Sprout,
  Wallet,
  LineChart,
  Bug,
  Gauge,
  ShieldAlert,
  Wallet as WalletIcon,
  CalendarRange,
  Wheat,
  Clock3,
  Sparkles,
} from 'lucide-react'

import SectionHeader from '../shared/SectionHeader.jsx'
import GlassCard from '../shared/GlassCard.jsx'

const inputs = [
  { icon: Database, label: 'Farm Data' },
  { icon: CloudSun, label: 'Weather + Climate' },
  { icon: Droplets, label: 'Soil + Water' },
  { icon: Sprout, label: 'Crop' },
  { icon: WalletIcon, label: 'Budget' },
  { icon: LineChart, label: 'Market' },
  { icon: Bug, label: 'Disease Risk' },
]

const outputs = [
  { icon: Gauge, label: 'Crop Success Score' },
  { icon: ShieldAlert, label: 'Risk Index' },
  { icon: Wallet, label: 'Budget Plan' },
  { icon: CalendarRange, label: 'Seasonal Plan' },
  { icon: Wheat, label: 'Harvest Plan' },
  { icon: Clock3, label: 'Market Timing' },
  { icon: Sparkles, label: 'Personalized Recommendation' },
]

const W = 1000
const H = 720

const inX = 150
const centerX = 500
const outX = 850

const inYs = inputs.map((_, i) => 45 + i * 90)
const outYs = outputs.map((_, i) => 45 + i * 105)

const centerY = H / 2

function Node({
  x,
  y,
  icon: Icon,
  label,
  tone = 'from-emerald to-forest',
  big = false,
}) {
  return (
    <div
      className="absolute flex -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-1.5"
      style={{
        left: `${(x / W) * 100}%`,
        top: `${(y / H) * 100}%`,
        width: big ? 180 : 140,
      }}
    >
      <motion.span
        initial={{ scale: 0.8, opacity: 0 }}
        whileInView={{ scale: 1, opacity: 1 }}
        viewport={{ once: true }}
        transition={{ duration: 0.5 }}
        className={`flex items-center justify-center rounded-2xl bg-gradient-to-br ${tone} shadow-glow ${
          big ? 'h-20 w-20' : 'h-12 w-12'
        }`}
      >
        <Icon
          className={
            big
              ? 'h-9 w-9 text-white'
              : 'h-5 w-5 text-white'
          }
        />
      </motion.span>

      <span
        className={`text-center text-[11px] font-semibold leading-tight text-ink ${
          big ? 'font-display text-sm' : ''
        }`}
      >
        {label}
      </span>
    </div>
  )
}

function Lines({ from, to, color }) {
  return (
    <>
      {from.map((f, i) => {
        const midX = (f.x + to.x) / 2

        return (
          <path
            key={i}
            d={`M ${f.x} ${f.y} Q ${midX} ${f.y} ${to.x} ${to.y}`}
            fill="none"
            stroke={color}
            strokeWidth={2}
            className="animate-dash"
            opacity={0.5}
          />
        )
      })}
    </>
  )
}

export default function DecisionEngine() {
  return (
    <>
      <SectionHeader
        eyebrow="The Core Innovation"
        title="AgroTech AI Decision Engine"
        description="Every module feeds one neural core. Weather, soil, crop, budget, market and disease-risk signals are fused into a single, explainable recommendation for your farm."
      />

      {/* Desktop / tablet diagram */}
      <GlassCard className="relative hidden overflow-hidden p-6 lg:block">
        <div
          className="relative mx-auto w-full"
          style={{
            maxWidth: 1000,
            aspectRatio: `${W} / ${H}`,
          }}
        >
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="absolute inset-0 h-full w-full"
          >
            {/* Input connections */}
            <Lines
              from={inYs.map((y) => ({
                x: inX + 60,
                y,
              }))}
              to={{
                x: centerX - 90,
                y: centerY,
              }}
              color="var(--app-primary-dark)"
            />

            {/* Output connections */}
            {outYs.map((y, i) => (
              <path
                key={i}
                d={`M ${centerX + 90} ${centerY} Q ${
                  (centerX + outX) / 2
                } ${centerY} ${outX - 60} ${y}`}
                fill="none"
                stroke="var(--app-primary-dark)"
                strokeWidth={2}
                className="animate-dash"
                opacity={0.5}
              />
            ))}
          </svg>

          {/* Input nodes */}
          {inputs.map((inp, i) => (
            <Node
              key={inp.label}
              x={inX}
              y={inYs[i]}
              icon={inp.icon}
              label={inp.label}
              tone={
                i === 0
                  ? 'from-earth to-olive'
                  : 'from-sky to-emerald'
              }
            />
          ))}

          {/* AgroTech AI Decision Engine */}
          <Node
            x={centerX}
            y={centerY}
            icon={Sprout}
            label="AgroTech AI Decision Engine"
            tone="from-forest via-emerald to-olive"
            big
          />

          {/* Output nodes */}
          {outputs.map((out, i) => (
            <Node
              key={out.label}
              x={outX}
              y={outYs[i]}
              icon={out.icon}
              label={out.label}
              tone="from-wheat to-earth"
            />
          ))}
        </div>
      </GlassCard>

      {/* Mobile flow */}
      <div className="space-y-6 lg:hidden">
        <GlassCard className="p-5">
          <p className="mb-3 text-xs font-bold uppercase tracking-wide text-ink-soft">
            Signals In
          </p>

          <div className="grid grid-cols-2 gap-3">
            {inputs.map((inp) => {
              const Icon = inp.icon

              return (
                <div
                  key={inp.label}
                  className="flex items-center gap-2 rounded-xl bg-[var(--app-surface)] px-3 py-2.5"
                >
                  <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-sky to-emerald">
                    <Icon className="h-4 w-4 text-white" />
                  </span>

                  <span className="text-xs font-medium text-ink">
                    {inp.label}
                  </span>
                </div>
              )
            })}
          </div>
        </GlassCard>

        {/* Center AgroTech AI icon */}
        <div className="flex justify-center">
          <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-forest via-emerald to-olive shadow-glow animate-glow-pulse">
            <Sprout className="h-8 w-8 text-white" />
          </div>
        </div>

        <p className="text-center font-display text-sm font-bold text-ink">
          AgroTech AI Decision Engine
        </p>

        <GlassCard className="p-5">
          <p className="mb-3 text-xs font-bold uppercase tracking-wide text-ink-soft">
            Recommendations Out
          </p>

          <div className="grid grid-cols-2 gap-3">
            {outputs.map((out) => {
              const Icon = out.icon

              return (
                <div
                  key={out.label}
                  className="flex items-center gap-2 rounded-xl bg-[var(--app-surface)] px-3 py-2.5"
                >
                  <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-wheat to-earth">
                    <Icon className="h-4 w-4 text-white" />
                  </span>

                  <span className="text-xs font-medium text-ink">
                    {out.label}
                  </span>
                </div>
              )
            })}
          </div>
        </GlassCard>
      </div>
    </>
  )
}