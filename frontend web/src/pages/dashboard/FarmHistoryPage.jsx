import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowUpRight,
  BarChart3,
  CalendarDays,
  CheckCircle2,
  ChevronRight,
  Eye,
  History,
  Lock,
  MapPin,
  Plus,
  Search,
  Sprout,
  Target,
  TrendingUp,
  Wallet,
  X,
} from 'lucide-react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { addFarmHistory, getFarmHistory } from '../../services/farmerService.js'

const toAmount = (value) => Number(String(value || '').replace(/[₹,]/g, '')) || 0

const riskStyles = {
  Low: 'bg-success/10 text-success',
  Medium: 'bg-warning/15 text-accent-strong',
  High: 'bg-danger/10 text-danger',
}

function formatAmount(value) {
  const amount = Number(value) || 0
  return amount < 0
    ? `−₹${Math.abs(amount).toLocaleString('en-IN')}`
    : `₹${amount.toLocaleString('en-IN')}`
}

function getErrorMessage(error) {
  const detail = error.response?.data?.detail
  if (Array.isArray(detail)) return detail.map((item) => item.msg).join('. ')
  return detail || error.message || 'Something went wrong. Please try again.'
}

const formField = 'w-full rounded-xl border border-border bg-surface px-3 py-2.5 text-sm text-ink outline-none placeholder:text-muted focus:border-primary'

function getScoreMessage(score) {
  if (score >= 85) return 'Excellent season'
  if (score >= 75) return 'Steady season'
  return 'Needs attention'
}

