import { motion } from 'framer-motion'
import { UserPlus, MapPinned, BrainCircuit, Sparkles, ArrowRight } from 'lucide-react'
import Reveal from '../shared/Reveal.jsx'

const steps = [
  { icon: UserPlus, title: 'Create Your Profile', desc: 'Sign up and tell AgroTech AI about your land, location, and current crop.' },
  { icon: MapPinned, title: 'Connect Your Farm', desc: 'Add soil reports, field photos, or just your location — the AI fills in the rest.' },
  { icon: BrainCircuit, title: 'Decision Engine Runs', desc: 'Crop success, risk, budget, and market timing are fused into one recommendation.' },
  { icon: Sparkles, title: 'Act With Confidence', desc: 'Get a season plan, chat with the AI anytime, and track results as they happen.' },
]

export default function LandingHowItWorks() {
  return (
    <section id="how-it-works" className="relative py-24 sm:py-32">
      <div className="pointer-events-none absolute inset-x-0 top-1/2 -z-10 h-96 -translate-y-1/2 bg-gradient-to-r from-emerald/5 via-wheat/5 to-sky/5 blur-3xl" />
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <Reveal className="mx-auto max-w-2xl text-center">
          <span className="inline-flex items-center rounded-full bg-sky/10 px-4 py-1.5 text-xs font-semibold uppercase tracking-wider text-agri">
            Getting Started
          </span>
          <h2 className="mt-4 font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
            From sign-up to smart decisions in minutes
          </h2>
        </Reveal>

        <div className="relative mt-20 grid grid-cols-1 gap-10 sm:grid-cols-2 lg:grid-cols-4 lg:gap-6">
          {steps.map((step, i) => (
            <Reveal key={step.title} delay={i * 0.12} className="relative">
              <div className="flex flex-col items-center text-center lg:items-start lg:text-left">
                <div className="relative mb-6">
                  <motion.div
                    whileHover={{ scale: 1.08, rotate: 3 }}
                    className="flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest shadow-glow"
                  >
                    <step.icon className="h-7 w-7 text-white" strokeWidth={2} />
                  </motion.div>
                  <span className="absolute -right-2 -top-2 flex h-7 w-7 items-center justify-center rounded-full border-2 border-cream bg-ink font-display text-xs font-bold text-white shadow-md">
                    {i + 1}
                  </span>
                </div>
                <h3 className="font-display text-lg font-bold text-ink">{step.title}</h3>
                <p className="mt-2 max-w-[16rem] text-sm leading-relaxed text-ink-soft">{step.desc}</p>
              </div>
              {i < steps.length - 1 && (
                <div className="absolute right-[-1.6rem] top-8 hidden lg:block">
                  <ArrowRight className="h-6 w-6 text-agri/40" />
                </div>
              )}
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  )
}
