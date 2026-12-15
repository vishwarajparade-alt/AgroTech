import { useEffect, useState } from 'react'
import { Landmark, FileText, ExternalLink, X, CheckCircle2 } from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { EmptyState } from '../../components/shared/EmptyState.jsx'
import { getSchemes } from '../../services/schemeService.js'
import { useAuth } from '../../context/AuthContext.jsx'

const FILTERS = ['All', 'Loans', 'Insurance', 'Subsidies', 'Equipment', 'Irrigation', 'Solar', 'Pension', 'Market Access', 'Soil Health', 'Horticulture', 'Climate Resilience']

const STATUS_TONE = {
  Eligible: 'bg-emerald/15 text-agri',
  Apply: 'bg-sky/12 text-info',
  'Not Eligible': 'bg-danger/12 text-danger',
  'Check eligibility': 'bg-amber-100 text-amber-800',
  'Check state window': 'bg-amber-100 text-amber-800',
  'Contact local agriculture office': 'bg-sky/12 text-info',
  'Check state horticulture mission': 'bg-sky/12 text-info',
  'Check current i-Khedut window': 'bg-amber-100 text-amber-800',
  'Maharashtra project villages only': 'bg-blue-50 text-blue-700',
  'Open to participating mandis': 'bg-sky/12 text-info',
  Paused: 'bg-amber-100 text-amber-800',
}

