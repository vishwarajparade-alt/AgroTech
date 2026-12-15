import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { CloudSun, Sprout, Wheat } from 'lucide-react'

export default function AuthLayout({ title, subtitle, children }) {
  return (
    <div className="auth-login-page grid min-h-screen grid-cols-1 bg-app lg:grid-cols-2">
      {/* Authentication form on the left - remains unchanged */}
      <div className="flex flex-col justify-center px-6 py-12 sm:px-12 lg:px-20">
        <Link to="/" className="mb-10 flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest shadow-glow">
            <Wheat className="h-5 w-5 text-white" strokeWidth={2.2} />
          </span>
          <span className="font-display text-lg font-bold text-ink">AgroTech <span className="gradient-text">AI</span></span>
        </Link>

        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
          className="mx-auto w-full max-w-sm"
        >
          <h1 className="font-display text-2xl font-bold text-ink sm:text-3xl">{title}</h1>
          {subtitle && <p className="mt-2 text-sm text-ink-soft">{subtitle}</p>}
          <div className="mt-8">{children}</div>
        </motion.div>
      </div>

      {/* Modern farming images on the right side - vertical layout */}
      <aside className="relative hidden overflow-hidden border-l border-[var(--app-border)] lg:flex lg:flex-col lg:justify-center lg:p-8 xl:p-12">
        {/* Subtle ambient glow background */}
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-emerald/5 via-transparent to-forest/5" />

        {/* Decorative geometric elements */}
        <div className="pointer-events-none absolute top-12 right-8 w-72 h-72 rounded-full bg-emerald/10 blur-3xl" />
        <div className="pointer-events-none absolute bottom-16 left-8 w-96 h-96 rounded-full bg-forest/10 blur-3xl" />

        <div className="relative mx-auto w-full max-w-lg">
          {/* Header section with subtle animation */}
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
            className="mb-10 text-center"
          >
            <span className="inline-flex items-center gap-2 rounded-full border border-emerald/20 bg-emerald/8 px-4 py-2 text-[12px] font-bold uppercase tracking-wider text-agri">
              <Sprout className="h-4 w-4" />
              Modern farm intelligence
            </span>
            <h2 className="mt-4 font-display text-2xl font-extrabold leading-tight text-ink xl:text-3xl">
              Real field data. Better farm decisions.
            </h2>
            <p className="mt-3 max-w-lg mx-auto text-sm leading-relaxed text-ink-soft">
              From protected cultivation to weather-aware crop care, AgroTech AI brings practical information together.
            </p>
          </motion.div>

          {/* Vertical image cards container */}
          <div className="space-y-6">
            {/* First Image: Modern Greenhouse Farming */}
            <motion.figure
              initial={{ opacity: 0, y: 30, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              transition={{ duration: 0.7, delay: 0.2, ease: [0.22, 1, 0.36, 1] }}
              whileHover={{ y: -6 }}
              className="auth-farm-image-card group"
              style={{ animation: 'gentle-float 6s ease-in-out infinite' }}
            >
              <div className="relative overflow-hidden rounded-2xl bg-[var(--app-surface)] shadow-card border border-[var(--app-border)] transition-all duration-500 group-hover:shadow-pop group-hover:border-emerald/30">
                <img
                  src="/images/login/modern-greenhouse-farming.png"
                  alt="Modern greenhouse with healthy crops, irrigation pipes, and natural light"
                  className="w-full h-auto object-cover transition-transform duration-700 group-hover:scale-[1.02]"
                  loading="eager"
                />
                <div className="absolute inset-0 bg-gradient-to-t from-black/30 via-transparent to-transparent pointer-events-none" />
                <figcaption className="absolute bottom-0 left-0 right-0 p-5">
                  <div className="flex items-center gap-3">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white/95 backdrop-blur-sm text-emerald shadow-sm">
                      <Sprout className="h-5 w-5" strokeWidth={2} />
                    </span>
                    <div>
                      <strong className="block text-white text-sm font-semibold">Protected cultivation</strong>
                      <small className="block text-white/80 text-[11px] leading-tight">Plan crops with controlled growing conditions</small>
                    </div>
                  </div>
                </figcaption>
              </div>
            </motion.figure>

            {/* Second Image: Smart Weather Station */}
            <motion.figure
              initial={{ opacity: 0, y: 30, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              transition={{ duration: 0.7, delay: 0.35, ease: [0.22, 1, 0.36, 1] }}
              whileHover={{ y: -6 }}
              className="auth-farm-image-card group"
              style={{ animation: 'gentle-float 6s ease-in-out 1.2s infinite' }}
            >
              <div className="relative overflow-hidden rounded-2xl bg-[var(--app-surface)] shadow-card border border-[var(--app-border)] transition-all duration-500 group-hover:shadow-pop group-hover:border-emerald/30">
                <img
                  src="/images/login/smart-weather-station.png"
                  alt="Smart weather monitoring station installed in a real agricultural field"
                  className="w-full h-auto object-cover transition-transform duration-700 group-hover:scale-[1.02]"
                  loading="eager"
                />
                <div className="absolute inset-0 bg-gradient-to-t from-black/30 via-transparent to-transparent pointer-events-none" />
                <figcaption className="absolute bottom-0 left-0 right-0 p-5">
                  <div className="flex items-center gap-3">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white/95 backdrop-blur-sm text-sky shadow-sm">
                      <CloudSun className="h-5 w-5" strokeWidth={2} />
                    </span>
                    <div>
                      <strong className="block text-white text-sm font-semibold">Field weather monitoring</strong>
                      <small className="block text-white/80 text-[11px] leading-tight">Use local conditions for timely farm decisions</small>
                    </div>
                  </div>
                </figcaption>
              </div>
            </motion.figure>
          </div>
        </div>
      </aside>
    </div>
  )
}