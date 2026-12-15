import { Link } from 'react-router-dom'
import { ArrowRight, MessageCircle } from 'lucide-react'
import Reveal from '../shared/Reveal.jsx'

export default function LandingCTA() {
  return (
    <section className="relative py-20 sm:py-28">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <Reveal>
          <div className="relative overflow-hidden rounded-[2rem] bg-gradient-to-br from-forest via-emerald to-olive px-8 py-16 text-center shadow-pop sm:px-16 sm:py-20">
            <div className="pointer-events-none absolute inset-0 bg-grid opacity-20 [mask-image:radial-gradient(ellipse_at_center,black,transparent_70%)]" />
            <div className="pointer-events-none absolute -left-16 -top-16 h-64 w-64 animate-blob rounded-full bg-white/10 blur-3xl" />
            <div className="pointer-events-none absolute -bottom-20 -right-16 h-72 w-72 animate-blob rounded-full bg-wheat/25 blur-3xl" />

            <div className="relative">
              <h2 className="font-display text-3xl font-extrabold tracking-tight text-white sm:text-4xl lg:text-5xl">
                Your Farm Deserves an AI Co-Pilot
              </h2>
              <p className="mx-auto mt-4 max-w-xl text-base text-white/85 sm:text-lg">
                Launch the workspace and ask AgroTech AI anything — from today's weather
                to your next season's budget.
              </p>
              <div className="mt-9 flex flex-col items-center justify-center gap-4 sm:flex-row">
                <Link
                  to="/dashboard"
                  className="group inline-flex items-center justify-center gap-2 rounded-xl bg-lime px-7 py-3.5 text-sm font-semibold text-forest shadow-lg transition-all duration-200 hover:scale-[1.02] active:scale-[0.98]"
                >
                  Launch AI Dashboard
                  <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
                </Link>
                <Link
                  to="/dashboard/chat"
                  className="inline-flex items-center justify-center gap-2 rounded-xl border border-white/40 bg-white/10 px-7 py-3.5 text-sm font-semibold text-white backdrop-blur transition-all duration-200 hover:scale-[1.02] hover:bg-white/20 active:scale-[0.98]"
                >
                  <MessageCircle className="h-4 w-4" />
                  Chat With AgroTech AI
                </Link>
              </div>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}
