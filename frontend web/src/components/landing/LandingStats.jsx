import { Users, Target, Layers, Languages, Activity, Landmark } from 'lucide-react'
import Reveal from '../shared/Reveal.jsx'
import Counter from '../shared/Counter.jsx'

const stats = [
  { icon: Users, value: 1000, suffix: '+', label: 'Farmers Served' },
  { icon: Target, value: 95, suffix: '%', label: 'AI Accuracy' },
  { icon: Layers, value: 50, suffix: '+', label: 'Crop Models' },
  { icon: Languages, value: 3, suffix: '', label: 'Supported Languages' },
  { icon: Activity, value: 40, suffix: 'K+', label: 'Daily Predictions' },
  { icon: Landmark, value: 22, suffix: '+', label: 'Government Schemes' },
]

export default function LandingStats() {
  return (
    <section id="stats" className="relative py-20">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <Reveal>
          <div className="gradient-border relative overflow-hidden rounded-[2rem] bg-gradient-to-br from-forest via-emerald to-olive p-10 shadow-pop sm:p-14">
            <div className="pointer-events-none absolute -left-10 -top-10 h-56 w-56 rounded-full bg-white/10 blur-3xl" />
            <div className="pointer-events-none absolute -bottom-16 -right-10 h-64 w-64 rounded-full bg-wheat/25 blur-3xl" />

            <div className="relative grid grid-cols-2 gap-8 sm:grid-cols-3 lg:grid-cols-6">
              {stats.map((s) => (
                <div key={s.label} className="text-center">
                  <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-xl bg-white/15 backdrop-blur">
                    <s.icon className="h-5 w-5 text-white" />
                  </div>
                  <p className="font-display text-2xl font-extrabold text-white sm:text-3xl">
                    <Counter value={s.value} suffix={s.suffix} />
                  </p>
                  <p className="mt-1 text-xs font-medium text-white/80">{s.label}</p>
                </div>
              ))}
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}
