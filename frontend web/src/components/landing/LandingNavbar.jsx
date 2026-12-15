import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { Sprout, Menu, X, Moon, Sun } from 'lucide-react'
import { useTheme } from '../../context/ThemeContext.jsx'

const links = [
  { label: 'Home', href: '#top' },
  { label: 'Features', href: '#modules' },
  { label: 'AI Decision Engine', href: '#decision-engine' },
  { label: 'How It Works', href: '#how-it-works' },
  { label: 'About', href: '#stats' },
]

export default function LandingNavbar() {
  const [scrolled, setScrolled] = useState(false)
  const [open, setOpen] = useState(false)
  const { theme, toggleTheme } = useTheme()
  const ThemeIcon = theme === 'dark' ? Sun : Moon

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12)

    onScroll()
    window.addEventListener('scroll', onScroll)

    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  return (
    <header
      id="top"
      className={`fixed inset-x-0 top-0 z-50 transition-all duration-300 ${
        scrolled ? 'py-2' : 'py-4'
      }`}
    >
      <div
        className={`glass flex items-center justify-between rounded-2xl px-4 py-3 shadow-card transition-all duration-300 sm:px-6 ${
          scrolled ? 'shadow-glow' : ''
        }`}
      >
        {/* AgroTech AI Logo */}
        <Link to="/" className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest shadow-glow">
            <Sprout
              className="h-5 w-5 text-white"
              strokeWidth={2.2}
            />
          </span>

          <span className="font-display text-base font-bold text-ink">
            AgroTech <span className="gradient-text">AI</span>
          </span>
        </Link>

        {/* Desktop Navigation */}
        <nav className="hidden items-center gap-8 lg:flex">
          {links.map((l) => (
            <a
              key={l.label}
              href={l.href}
              className="text-sm font-medium text-ink-soft transition-colors hover:text-agri"
            >
              {l.label}
            </a>
          ))}
        </nav>

        {/* Desktop Buttons */}
        <div className="hidden items-center gap-3 lg:flex">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            className="flex h-10 w-10 items-center justify-center rounded-xl border border-border bg-surface text-muted hover:bg-tint hover:text-primary"
          >
            <ThemeIcon className="h-4 w-4" />
          </button>

          <Link
            to="/login"
            className="text-sm font-semibold text-ink-soft transition-colors hover:text-agri"
          >
            Login
          </Link>

          <Link
            to="/register"
            className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow transition-colors btn-primary"
          >
            Get Started
          </Link>
        </div>

        {/* Mobile Menu Button */}
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          className="mr-2 inline-flex h-10 w-10 items-center justify-center rounded-full border border-border bg-surface text-muted lg:hidden"
        >
          <ThemeIcon className="h-4 w-4" />
        </button>

        <button
          onClick={() => setOpen((o) => !o)}
          aria-label="Toggle menu"
          className="flex h-9 w-9 items-center justify-center rounded-full text-ink lg:hidden"
        >
          {open ? (
            <X className="h-5 w-5" />
          ) : (
            <Menu className="h-5 w-5" />
          )}
        </button>
      </div>

      {/* Mobile Navigation */}
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.3, ease: 'easeInOut' }}
            className="mt-2 overflow-hidden rounded-2xl"
          >
            <div className="glass flex flex-col gap-1 rounded-2xl p-4 shadow-card">
              {links.map((l) => (
                <a
                  key={l.label}
                  href={l.href}
                  onClick={() => setOpen(false)}
                  className="rounded-lg px-3 py-2.5 text-sm font-medium text-ink-soft hover:bg-emerald/10 hover:text-agri"
                >
                  {l.label}
                </a>
              ))}

              <div className="mt-2 flex gap-2">
                <Link
                  to="/login"
                  onClick={() => setOpen(false)}
                  className="flex-1 rounded-xl border border-[var(--app-border)] px-4 py-2.5 text-center text-sm font-semibold text-ink"
                >
                  Login
                </Link>

                <Link
                  to="/register"
                  onClick={() => setOpen(false)}
                  className="flex-1 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2.5 text-center text-sm font-semibold text-white shadow-glow btn-primary"
                >
                  Get Started
                </Link>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  )
}