export default function FarmHistoryPage() {
  const { user } = useAuth()
  const { isDailyUse, setAppMode } = useAppMode()
  const [history, setHistory] = useState([])
  const [loading, setLoading] = useState(true)
  const [historyError, setHistoryError] = useState('')
  const [sessionExpired, setSessionExpired] = useState(false)
  const [retryCount, setRetryCount] = useState(0)
  const [query, setQuery] = useState('')
  const [cropFilter, setCropFilter] = useState('All crops')
  const [selectedSeason, setSelectedSeason] = useState(null)
  const [isAddOpen, setIsAddOpen] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [saveSessionExpired, setSaveSessionExpired] = useState(false)
  const [draft, setDraft] = useState({ season: '', crop: user?.currentCrop || '', yield: '', revenue: '', profit: '', risk: 'Low', score: '' })
  const { showToast } = useToast()

  useEffect(() => {
    if (isDailyUse) {
      setHistory([])
      setLoading(false)
      return
    }
    let active = true
    setLoading(true)
    setHistoryError('')
    setSessionExpired(false)
    getFarmHistory()
      .then((data) => {
        if (active) setHistory(Array.isArray(data) ? data : [])
      })
      .catch((error) => {
        if (active) {
          setHistory([])
          setHistoryError(getErrorMessage(error))
          setSessionExpired(error.response?.status === 401)
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => { active = false }
  }, [isDailyUse, retryCount])

  const openAddForm = () => {
    setSaveError('')
    setSaveSessionExpired(false)
    setDraft({ season: '', crop: user?.currentCrop || '', yield: '', revenue: '', profit: '', risk: 'Low', score: '' })
    setIsAddOpen(true)
  }

  const saveSeason = async (event) => {
    event.preventDefault()
    setIsSaving(true)
    setSaveError('')
    setSaveSessionExpired(false)
    try {
      const record = await addFarmHistory({
        ...draft,
        revenue: Number(draft.revenue),
        profit: Number(draft.profit),
        score: Number(draft.score),
      })
      setHistory((current) => [record, ...current])
      setIsAddOpen(false)
      showToast(`${record.season} ${record.crop} history saved.`, 'success')
    } catch (error) {
      setSaveError(getErrorMessage(error))
      setSaveSessionExpired(error.response?.status === 401)
    } finally {
      setIsSaving(false)
    }
  }

  const updateDraft = (key) => (event) => setDraft((current) => ({ ...current, [key]: event.target.value }))

  const cropOptions = useMemo(
    () => ['All crops', ...new Set(history.map((entry) => entry.crop).filter(Boolean))],
    [history],
  )

  const visibleHistory = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase()
    return history.filter((entry) => {
      const matchesCrop = cropFilter === 'All crops' || entry.crop === cropFilter
      const matchesQuery = !normalizedQuery || `${entry.season} ${entry.crop} ${entry.risk}`.toLowerCase().includes(normalizedQuery)
      return matchesCrop && matchesQuery
    })
  }, [cropFilter, history, query])

  const chartData = useMemo(
    () => [...history].reverse().map((entry) => ({
      season: entry.season,
      score: entry.score,
      profit: toAmount(entry.profit),
    })),
    [history],
  )

  const latest = history[0]
  const bestSeason = history.reduce((best, entry) => (!best || entry.score > best.score ? entry : best), null)
  const totalProfit = history.reduce((total, entry) => total + toAmount(entry.profit), 0)
  const averageScore = history.length
    ? Math.round(history.reduce((total, entry) => total + Number(entry.score || 0), 0) / history.length)
    : 0
  const location = [user?.district, user?.state].filter(Boolean).join(', ') || 'Your farm'

  if (loading) return <PageLoader label="Gathering your farm history…" />

  if (isDailyUse) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="My Farm · Private Season History"
          title="Your season records"
          description="Historical yield, profit, and season logs are restricted to My Farm mode."
        />
        <GlassCard className="p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-amber-500/15 text-amber-700 dark:text-amber-300">
                <Lock className="h-5 w-5" />
              </div>
              <div>
                <h2 className="font-display text-base font-bold text-ink">Restricted in Daily Use Mode</h2>
                <p className="mt-1 text-sm text-ink-soft">
                  Daily Use mode never exposes your private past yields, revenue, or profit records. Switch to My Farm mode to inspect your farm history.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setAppMode('my_farm')}
              className="rounded-xl bg-gradient-to-r from-forest to-emerald px-4 py-2.5 text-xs font-bold text-white shadow-sm"
            >
              Switch to My Farm
            </button>
          </div>
        </GlassCard>
      </div>
    )
  }

  const addHistoryButton = (
    <button type="button" onClick={openAddForm} className="btn-primary inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold">
      <Plus className="h-4 w-4" /> Record a season
    </button>
  )

  if (historyError) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Farm History"
          title="Your season records"
          description="Connect to your farmer account to load and update its saved season history."
        />
        <GlassCard className="flex flex-col items-start gap-4 p-6 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="font-semibold text-ink">We couldn't load your farm history</p>
            <p className="mt-1 text-sm text-ink-soft">{historyError}</p>
          </div>
          {sessionExpired ? (
            <Link to="/login" state={{ from: { pathname: '/history' } }} className="btn-primary rounded-xl px-4 py-2.5 text-sm font-semibold">
              Log in again
            </Link>
          ) : (
            <button type="button" onClick={() => setRetryCount((count) => count + 1)} className="btn-primary rounded-xl px-4 py-2.5 text-sm font-semibold">Try again</button>
          )}
        </GlassCard>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Farm History"
        title="Every season, decision, and outcome"
        description="See what worked, track your farm's progress, and carry the right lessons into the next crop cycle."
        action={addHistoryButton}
      />

      <GlassCard className="overflow-hidden p-0">
        <div className="relative overflow-hidden bg-gradient-to-br from-primary-dark via-primary to-primary-bright px-5 py-6 text-white sm:px-7">
          <div className="pointer-events-none absolute -right-12 -top-20 h-56 w-56 rounded-full bg-accent/20 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 left-1/3 h-48 w-48 rounded-full bg-white/10 blur-3xl" />
          <div className="relative grid gap-7 lg:grid-cols-[1.2fr_1fr] lg:items-end">
            <div>
              <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-white/85">
                <MapPin className="h-3.5 w-3.5 text-accent" /> {location}
              </div>
              <h2 className="max-w-xl font-display text-2xl font-bold leading-tight sm:text-3xl">
                Your farm is learning with every season.
              </h2>
              <p className="mt-2 max-w-2xl text-sm leading-relaxed text-white/75">
                Compare crop performance, understand the numbers behind each result, and make your next season more intentional.
              </p>
              <div className="mt-5 flex flex-wrap items-center gap-2 text-xs font-semibold text-white/85">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1.5"><Sprout className="h-3.5 w-3.5 text-accent" /> {user?.currentCrop || latest?.crop || 'Current crop'}</span>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1.5"><CalendarDays className="h-3.5 w-3.5 text-accent" /> {user?.season || 'Season overview'}</span>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-2">
              <div className="rounded-2xl border border-white/15 bg-white/10 p-3 backdrop-blur-sm">
                <p className="text-2xl font-bold tabular-nums">{history.length}</p>
                <p className="mt-1 text-[11px] text-white/70">Seasons logged</p>
              </div>
              <div className="rounded-2xl border border-white/15 bg-white/10 p-3 backdrop-blur-sm">
                <p className="text-2xl font-bold tabular-nums">{averageScore}</p>
                <p className="mt-1 text-[11px] text-white/70">Average score</p>
              </div>
              <div className="rounded-2xl border border-white/15 bg-white/10 p-3 backdrop-blur-sm">
                <p className="text-2xl font-bold tabular-nums">{formatAmount(totalProfit)}</p>
                <p className="mt-1 text-[11px] text-white/70">Total profit</p>
              </div>
              <div className="rounded-2xl border border-white/15 bg-white/10 p-3 backdrop-blur-sm">
                <p className="truncate text-lg font-bold">{bestSeason?.crop || '—'}</p>
                <p className="mt-1 text-[11px] text-white/70">Best score: {bestSeason?.score ?? '—'}</p>
              </div>
            </div>
          </div>
        </div>

        <div className="grid gap-4 border-t border-border bg-surface/70 p-4 sm:grid-cols-3 sm:p-5">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/10 text-primary"><TrendingUp className="h-4 w-4" /></span>
            <div><p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Latest result</p><p className="text-sm font-bold text-ink">{latest?.season || '—'} · {latest?.score ?? '—'}/100</p></div>
          </div>
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent/15 text-accent-strong"><Wallet className="h-4 w-4" /></span>
            <div><p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Latest profit</p><p className={`text-sm font-bold ${toAmount(latest?.profit) < 0 ? 'text-danger' : 'text-ink'}`}>{latest?.profit || '—'}</p></div>
          </div>
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-success/10 text-success"><CheckCircle2 className="h-4 w-4" /></span>
            <div><p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Best outcome</p><p className="text-sm font-bold text-ink">{bestSeason?.season || '—'} · {getScoreMessage(bestSeason?.score || 0)}</p></div>
          </div>
        </div>
      </GlassCard>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <GlassCard className="p-5">
          <div className="mb-4 flex items-start justify-between gap-4">
            <div>
              <p className="font-display text-sm font-bold text-ink">Crop success score</p>
              <p className="mt-1 text-xs text-ink-soft">How each season performed across the farm.</p>
            </div>
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary/10 text-primary"><Target className="h-4 w-4" /></span>
          </div>
          <ResponsiveContainer width="100%" height={245}>
            <LineChart data={chartData} margin={{ top: 8, right: 4, left: -18, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--app-border)" />
              <XAxis dataKey="season" tick={{ fontSize: 10, fill: 'var(--app-muted)' }} axisLine={false} tickLine={false} />
              <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: 'var(--app-muted)' }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={{ borderRadius: 12, border: '1px solid var(--app-border)', backgroundColor: 'var(--app-surface)', color: 'var(--app-text)', fontSize: 12 }} />
              <Line type="monotone" dataKey="score" name="Score" stroke="var(--app-primary-bright)" strokeWidth={3} dot={{ r: 4, fill: 'var(--app-primary-bright)', strokeWidth: 0 }} activeDot={{ r: 6 }} />
            </LineChart>
          </ResponsiveContainer>
        </GlassCard>

        <GlassCard className="p-5">
          <div className="mb-4 flex items-start justify-between gap-4">
            <div>
              <p className="font-display text-sm font-bold text-ink">Profit trend</p>
              <p className="mt-1 text-xs text-ink-soft">The return recorded from each crop cycle.</p>
            </div>
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent/15 text-accent-strong"><BarChart3 className="h-4 w-4" /></span>
          </div>
          <ResponsiveContainer width="100%" height={245}>
            <LineChart data={chartData} margin={{ top: 8, right: 4, left: -8, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--app-border)" />
              <XAxis dataKey="season" tick={{ fontSize: 10, fill: 'var(--app-muted)' }} axisLine={false} tickLine={false} />
              <YAxis tickFormatter={(value) => `${value < 0 ? '−' : ''}₹${Math.round(Math.abs(value) / 1000)}k`} tick={{ fontSize: 11, fill: 'var(--app-muted)' }} axisLine={false} tickLine={false} />
              <Tooltip formatter={(value) => [formatAmount(Number(value)), 'Profit']} contentStyle={{ borderRadius: 12, border: '1px solid var(--app-border)', backgroundColor: 'var(--app-surface)', color: 'var(--app-text)', fontSize: 12 }} />
              <Line type="monotone" dataKey="profit" name="Profit" stroke="var(--app-accent-2)" strokeWidth={3} dot={{ r: 4, fill: 'var(--app-accent-2)', strokeWidth: 0 }} activeDot={{ r: 6 }} />
            </LineChart>
          </ResponsiveContainer>
        </GlassCard>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="font-display text-lg font-bold text-ink">Season-by-season record</p>
          <p className="mt-0.5 text-xs text-ink-soft">Use your past results to guide the next farm decision.</p>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <label className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2 text-sm text-muted shadow-sm">
            <Search className="h-4 w-4" />
            <span className="sr-only">Search farm history</span>
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search seasons or crops" className="w-full bg-transparent text-sm text-ink outline-none placeholder:text-muted sm:w-48" />
          </label>
          <select value={cropFilter} onChange={(event) => setCropFilter(event.target.value)} className="rounded-xl border border-border bg-surface px-3 py-2 text-sm font-semibold text-ink shadow-sm outline-none focus:border-primary">
            {cropOptions.map((option) => <option key={option}>{option}</option>)}
          </select>
        </div>
      </div>

      <GlassCard className="overflow-hidden p-0">
        {visibleHistory.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-sm">
              <thead>
                <tr className="border-b border-border bg-tint/45 text-left text-[11px] uppercase tracking-wide text-muted">
                  <th className="px-5 py-3 font-semibold">Season</th>
                  <th className="px-5 py-3 font-semibold">Crop</th>
                  <th className="px-5 py-3 font-semibold">Yield</th>
                  <th className="px-5 py-3 font-semibold">Revenue</th>
                  <th className="px-5 py-3 font-semibold">Profit</th>
                  <th className="px-5 py-3 font-semibold">Risk</th>
                  <th className="px-5 py-3 font-semibold">Score</th>
                  <th className="px-5 py-3 text-right font-semibold">View</th>
                </tr>
              </thead>
              <tbody>
                {visibleHistory.map((entry, index) => (
                  <tr key={entry.id || `${entry.season}-${entry.crop}-${index}`} className="border-b border-border last:border-0 hover:bg-tint/35">
                    <td className="px-5 py-4">
                      <div className="flex items-center gap-2.5">
                        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-primary"><History className="h-4 w-4" /></span>
                        <div><p className="font-semibold text-ink">{entry.season}</p>{index === 0 && visibleHistory[0] === history[0] ? <span className="text-[10px] font-semibold text-primary">Latest season</span> : null}</div>
                      </div>
                    </td>
                    <td className="px-5 py-4 font-medium text-ink-soft">{entry.crop}</td>
                    <td className="px-5 py-4 text-ink-soft">{entry.yield}</td>
                    <td className="px-5 py-4 text-ink-soft">{entry.revenue}</td>
                    <td className={`px-5 py-4 font-semibold ${toAmount(entry.profit) < 0 ? 'text-danger' : 'text-success'}`}>{entry.profit}</td>
                    <td className="px-5 py-4"><span className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${riskStyles[entry.risk] || 'bg-tint text-muted'}`}>{entry.risk}</span></td>
                    <td className="px-5 py-4"><div className="flex items-center gap-2"><span className="w-7 font-bold tabular-nums text-ink">{entry.score}</span><span className="h-1.5 w-16 overflow-hidden rounded-full bg-tint"><span className="block h-full rounded-full bg-gradient-to-r from-primary to-primary-bright" style={{ width: `${Math.min(Number(entry.score) || 0, 100)}%` }} /></span></div></td>
                    <td className="px-5 py-4 text-right"><button type="button" onClick={() => setSelectedSeason(entry)} className="inline-flex items-center gap-1.5 rounded-lg bg-tint px-3 py-2 text-xs font-semibold text-primary hover:bg-primary/15"><Eye className="h-3.5 w-3.5" /> Details <ChevronRight className="h-3.5 w-3.5" /></button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="px-6 py-12 text-center">
            {history.length ? <Search className="mx-auto h-7 w-7 text-muted" /> : <History className="mx-auto h-7 w-7 text-primary" />}
            <p className="mt-3 font-semibold text-ink">{history.length ? 'No seasons match these filters' : 'No seasons logged yet'}</p>
            <p className="mt-1 text-sm text-ink-soft">{history.length ? 'Try another crop or clear the search.' : 'Add a completed season to start your personal farm record.'}</p>
            {!history.length ? <button type="button" onClick={openAddForm} className="btn-primary mt-4 inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold"><Plus className="h-4 w-4" /> Add your first season</button> : null}
          </div>
        )}
      </GlassCard>

      {selectedSeason ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-primary-dark/45 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-labelledby="season-detail-title">
          <div className="w-full max-w-lg overflow-hidden rounded-3xl border border-border bg-surface shadow-2xl">
            <div className="flex items-start justify-between gap-4 bg-gradient-to-br from-primary-dark via-primary to-primary-bright px-5 py-5 text-white sm:px-6">
              <div>
                <p className="text-xs font-semibold uppercase tracking-widest text-white/70">Season detail</p>
                <h2 id="season-detail-title" className="mt-1 font-display text-2xl font-bold">{selectedSeason.season}</h2>
                <p className="mt-1 text-sm text-white/75">{selectedSeason.crop} · {getScoreMessage(selectedSeason.score)}</p>
              </div>
              <button type="button" onClick={() => setSelectedSeason(null)} className="rounded-xl p-2 text-white/80 hover:bg-white/10 hover:text-white" aria-label="Close season details"><X className="h-5 w-5" /></button>
            </div>
            <div className="grid grid-cols-2 gap-3 p-5 sm:grid-cols-4 sm:p-6">
              <div className="rounded-2xl bg-tint p-3"><p className="text-[10px] font-semibold uppercase tracking-wide text-muted">Yield</p><p className="mt-1 text-sm font-bold text-ink">{selectedSeason.yield}</p></div>
              <div className="rounded-2xl bg-tint p-3"><p className="text-[10px] font-semibold uppercase tracking-wide text-muted">Revenue</p><p className="mt-1 text-sm font-bold text-ink">{selectedSeason.revenue}</p></div>
              <div className="rounded-2xl bg-tint p-3"><p className="text-[10px] font-semibold uppercase tracking-wide text-muted">Profit / loss</p><p className={`mt-1 text-sm font-bold ${toAmount(selectedSeason.profit) < 0 ? 'text-danger' : 'text-success'}`}>{selectedSeason.profit}</p></div>
              <div className="rounded-2xl bg-tint p-3"><p className="text-[10px] font-semibold uppercase tracking-wide text-muted">Risk</p><p className="mt-1 text-sm font-bold text-ink">{selectedSeason.risk}</p></div>
            </div>
            <div className="border-t border-border px-5 py-4 sm:px-6">
              <div className="flex items-center justify-between text-sm"><span className="font-semibold text-ink">Success score</span><span className="font-bold text-primary">{selectedSeason.score}/100</span></div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-tint"><div className="h-full rounded-full bg-gradient-to-r from-primary to-primary-bright" style={{ width: `${Math.min(Number(selectedSeason.score) || 0, 100)}%` }} /></div>
              <p className="mt-3 text-xs leading-relaxed text-ink-soft">This season is part of your farm record. Compare its crop, risk, and profit with the trend charts above before planning the next cycle.</p>
            </div>
            <div className="flex justify-end border-t border-border px-5 py-4 sm:px-6"><button type="button" onClick={() => setSelectedSeason(null)} className="btn-primary inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold">Close <ArrowUpRight className="h-4 w-4 rotate-45" /></button></div>
          </div>
        </div>
      ) : null}

      {isAddOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-primary-dark/45 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-labelledby="add-season-title">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-3xl border border-border bg-surface shadow-2xl">
            <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-5 sm:px-6">
              <div>
                <p className="text-xs font-semibold uppercase tracking-widest text-primary">Farm record</p>
                <h2 id="add-season-title" className="mt-1 font-display text-2xl font-bold text-ink">Add a completed season</h2>
                <p className="mt-1 text-sm text-ink-soft">Save the crop outcome to your farmer account.</p>
              </div>
              <button type="button" onClick={() => setIsAddOpen(false)} className="rounded-xl p-2 text-muted hover:bg-tint hover:text-ink" aria-label="Close add season form"><X className="h-5 w-5" /></button>
            </div>
            <form onSubmit={saveSeason} className="space-y-4 p-5 sm:p-6">
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="text-xs font-semibold text-ink-soft">Season *<input required maxLength={80} value={draft.season} onChange={updateDraft('season')} className={`${formField} mt-1.5`} placeholder="e.g. Kharif 2025" /></label>
                <label className="text-xs font-semibold text-ink-soft">Crop *<input required maxLength={80} value={draft.crop} onChange={updateDraft('crop')} className={`${formField} mt-1.5`} placeholder="e.g. Soybean" /></label>
                <label className="text-xs font-semibold text-ink-soft">Yield *<input required maxLength={80} value={draft.yield} onChange={updateDraft('yield')} className={`${formField} mt-1.5`} placeholder="e.g. 17.1 q/acre" /></label>
                <label className="text-xs font-semibold text-ink-soft">Revenue (₹) *<input required type="number" min="0" step="1" value={draft.revenue} onChange={updateDraft('revenue')} className={`${formField} mt-1.5`} placeholder="82300" /></label>
                <label className="text-xs font-semibold text-ink-soft">Profit / loss (₹) *<input required type="number" step="1" value={draft.profit} onChange={updateDraft('profit')} className={`${formField} mt-1.5`} placeholder="41200 or -5000" /></label>
                <label className="text-xs font-semibold text-ink-soft">Risk level *<select required value={draft.risk} onChange={updateDraft('risk')} className={`${formField} mt-1.5`}><option>Low</option><option>Medium</option><option>High</option></select></label>
                <label className="text-xs font-semibold text-ink-soft sm:col-span-2">Success score (0–100) *<input required type="number" min="0" max="100" step="1" value={draft.score} onChange={updateDraft('score')} className={`${formField} mt-1.5`} placeholder="e.g. 84" /></label>
              </div>
              {saveError ? (
                <div role="alert" className="rounded-xl bg-danger/10 px-3 py-2.5 text-sm text-danger">
                  <p>{saveError}</p>
                  {saveSessionExpired ? <Link to="/login" state={{ from: { pathname: '/history' } }} className="mt-2 inline-block font-semibold underline">Log in again to save this season</Link> : null}
                </div>
              ) : null}
              <div className="flex flex-col-reverse gap-2 border-t border-border pt-4 sm:flex-row sm:justify-end">
                <button type="button" onClick={() => setIsAddOpen(false)} className="rounded-xl border border-border px-4 py-2.5 text-sm font-semibold text-ink hover:bg-tint">Cancel</button>
                <button type="submit" disabled={isSaving} className="btn-primary inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold disabled:cursor-wait disabled:opacity-60">{isSaving ? 'Saving season…' : 'Save season record'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </div>
  )
}
