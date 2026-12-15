import { useEffect, useMemo, useState } from 'react'
import {
  ArrowUpRight,
  BarChart3,
  Bug,
  CalendarDays,
  CheckCircle2,
  Clock3,
  Download,
  Eye,
  FileText,
  FlaskConical,
  Leaf,
  LineChart,
  Printer,
  Search,
  Sprout,
  Wallet,
  X,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { generateFarmReport, getReports } from '../../services/reportService.js'

const FORMAT_FILTERS = ['All', 'CSV']

const REPORT_META = {
  recommendation: {
    label: 'Crop planning',
    icon: Sprout,
    iconClass: 'bg-primary/10 text-primary',
    description: 'Crop fit, soil match, water needs, and planting guidance.',
    sections: ['Recommended crop and alternatives', 'Soil and water fit', 'Season and planting guidance'],
  },
  soil: {
    label: 'Soil health',
    icon: FlaskConical,
    iconClass: 'bg-accent-2/10 text-accent-2',
    description: 'Soil readings, nutrient signals, and practical next steps.',
    sections: ['Soil health score', 'Nutrient readings', 'Improvement actions'],
  },
  disease: {
    label: 'Crop health',
    icon: Bug,
    iconClass: 'bg-danger/10 text-danger',
    description: 'Leaf diagnosis, confidence, treatment guidance, and cautions.',
    sections: ['Detected condition', 'Treatment guidance', 'Follow-up and safety notes'],
  },
  budget: {
    label: 'Farm finance',
    icon: Wallet,
    iconClass: 'bg-success/10 text-success',
    description: 'Whole-farm budget, local quotes, and savings opportunities.',
    sections: ['Budget assumptions', 'Cost breakdown', 'Remaining budget and savings tips'],
  },
  market: {
    label: 'Market intelligence',
    icon: LineChart,
    iconClass: 'bg-info/10 text-info',
    description: 'Price movement, demand signals, nearby markets, and timing.',
    sections: ['Current price signals', 'Demand and supply view', 'Sell timing and market options'],
  },
  season: {
    label: 'Season review',
    icon: CalendarDays,
    iconClass: 'bg-primary/10 text-primary',
    description: 'A joined view of your crop, weather, risk, market, and farm actions.',
    sections: ['Season performance', 'Decision Engine signals', 'Next season priorities'],
  },
}

function getReportMeta(report) {
  const title = report.title.toLowerCase()
  if (title.includes('soil')) return REPORT_META.soil
  if (title.includes('disease')) return REPORT_META.disease
  if (title.includes('budget')) return REPORT_META.budget
  if (title.includes('market')) return REPORT_META.market
  if (title.includes('season')) return REPORT_META.season
  return REPORT_META.recommendation
}

function reportDate(report) {
  if (!report?.generatedAt) return 'Date unavailable'
  const date = new Date(report.generatedAt)
  return Number.isNaN(date.getTime())
    ? 'Date unavailable'
    : date.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
}

function csvCell(value) {
  const text = String(value ?? '')
  return `"${text.replaceAll('"', '""')}"`
}

function downloadReportCsv(report) {
  const summary = report.summary || {}
  const profile = summary.profile || {}
  const history = Array.isArray(summary.seasonRecords) ? summary.seasonRecords : []
  const rows = [
    ['AgroTech AI farm report'],
    ['Report title', report.title],
    ['Generated at', report.generatedAt],
    ['Data source', report.source],
    [],
    ['Farm profile'],
    ['Field', 'Value'],
    ...Object.entries(profile),
    [],
    ['Season records'],
    ['Season', 'Crop', 'Yield', 'Revenue', 'Profit', 'Risk', 'Score', 'Logged at'],
    ...history.map((entry) => [entry.season, entry.crop, entry.yield, entry.revenue, entry.profit, entry.risk, entry.score, entry.loggedAt]),
    [],
    ['Data note', summary.dataNote || 'Contains the information saved in the farmer record when this report was generated.'],
  ]
  const content = rows.map((row) => row.map(csvCell).join(',')).join('\n')
  const blob = new Blob([`\ufeff${content}`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${report.title.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '') || 'farm-report'}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

export default function ReportsPage() {
  const { user } = useAuth()
  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')
  const [format, setFormat] = useState('All')
  const [selectedReport, setSelectedReport] = useState(null)
  const [loadingError, setLoadingError] = useState('')
  const [isGenerating, setIsGenerating] = useState(false)
  const { showToast } = useToast()

  useEffect(() => {
    let active = true
    getReports()
      .then((data) => {
        if (active) setReports(data)
      })
      .catch((error) => {
        if (active) setLoadingError(error.response?.data?.detail || error.message || 'Could not load your farm reports.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [])

  const visibleReports = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase()
    return reports.filter((report) => {
      const matchesFormat = format === 'All' || report.format === format
      const matchesQuery = !normalizedQuery || `${report.title} ${reportDate(report)} ${report.format}`.toLowerCase().includes(normalizedQuery)
      return matchesFormat && matchesQuery
    })
  }, [format, query, reports])

  const latestReport = reports[0]
  const crop = user?.currentCrop || 'Soybean'
  const season = user?.season || 'Kharif 2026'
  const location = [user?.district, user?.state].filter(Boolean).join(', ') || 'Your farm'

  const generateReport = async () => {
    setIsGenerating(true)
    try {
      const report = await generateFarmReport()
      setReports((current) => [report, ...current])
      setSelectedReport(report)
      showToast('Your farm-data report is ready to export.', 'success')
    } catch (error) {
      showToast(error.response?.data?.detail || error.message || 'Could not generate the report.', 'error')
    } finally {
      setIsGenerating(false)
    }
  }

  const exportReport = (report) => {
    downloadReportCsv(report)
    showToast(`Downloaded ${report.title} as CSV.`, 'success')
  }

  if (loading) return <PageLoader label="Gathering your farm reports…" />

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Farm Reports"
        title="Your farm story, ready to share"
        description="Review the crop, soil, health, finance, market, and season reports created from your AgroTech AI workspace."
        action={
          <button
            type="button"
            onClick={generateReport}
            disabled={isGenerating}
            className="btn-primary inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold disabled:cursor-wait disabled:opacity-70"
          >
            <FileText className="h-4 w-4" /> {isGenerating ? 'Generating…' : 'Generate farm report'}
          </button>
        }
      />

      <GlassCard className="overflow-hidden p-0">
        <div className="relative overflow-hidden bg-gradient-to-br from-primary-dark via-primary to-primary-bright px-5 py-6 text-white sm:px-7">
          <div className="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-accent/20 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 left-1/3 h-48 w-48 rounded-full bg-white/10 blur-3xl" />
          <div className="relative grid gap-6 lg:grid-cols-[1.3fr_1fr] lg:items-end">
            <div>
              <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-white/85">
                <Leaf className="h-3.5 w-3.5 text-accent" /> {season} · {location}
              </div>
              <h2 className="max-w-xl font-display text-2xl font-bold leading-tight sm:text-3xl">
                One clear view of every decision made for your farm.
              </h2>
              <p className="mt-2 max-w-2xl text-sm leading-relaxed text-white/75">
                Keep your recommendations, observations, and planning numbers together for your next farm visit, family discussion, or local advisor review.
              </p>
            </div>

            <div className="grid grid-cols-3 gap-2 sm:gap-3">
              <div className="rounded-2xl border border-white/15 bg-white/10 p-3 backdrop-blur-sm">
                <p className="text-2xl font-bold tabular-nums">{reports.length}</p>
                <p className="mt-1 text-[11px] text-white/70">Reports ready</p>
              </div>
              <div className="rounded-2xl border border-white/15 bg-white/10 p-3 backdrop-blur-sm">
                <p className="text-2xl font-bold tabular-nums">{reports.filter((report) => report.format === 'CSV').length}</p>
                <p className="mt-1 text-[11px] text-white/70">CSV exports</p>
              </div>
              <div className="rounded-2xl border border-white/15 bg-white/10 p-3 backdrop-blur-sm">
                <p className="text-2xl font-bold tabular-nums">{reports.reduce((total, report) => total + Number(report.summary?.recordCount || 0), 0)}</p>
                <p className="mt-1 text-[11px] text-white/70">Season records saved</p>
              </div>
            </div>
          </div>
        </div>

        <div className="grid gap-4 border-t border-border bg-surface/70 p-4 sm:grid-cols-3 sm:p-5">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/10 text-primary"><Sprout className="h-4.5 w-4.5" /></span>
            <div><p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Current crop</p><p className="text-sm font-bold text-ink">{crop}</p></div>
          </div>
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent/15 text-accent-strong"><BarChart3 className="h-4.5 w-4.5" /></span>
            <div><p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Latest report</p><p className="text-sm font-bold text-ink">{latestReport?.date || 'No reports yet'}</p></div>
          </div>
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-success/10 text-success"><CheckCircle2 className="h-4.5 w-4.5" /></span>
            <div><p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Farm record</p><p className="text-sm font-bold text-ink">{user?.farmArea || 'Profile connected'}</p></div>
          </div>
        </div>
      </GlassCard>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="font-display text-lg font-bold text-ink">Report library</p>
          <p className="mt-0.5 text-xs text-ink-soft">Saved snapshots of your actual farmer profile and season records.</p>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <label className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2 text-sm text-muted shadow-sm">
            <Search className="h-4 w-4" />
            <span className="sr-only">Search reports</span>
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search reports" className="w-full bg-transparent text-sm text-ink outline-none placeholder:text-muted sm:w-48" />
          </label>
          <div className="flex items-center gap-1 rounded-xl border border-border bg-surface p-1 shadow-sm" aria-label="Filter by report format">
            {FORMAT_FILTERS.map((option) => (
              <button
                key={option}
                type="button"
                onClick={() => setFormat(option)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${format === option ? 'bg-tint text-primary' : 'text-muted hover:bg-tint/60 hover:text-primary'}`}
              >
                {option}
              </button>
            ))}
          </div>
        </div>
      </div>

      {loadingError ? (
        <GlassCard className="p-8 text-center">
          <p className="font-semibold text-ink">We couldn’t load your reports</p>
          <p className="mt-2 text-sm text-ink-soft">{loadingError}</p>
        </GlassCard>
      ) : visibleReports.length ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {visibleReports.map((report) => {
            const meta = getReportMeta(report)
            const Icon = meta.icon
            return (
              <GlassCard key={report.id} className="group p-5">
                <div className="flex items-start gap-4">
                  <span className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl ${meta.iconClass}`}>
                    <Icon className="h-5 w-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-display text-sm font-bold text-ink">{report.title}</p>
                        <p className="mt-1 text-xs font-semibold text-primary">{meta.label}</p>
                      </div>
                      <span className="rounded-full bg-tint px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide text-primary">{report.format}</span>
                    </div>
                    <p className="mt-3 text-xs leading-relaxed text-ink-soft">{meta.description}</p>
                    <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px] text-muted">
                      <span className="inline-flex items-center gap-1.5"><CalendarDays className="h-3.5 w-3.5" /> {reportDate(report)}</span>
                      <span className="inline-flex items-center gap-1.5"><Clock3 className="h-3.5 w-3.5" /> {report.summary?.recordCount || 0} season records</span>
                    </div>
                  </div>
                </div>

                <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
                  <button type="button" onClick={() => setSelectedReport(report)} className="inline-flex items-center gap-1.5 rounded-lg bg-tint px-3 py-2 text-xs font-semibold text-primary hover:bg-primary/15">
                    <Eye className="h-3.5 w-3.5" /> Preview report
                  </button>
                  <div className="flex flex-wrap gap-2">
                    <button type="button" onClick={() => exportReport(report)} className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-semibold text-ink hover:border-primary/30 hover:text-primary">
                      <Download className="h-3.5 w-3.5" /> Download CSV
                    </button>
                    <button type="button" onClick={() => window.print()} className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-semibold text-muted hover:border-primary/30 hover:text-primary">
                      <Printer className="h-3.5 w-3.5" /> Print
                    </button>
                  </div>
                </div>
              </GlassCard>
            )
          })}
        </div>
      ) : (
        <GlassCard className="p-10 text-center">
          <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-tint text-primary"><Search className="h-5 w-5" /></span>
          <p className="mt-4 font-display text-base font-bold text-ink">{reports.length ? 'No matching reports' : 'No farm reports yet'}</p>
          <p className="mt-1 text-sm text-ink-soft">{reports.length ? 'Try a different title or format filter.' : 'Generate a report to save your current farmer profile and season records.'}</p>
          {reports.length ? <button type="button" onClick={() => { setQuery(''); setFormat('All') }} className="mt-4 text-sm font-semibold text-primary hover:underline">Clear filters</button> : <button type="button" onClick={generateReport} className="btn-primary mt-4 rounded-xl px-4 py-2.5 text-sm font-semibold">Generate farm report</button>}
        </GlassCard>
      )}

      {selectedReport && (
        <div className="fixed inset-0 z-[90] flex items-center justify-center bg-primary-dark/45 px-4 py-6 backdrop-blur-sm" onClick={() => setSelectedReport(null)}>
          <div role="dialog" aria-modal="true" aria-label={`${selectedReport.title} preview`} onClick={(event) => event.stopPropagation()} className="glass-strong max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-3xl p-6 shadow-pop sm:p-7">
            {(() => {
              const meta = getReportMeta(selectedReport)
              const Icon = meta.icon
              return (
                <>
                  <div className="flex items-start justify-between gap-4">
                    <div className="flex items-center gap-3">
                      <span className={`flex h-11 w-11 items-center justify-center rounded-xl ${meta.iconClass}`}><Icon className="h-5 w-5" /></span>
                      <div><p className="font-display text-lg font-bold text-ink">{selectedReport.title}</p><p className="mt-0.5 text-xs text-muted">{reportDate(selectedReport)} · {selectedReport.format}</p></div>
                    </div>
                    <button type="button" onClick={() => setSelectedReport(null)} aria-label="Close report preview" className="rounded-lg p-1.5 text-muted hover:bg-tint hover:text-primary"><X className="h-4 w-4" /></button>
                  </div>
                  <div className="mt-6 rounded-2xl bg-tint/60 p-4">
                    <div className="flex items-center justify-between gap-3"><p className="text-xs font-bold uppercase tracking-wider text-primary">Report context</p><span className="inline-flex items-center gap-1 text-xs font-semibold text-success"><CheckCircle2 className="h-3.5 w-3.5" /> Ready</span></div>
                    <p className="mt-2 text-sm leading-relaxed text-ink-soft">This snapshot contains your saved {season} {crop} profile and {selectedReport.summary?.recordCount || 0} season records from {location}. It does not add estimated market, weather, soil-test, or diagnosis data.</p>
                  </div>
                  <p className="mt-6 text-sm font-bold text-ink">Included in this report</p>
                  <div className="mt-3 space-y-2">
                    {meta.sections.map((section) => <div key={section} className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2.5 text-sm text-ink"><CheckCircle2 className="h-4 w-4 shrink-0 text-success" /> {section}</div>)}
                  </div>
                  <div className="mt-6 flex flex-wrap justify-end gap-2">
                    <button type="button" onClick={() => window.print()} className="btn-secondary inline-flex items-center gap-2 px-4 py-2.5 text-sm font-semibold"><Printer className="h-4 w-4" /> Print page</button>
                    <button type="button" onClick={() => exportReport(selectedReport)} className="btn-primary inline-flex items-center gap-2 px-4 py-2.5 text-sm font-semibold"><ArrowUpRight className="h-4 w-4" /> Download CSV</button>
                  </div>
                </>
              )
            })()}
          </div>
        </div>
      )}
    </div>
  )
}