export default function GovernmentSchemesPage() {
  const { user } = useAuth()
  const [schemes, setSchemes] = useState([])
  const [filter, setFilter] = useState('All')
  const [selectedScheme, setSelectedScheme] = useState(null)

  useEffect(() => {
    getSchemes().then(setSchemes)
  }, [])

  if (!schemes.length) return <PageLoader label="Matching schemes to your profile…" />

  const farmerState = user?.state?.trim() || ''
  const stateDirectoryUrl = farmerState ? `https://www.myscheme.gov.in/search/state/${encodeURIComponent(farmerState)}` : 'https://www.myscheme.gov.in/search/state'
  const matchedSchemes = schemes.filter((scheme) => scheme.scope === 'Central' || (farmerState && Array.isArray(scheme.eligibleStates) && scheme.eligibleStates.some((state) => state.toLowerCase() === farmerState.toLowerCase())))
  const filtered = filter === 'All' ? matchedSchemes : matchedSchemes.filter((s) => s.category === filter)

  return (
    <div>
      <SectionHeader
        eyebrow="Government Scheme Recommendation"
        title="Subsidies and schemes matched to you"
        description={farmerState ? `Central programs plus schemes listed for ${farmerState}. Open any scheme to see what it covers, who can apply, documents, and the official application route.` : 'Select your state in your farmer profile to see matching state schemes.'}
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald/15 bg-emerald/5 px-4 py-3">
        <div><p className="text-xs font-bold text-ink">Showing schemes for {farmerState || 'your profile state'}</p><p className="mt-0.5 text-[11px] text-ink-soft">National schemes are available across India; state schemes appear only for eligible states. This is a featured farmer-scheme list; use the state directory for the wider live catalog.</p></div>
        <a href={stateDirectoryUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-xs font-semibold text-agri underline">Browse all schemes for {farmerState || 'a state'} <ExternalLink className="h-3.5 w-3.5" /></a>
      </div>

      <div className="flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button
            key={f}
            onClick={() => setFilter(f)}
            className={`rounded-full px-3.5 py-2 text-xs font-semibold transition-colors ${
              filter === f ? 'bg-gradient-to-r from-emerald to-forest text-white shadow-glow' : 'glass text-ink-soft hover:text-agri'
            }`}
          >
            {f}
          </button>
        ))}
      </div>

      {filtered.length === 0 ? (
        <div className="mt-6">
          <EmptyState title="No schemes in this category" description="Try a different filter above." icon={Landmark} />
        </div>
      ) : (
        <div className="mt-6 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.map((s) => (
            <GlassCard key={s.id} className="p-6">
              <div className="flex items-start justify-between">
                <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-wheat to-earth shadow-glow">
                  <Landmark className="h-5 w-5 text-white" />
                </span>
                <span className={`rounded-full px-2.5 py-1 text-[10px] font-bold ${STATUS_TONE[s.status]}`}>{s.status}</span>
              </div>
              <button type="button" onClick={() => setSelectedScheme(s)} className="mt-3 block text-left font-display text-sm font-bold text-ink hover:text-agri">{s.name}<span className="ml-1 text-[10px] font-semibold text-agri">View details</span></button>
              <p className="mt-1 text-xs text-ink-soft">{s.eligibility}</p>
              <p className="mt-3 rounded-lg bg-emerald/8 px-3 py-2 text-xs font-semibold text-agri">{s.benefit}</p>
              <div className="mt-3">
                <p className="text-[10px] font-bold uppercase tracking-wide text-ink-soft">Required Documents</p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {s.documents.map((d) => (
                    <span key={d} className="flex items-center gap-1 rounded-full bg-ink/5 px-2 py-1 text-[10px] text-ink-soft">
                      <FileText className="h-3 w-3" /> {d}
                    </span>
                  ))}
                </div>
              </div>
              <div className="mt-4 flex items-center justify-between">
                <span className="text-[11px] font-medium text-ink-soft">{s.deadline}</span>
                <button type="button" onClick={() => setSelectedScheme(s)} className="inline-flex items-center gap-1.5 text-xs font-semibold text-agri hover:underline">
                  Documents & registration <ExternalLink className="h-3 w-3" />
                </button>
              </div>
            </GlassCard>
          ))}
        </div>
      )}

      {selectedScheme && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/55 p-4" onClick={() => setSelectedScheme(null)}>
          <section role="dialog" aria-modal="true" aria-labelledby="scheme-detail-title" onClick={(event) => event.stopPropagation()} className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-[var(--app-border)] bg-white p-5 shadow-2xl sm:p-7">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-agri">{selectedScheme.scope === 'Central' ? 'Central scheme' : `State scheme · ${selectedScheme.eligibleStates.join(', ')}`} · {selectedScheme.status}</p>
                <h2 id="scheme-detail-title" className="mt-1 font-display text-xl font-bold text-ink">{selectedScheme.name}</h2>
              </div>
              <button type="button" aria-label="Close scheme details" onClick={() => setSelectedScheme(null)} className="rounded-lg p-2 text-ink-soft hover:bg-[var(--app-bg)] hover:text-ink"><X className="h-5 w-5" /></button>
            </div>

            <div className="mt-5 space-y-4">
              <div className="rounded-xl bg-emerald/8 p-3">
                <p className="text-[10px] font-bold uppercase tracking-wide text-ink-soft">Benefit</p>
                <p className="mt-1 text-sm font-semibold text-agri">{selectedScheme.benefit}</p><p className="mt-2 text-xs leading-relaxed text-ink-soft">{selectedScheme.benefitExplanation || selectedScheme.benefit}</p>
              </div>
              <div>
                <p className="text-xs font-bold text-ink">Eligible state / coverage</p>
                <p className="mt-1 text-sm text-ink-soft">{Array.isArray(selectedScheme.eligibleStates) ? selectedScheme.eligibleStates.join(', ') : selectedScheme.eligibleStates || 'Confirm eligible states on the official scheme portal.'}</p>
              </div>
              <div>
                <p className="text-xs font-bold text-ink">Who can apply</p>
                <p className="mt-1 text-sm text-ink-soft">{selectedScheme.eligibilityExplanation || selectedScheme.eligibility}</p>
              </div>
              <div>
                <p className="text-xs font-bold text-ink">Documents to prepare</p>
                <ul className="mt-2 space-y-2">
                  {selectedScheme.documents.map((document) => (
                    <li key={document} className="flex items-start gap-2 text-sm text-ink"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-agri" />{document}</li>
                  ))}
                </ul>
                <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-xs leading-relaxed text-amber-800">{selectedScheme.documentsNote || 'The final document checklist is set by the official scheme portal.'}</p>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--app-border)] pt-4">
                <span className="text-xs font-medium text-ink-soft">Application window: {selectedScheme.deadline}</span>
                <a href={selectedScheme.registrationUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2.5 text-sm font-bold text-white shadow-glow hover:opacity-90">
                  {selectedScheme.registrationLabel || 'Open official registration'} <ExternalLink className="h-4 w-4" />
                </a>
              </div>
              <p className="text-[10px] leading-relaxed text-ink-soft">You will continue on the official government or scheme portal. Eligibility, availability, deadlines, and required documents can change; verify them before submitting an application.</p>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
