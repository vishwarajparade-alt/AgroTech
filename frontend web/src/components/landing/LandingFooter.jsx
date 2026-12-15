import { Wheat, Mail, Phone, MapPin } from 'lucide-react'

const Facebook = (props) => (
  <svg viewBox="0 0 24 24" fill="currentColor" {...props}>
    <path d="M13.5 21v-7.7h2.6l.4-3h-3v-1.9c0-.9.25-1.5 1.55-1.5H16.6V4.2c-.28-.04-1.25-.12-2.37-.12-2.35 0-3.96 1.43-3.96 4.06V10.3H7.6v3h2.67V21h3.23Z" />
  </svg>
)
const Twitter = (props) => (
  <svg viewBox="0 0 24 24" fill="currentColor" {...props}>
    <path d="M18.9 3H21l-6.55 7.49L22.2 21h-6.03l-4.72-6.17L5.03 21H2.9l7-8L2 3h6.17l4.27 5.64L18.9 3Zm-1.06 16.2h1.13L7.2 4.72H6l11.84 14.48Z" />
  </svg>
)
const Linkedin = (props) => (
  <svg viewBox="0 0 24 24" fill="currentColor" {...props}>
    <path d="M6.94 8.5H3.56V21h3.38V8.5ZM5.25 3a1.96 1.96 0 1 0 0 3.92 1.96 1.96 0 0 0 0-3.92ZM20.44 21h-3.37v-6.4c0-1.53-.03-3.5-2.13-3.5-2.14 0-2.47 1.67-2.47 3.39V21H9.1V8.5h3.24v1.71h.05c.45-.86 1.56-1.77 3.21-1.77 3.43 0 4.06 2.26 4.06 5.2V21Z" />
  </svg>
)

const quickLinks = [
  { label: 'Home', href: '#top' },
  { label: 'How It Works', href: '#how-it-works' },
  { label: 'AI Modules', href: '#modules' },
]
const services = [
  { label: 'Crop Recommendation', href: '/crop-recommendation' },
  { label: 'Disease Detection', href: '/dashboard/disease-detection' },
  { label: 'Market Analysis', href: '/dashboard/market-analysis' },
  { label: 'Government Schemes', href: '/dashboard/schemes' },
]

export default function LandingFooter() {
  return (
    <footer className="relative border-t border-[var(--app-border)] bg-soil/50 pt-16">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 gap-10 sm:grid-cols-2 lg:grid-cols-4">
          <div className="lg:col-span-1">
            <a href="#top" className="flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest shadow-glow">
                <Wheat className="h-5 w-5 text-white" strokeWidth={2.2} />
              </span>
              <span className="font-display text-lg font-bold text-ink">
                AgroTech <span className="gradient-text">AI</span>
              </span>
            </a>
            <p className="mt-4 max-w-xs text-sm leading-relaxed text-ink-soft">
              The AI operating system for modern farming — one workspace for every
              decision, from soil to sale.
            </p>
            <div className="mt-5 flex gap-3">
              {[Facebook, Twitter, Linkedin].map((Icon, i) => (
                <a
                  key={i}
                  href="#"
                  className="flex h-9 w-9 items-center justify-center rounded-full border border-[var(--app-border)] text-ink-soft transition-colors hover:border-emerald hover:text-agri"
                >
                  <Icon className="h-4 w-4" />
                </a>
              ))}
            </div>
          </div>

          <div>
            <h4 className="font-display text-sm font-bold text-ink">Quick Links</h4>
            <ul className="mt-4 space-y-3">
              {quickLinks.map((l) => (
                <li key={l.label}>
                  <a href={l.href} className="text-sm text-ink-soft transition-colors hover:text-agri">
                    {l.label}
                  </a>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h4 className="font-display text-sm font-bold text-ink">AI Services</h4>
            <ul className="mt-4 space-y-3">
              {services.map((l) => (
                <li key={l.label}>
                  <a href={l.href} className="text-sm text-ink-soft transition-colors hover:text-agri">
                    {l.label}
                  </a>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h4 className="font-display text-sm font-bold text-ink">Contact</h4>
            <ul className="mt-4 space-y-3 text-sm text-ink-soft">
              <li className="flex items-center gap-2.5">
                <Mail className="h-4 w-4 text-agri" />
                hello@agrotech.ai
              </li>
              <li className="flex items-center gap-2.5">
                <Phone className="h-4 w-4 text-agri" />
                +91 98765 43210
              </li>
              <li className="flex items-start gap-2.5">
                <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-agri" />
                AgriTech Park, Pune, Maharashtra, India
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-14 flex flex-col items-center justify-between gap-4 border-t border-[var(--app-border)] py-6 text-xs text-ink-soft sm:flex-row">
          <p>© {new Date().getFullYear()} AgroTech AI. All rights reserved.</p>
          <div className="flex gap-6">
            <a href="#" className="hover:text-agri">Privacy Policy</a>
            <a href="#" className="hover:text-agri">Terms of Service</a>
          </div>
        </div>
      </div>
    </footer>
  )
}
