import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Wheat,
  CalendarCheck,
  Clock,
  Sparkles,
  MapPin,
  CheckCircle2,
  AlertTriangle,
  ShieldCheck,
  Warehouse,
  Truck,
  Sun,
  Scale,
  RefreshCw,
  Layers,
  ClipboardCheck,
  Plus,
  Edit3,
  BookOpen,
} from 'lucide-react'

import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { getForecast } from '../../services/weatherService.js'
import {
  createHarvestRecord,
  getGeneralHarvestGuide,
  getHarvestPlanners,
  updateHarvestPlanner,
  updateHarvestRecord,
} from '../../services/harvestService.js'

const READINESS_STYLES = {
  harvest_completed: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  harvest_window_open: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  approaching_maturity: 'bg-amber-50 text-amber-800 border-amber-200',
  past_estimated_window: 'bg-rose-50 text-rose-800 border-rose-200',
  growing_pre_maturity: 'bg-sky-50 text-sky-800 border-sky-200',
  needs_sowing_date: 'bg-amber-50 text-amber-800 border-amber-200',
  check_maturity_manually: 'bg-slate-50 text-slate-700 border-slate-200',
}

const QUALITY_GRADES = ['Grade A', 'Grade B', 'Standard / Fair', 'Mixed / Unsorted', 'Processing / Feed']

function extractErrorMsg(err, fallback = 'Could not complete harvest request.') {
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail.trim()
  if (detail && typeof detail === 'object' && detail.message) return detail.message
  return err?.message || fallback
}

export default function HarvestPlannerPage() {
  const { user } = useAuth()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const { showToast } = useToast()
  const navigate = useNavigate()

  const [loading, setLoading] = useState(true)
  const [dashboard, setDashboard] = useState(null)
  const [generalGuide, setGeneralGuide] = useState([])
  const [selectedAllocationId, setSelectedAllocationId] = useState('')
  const [weatherForecast, setWeatherForecast] = useState([])
  const [errorMsg, setErrorMsg] = useState('')

  // Planner configuration & yield override form
  const [sowingDraft, setSowingDraft] = useState('')
  const [expectedHarvestDraft, setExpectedHarvestDraft] = useState('')
  const [notesDraft, setNotesDraft] = useState('')
  const [farmerYieldVal, setFarmerYieldVal] = useState('')
  const [farmerYieldUnit, setFarmerYieldUnit] = useState('quintals_per_acre')
  const [confirmPlannerSave, setConfirmPlannerSave] = useState(false)
  const [savingPlanner, setSavingPlanner] = useState(false)

  // Actual harvest record form (create / edit)
  const [editingRecordId, setEditingRecordId] = useState(null)
  const [recDate, setRecDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [recRound, setRecRound] = useState(1)
  const [recQuantity, setRecQuantity] = useState('')
  const [recUnit, setRecUnit] = useState('quintals')
  const [recGrade, setRecGrade] = useState('Grade A')
  const [recDamaged, setRecDamaged] = useState('0')
  const [recWastage, setRecWastage] = useState('0')
  const [recStorage, setRecStorage] = useState('0')
  const [recSold, setRecSold] = useState('0')
  const [recNotes, setRecNotes] = useState('')
  const [confirmRecordSave, setConfirmRecordSave] = useState(false)
  const [savingRecord, setSavingRecord] = useState(false)

  const loadData = useCallback(async () => {
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (!user && !hasToken) {
      setDashboard(null)
      setLoading(false)
      return
    }
    if (isDailyUse) {
      setDashboard(null)
      setErrorMsg('')
      setLoading(true)
      try {
        const g = await getGeneralHarvestGuide()
        setGeneralGuide(Array.isArray(g?.tips) ? g.tips : [])
      } catch {
        setGeneralGuide([])
      } finally {
        setLoading(false)
      }
      return
    }
    setLoading(true)
    setErrorMsg('')
    try {
      const res = await getHarvestPlanners(null, appMode)
      setDashboard(res)
      const list = Array.isArray(res?.planners) ? res.planners : []
      setSelectedAllocationId((prev) => (prev && list.some((p) => p.allocation_id === prev) ? prev : list[0]?.allocation_id || ''))
    } catch (err) {
      setErrorMsg(extractErrorMsg(err, 'Could not load crop harvest planners.'))
    } finally {
      setLoading(false)
    }
  }, [user, isDailyUse, appMode])

  useEffect(() => {
    loadData()
  }, [loadData])

  useEffect(() => {
    let active = true
    getForecast(user)
      .then((days) => {
        if (active && Array.isArray(days)) setWeatherForecast(days.slice(0, 5))
      })
      .catch(() => {
        if (active) setWeatherForecast([])
      })
    return () => { active = false }
  }, [user])

  const planners = useMemo(() => dashboard?.planners || [], [dashboard])
  const selectedPlanner = useMemo(
    () => planners.find((p) => p.allocation_id === selectedAllocationId) || planners[0] || null,
    [planners, selectedAllocationId]
  )

  useEffect(() => {
    if (!selectedPlanner) return
    setSowingDraft(selectedPlanner.harvest_window?.sowing_date || '')
    setExpectedHarvestDraft(selectedPlanner.harvest_window?.farmer_expected_harvest_date || '')
    setNotesDraft(selectedPlanner.previous_observations?.farmer_notes || '')
    setFarmerYieldVal('')
    setConfirmPlannerSave(false)
    setEditingRecordId(null)
    const nextRound = (selectedPlanner.actual_summary?.rounds_recorded?.slice(-1)[0] || 0) + 1
    setRecRound(selectedPlanner.multi_round_supported ? nextRound : 1)
  }, [selectedPlanner])

  const handleSavePlannerConfig = async (clearOverride = false) => {
    if (!selectedPlanner || savingPlanner) return
    if (!confirmPlannerSave) {
      showToast('Please tick confirmation before saving harvest planner changes.', 'warning')
      return
    }
    setSavingPlanner(true)
    setErrorMsg('')
    try {
      const payload = {
        confirmed: true,
        clear_review_required: true,
        ...(sowingDraft ? { sowing_date: sowingDraft } : {}),
        ...(expectedHarvestDraft ? { expected_harvest_date: expectedHarvestDraft } : {}),
        notes: notesDraft,
        ...(clearOverride
          ? { clear_farmer_yield: true }
          : farmerYieldVal
            ? { farmer_yield_per_acre: Number(farmerYieldVal), farmer_yield_unit: farmerYieldUnit }
            : {}),
      }
      const updated = await updateHarvestPlanner(selectedPlanner.allocation_id, payload, appMode)
      setDashboard(updated)
      setConfirmPlannerSave(false)
      setFarmerYieldVal('')
      showToast('Harvest planner saved and recalculated.', 'success')
    } catch (err) {
      const msg = extractErrorMsg(err, 'Could not update harvest planner.')
      setErrorMsg(msg)
      showToast(msg, 'error')
    } finally {
      setSavingPlanner(false)
    }
  }

  const handleToggleChecklist = async (item) => {
    if (!selectedPlanner || savingPlanner) return
    setSavingPlanner(true)
    try {
      const updated = await updateHarvestPlanner(
        selectedPlanner.allocation_id,
        {
          confirmed: true,
          checklist_updates: { [item.key]: !item.completed },
        },
        appMode
      )
      setDashboard(updated)
    } catch (err) {
      showToast(extractErrorMsg(err, 'Could not update checklist item.'), 'error')
    } finally {
      setSavingPlanner(false)
    }
  }

  const handleSaveHarvestRecord = async (e) => {
    e.preventDefault()
    if (!selectedPlanner || savingRecord) return
    if (!confirmRecordSave) {
      showToast('Please confirm the harvest quantities and date before saving.', 'warning')
      return
    }
    const qtyNum = Number(recQuantity)
    const storageNum = Number(recStorage || 0)
    const soldNum = Number(recSold || 0)
    if (storageNum + soldNum > qtyNum) {
      const msg = `Stored (${storageNum}) + Sold (${soldNum}) cannot exceed harvested quantity (${qtyNum} ${recUnit}).`
      setErrorMsg(msg)
      showToast(msg, 'error')
      return
    }
    setSavingRecord(true)
    setErrorMsg('')
    try {
      const payload = {
        allocation_id: selectedPlanner.allocation_id,
        plot_id: selectedPlanner.plot_id || undefined,
        harvest_date: recDate,
        round_number: Number(recRound) || 1,
        actual_quantity: qtyNum,
        quantity_unit: recUnit,
        quality_grade: recGrade,
        damaged_quantity: Number(recDamaged || 0),
        wastage_quantity: Number(recWastage || 0),
        storage_quantity: storageNum,
        sold_quantity: soldNum,
        notes: recNotes,
        confirmed: true,
      }
      const res = editingRecordId
        ? await updateHarvestRecord(editingRecordId, payload, appMode)
        : await createHarvestRecord(payload, appMode)
      setDashboard(res)
      setRecQuantity('')
      setRecDamaged('0')
      setRecWastage('0')
      setRecStorage('0')
      setRecSold('0')
      setRecNotes('')
      setEditingRecordId(null)
      setConfirmRecordSave(false)
      showToast(editingRecordId ? 'Harvest record updated.' : 'Actual harvest round recorded.', 'success')
    } catch (err) {
      const msg = extractErrorMsg(err, 'Could not save harvest record.')
      setErrorMsg(msg)
      showToast(msg, 'error')
    } finally {
      setSavingRecord(false)
    }
  }

  const startEditRecord = (rec) => {
    setSelectedAllocationId(rec.allocation_id)
    setEditingRecordId(rec.id)
    setRecDate(rec.harvest_date || '')
    setRecRound(rec.round_number || 1)
    setRecQuantity(String(rec.actual_quantity ?? ''))
    setRecUnit(rec.quantity_unit || 'quintals')
    setRecGrade(rec.quality_grade || 'Grade A')
    setRecDamaged(String(rec.damaged_quantity ?? '0'))
    setRecWastage(String(rec.wastage_quantity ?? '0'))
    setRecStorage(String(rec.storage_quantity ?? '0'))
    setRecSold(String(rec.sold_quantity ?? '0'))
    setRecNotes(rec.notes || '')
    setConfirmRecordSave(false)
  }

  if (!user && !localStorage.getItem('agrotech_token')) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Harvest Intelligence"
          title="AI Harvest Planner & Harvest Records"
          description="Plan crop-wise harvest windows, calculate expected plot production, prepare tools & storage, and record harvest rounds."
        />
        <GlassCard className="p-8 text-center">
          <p className="font-display text-base font-bold text-ink">Sign in to load your farm plots &amp; crop allocations</p>
          <p className="mt-1 text-xs text-ink-soft">
            Harvest planners, verified yield calculations, and multi-round harvest records are linked privately to your authenticated farmer profile.
          </p>
          <button
            type="button"
            onClick={() => navigate('/login')}
            className="mt-4 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow"
          >
            Log In
          </button>
        </GlassCard>
      </div>
    )
  }

  if (isDailyUse) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Daily Use · Harvest Reference"
          title="General Harvest & Post-Harvest Practices"
          description="Your personal plot harvest schedules, yield records, and stored stock remain private in My Farm mode."
        />
        <GlassCard className="border border-amber-200 bg-amber-50/70 p-6">
          <p className="font-display text-base font-bold text-amber-950">My Farm Mode Required for Farm Harvest Planners</p>
          <p className="mt-1 text-xs text-amber-900">
            In Daily Use mode, private farm allocations, plot harvest logs, storage lots, and sales figures are kept hidden.
          </p>
          <button
            type="button"
            onClick={() => setAppMode(APP_MODES.MY_FARM)}
            className="mt-4 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-xs font-semibold text-white shadow-glow"
          >
            Switch to My Farm Mode
          </button>
        </GlassCard>
        {generalGuide.length > 0 && (
          <GlassCard className="p-6">
            <h3 className="font-display text-sm font-bold text-ink">General Agronomic Harvest Checklist</h3>
            <ul className="mt-3 space-y-2 text-xs text-ink-soft">
              {generalGuide.map((tip, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-agri" />
                  <span>{tip}</span>
                </li>
              ))}
            </ul>
          </GlassCard>
        )}
      </div>
    )
  }

  const prodSummary = dashboard?.production_summary || {}
  const allRecords = dashboard?.records || []

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <SectionHeader
          eyebrow="Harvest Intelligence & Production"
          title="AI Harvest Planner & Harvest Management"
          description="Independent crop-specific maturity estimates, verified plot production benchmarks, preparation checklists, storage specs, and actual harvest logs."
        />
        <button
          type="button"
          onClick={loadData}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink hover:border-emerald"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh Planners
        </button>
      </div>

      {errorMsg && (
        <div role="alert" className="flex items-start gap-2.5 rounded-2xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs font-semibold text-rose-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <span>{errorMsg}</span>
        </div>
      )}

      {loading ? (
        <PageLoader label="Loading independent crop harvest planners and plot production references…" />
      ) : planners.length === 0 ? (
        <GlassCard className="p-8 text-center">
          <Wheat className="mx-auto h-10 w-10 text-agri" />
          <p className="mt-3 font-display text-base font-bold text-ink">No Crop Allocations Found</p>
          <p className="mt-1 text-xs text-ink-soft">
            Add your farm plots and active/planned crops in Farm Profile first so AgroTech AI can generate crop-specific harvest windows and expected production.
          </p>
          <button
            type="button"
            onClick={() => navigate('/profile')}
            className="mt-4 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white"
          >
            Configure Plots &amp; Crops
          </button>
        </GlassCard>
      ) : (
        <>
          {/* Farm-Wide Harvest Overview KPIs */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatsCard
              icon={Wheat}
              label="Crop Harvest Planners"
              value={`${dashboard.counts?.active_planners ?? planners.length} Active`}
              trend={`${dashboard.counts?.ready_or_approaching ?? 0} approaching or active window`}
              tone="from-emerald to-forest"
            />
            <StatsCard
              icon={Scale}
              label="Projected Production"
              value={prodSummary.total_expected_quintals_mid != null ? `${prodSummary.total_expected_quintals_mid} q` : 'Needs Estimate'}
              trend={prodSummary.total_expected_tonnes_mid != null ? `~${prodSummary.total_expected_tonnes_mid} tonnes (verified/farmer est.)` : 'Enter yield estimate where missing'}
              tone="from-sky to-emerald"
            />
            <StatsCard
              icon={CheckCircle2}
              label="Recorded Actual Harvest"
              value={`${prodSummary.total_actual_quintals ?? 0} q`}
              trend={`${dashboard.counts?.total_records ?? 0} harvest log(s) · ~${prodSummary.total_actual_tonnes ?? 0} t`}
              tone="from-wheat to-earth"
            />
            <StatsCard
              icon={AlertTriangle}
              label="Damaged & Wastage Logged"
              value={`${((prodSummary.total_damaged_quintals ?? 0) + (prodSummary.total_wasted_quintals ?? 0)).toFixed(1)} q`}
              trend={`Damaged: ${prodSummary.total_damaged_quintals ?? 0} q · Wastage: ${prodSummary.total_wasted_quintals ?? 0} q`}
              tone="from-forest to-olive"
            />
          </div>

          {/* Expected Harvest Calendar Across Crops */}
          <GlassCard className="p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] pb-3">
              <div className="flex items-center gap-2">
                <CalendarCheck className="h-4 w-4 text-agri" />
                <h3 className="font-display text-sm font-bold text-ink">Crop-Wise Harvest Calendar (Estimated Windows — Non-Guaranteed)</h3>
              </div>
              <span className="text-[11px] text-ink-soft">Click any crop card below to inspect &amp; record harvest</span>
            </div>
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {planners.map((p) => {
                const active = selectedPlanner?.allocation_id === p.allocation_id
                const badgeCls = READINESS_STYLES[p.readiness?.code] || 'bg-slate-50 text-slate-700 border-slate-200'
                return (
                  <button
                    key={p.allocation_id}
                    type="button"
                    onClick={() => setSelectedAllocationId(p.allocation_id)}
                    className={`rounded-2xl border p-4 text-left transition-all ${
                      active
                        ? 'border-emerald bg-emerald/8 ring-2 ring-emerald/20'
                        : 'border-[var(--app-border)] bg-[var(--app-surface)] hover:border-emerald/40'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-display text-sm font-bold text-ink">
                        {p.catalog_icon} {p.crop_name}{p.variety ? ` (${p.variety})` : ''}
                      </span>
                      <span className="rounded-lg bg-emerald/10 px-2 py-0.5 text-[11px] font-bold text-agri">
                        {p.allocated_acres} ac
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-ink-soft">
                      {p.plot_name || 'Farm plot'}{p.season ? ` · ${p.season}` : ''}
                    </p>
                    <p className="mt-2 text-xs font-semibold text-ink">
                      {p.harvest_window?.expected_window_start
                        ? `${p.harvest_window.expected_window_start} → ${p.harvest_window.expected_window_end}`
                        : 'Sowing date needed for date window'}
                    </p>
                    <span className={`mt-2 inline-block rounded-full border px-2 py-0.5 text-[10px] font-bold ${badgeCls}`}>
                      {p.readiness?.label}
                    </span>
                  </button>
                )
              })}
            </div>
          </GlassCard>

          {/* Selected Crop Independent Harvest Planner */}
          {selectedPlanner && (
            <>
              {/* Readiness & Disclaimer Banner */}
              <GlassCard className="border border-emerald/20 p-6">
                <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase ${READINESS_STYLES[selectedPlanner.readiness?.code] || ''}`}>
                        {selectedPlanner.readiness?.label}
                      </span>
                      {selectedPlanner.multi_round_supported && (
                        <span className="rounded-full bg-purple-100 px-2.5 py-0.5 text-[10px] font-bold text-purple-800">
                          Multi-Round Picking Crop
                        </span>
                      )}
                      {selectedPlanner.plot_name && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[var(--app-bg)] px-2.5 py-0.5 text-[10px] font-semibold text-ink-soft">
                          <MapPin className="h-3 w-3 text-agri" /> {selectedPlanner.plot_name} · {selectedPlanner.allocated_acres} acres
                        </span>
                      )}
                    </div>
                    <h2 className="mt-2 font-display text-xl font-bold text-ink">
                      {selectedPlanner.crop_name}{selectedPlanner.variety ? ` — ${selectedPlanner.variety}` : ''}
                    </h2>
                    <p className="mt-1 text-xs text-ink-soft">
                      Stage: <strong className="text-ink">{selectedPlanner.current_growth_stage}</strong> · Duration reference: <strong className="text-ink">{selectedPlanner.harvest_window?.duration_label}</strong>
                    </p>
                    <ul className="mt-3 space-y-1 text-xs text-ink">
                      {(selectedPlanner.readiness?.next_steps || []).map((step, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />
                          <span>{step}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="shrink-0 rounded-2xl bg-[var(--app-bg)] p-4 text-left lg:max-w-xs lg:text-right">
                    <div className="flex flex-wrap items-center justify-between gap-1.5 lg:justify-end">
                      <p className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">Expected Harvest Target</p>
                      <span className="rounded bg-white px-1.5 py-0.5 text-[9px] font-bold uppercase text-agri">
                        {selectedPlanner.harvest_window?.expected_date_provenance === 'farmer_entered'
                          ? 'Farmer Target'
                          : selectedPlanner.harvest_window?.expected_date_provenance === 'verified_catalog_estimate'
                            ? 'Catalog Estimate'
                            : 'Needs Input'}
                      </span>
                    </div>
                    <p className="mt-1 font-display text-base font-bold text-agri">
                      {selectedPlanner.harvest_window?.farmer_expected_harvest_date
                        ? `Target: ${selectedPlanner.harvest_window.farmer_expected_harvest_date}`
                        : selectedPlanner.harvest_window?.expected_window_start
                          ? `${selectedPlanner.harvest_window.expected_window_start} to ${selectedPlanner.harvest_window.expected_window_end}`
                          : 'Not yet estimated'}
                    </p>
                    {selectedPlanner.harvest_window?.farmer_expected_harvest_date && selectedPlanner.harvest_window?.expected_window_start && (
                      <p className="mt-0.5 text-[11px] text-ink-soft">
                        Catalog est.: {selectedPlanner.harvest_window.expected_window_start} → {selectedPlanner.harvest_window.expected_window_end}
                      </p>
                    )}
                    {selectedPlanner.harvest_window?.days_elapsed != null && (
                      <p className="mt-0.5 text-xs text-ink-soft">
                        <Clock className="mr-1 inline h-3 w-3" />
                        {selectedPlanner.harvest_window.days_elapsed} days elapsed · {selectedPlanner.harvest_window.readiness_pct}% cycle
                      </p>
                    )}
                    <p className="mt-2 text-[10px] leading-snug text-ink-soft">
                      {selectedPlanner.harvest_window?.disclaimer}
                    </p>
                  </div>
                </div>

                {selectedPlanner.review_required && (
                  <div className="mt-4 rounded-xl border border-rose-300 bg-rose-50 px-4 py-2.5 text-xs text-rose-900">
                    <strong>Crop Change Review Needed:</strong> Allocation crop changed from{' '}
                    <strong>{selectedPlanner.previous_crop_name || 'previous crop'}</strong> to{' '}
                    <strong>{selectedPlanner.crop_name}</strong>. Historical harvest records were preserved; confirm updated sowing or expected harvest dates below.
                  </div>
                )}

                {/* Linked Crop Health / Seasonal Alerts */}
                {selectedPlanner.previous_observations?.recent_disease_alerts?.length > 0 && (
                  <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
                    <strong>Linked Crop Health Notice:</strong> Recent screening logged for{' '}
                    {selectedPlanner.previous_observations.recent_disease_alerts.map((a) => `${a.disease} (${String(a.date || '').slice(0, 10)})`).join(', ')}.
                    Verify Pre-Harvest Interval (PHI) and sort affected produce carefully.
                  </div>
                )}

                {/* Sowing Date, Expected Harvest Date, Farmer Yield Estimate & Confirmation Controls */}
                <div className="mt-5 grid grid-cols-1 gap-3 border-t border-[var(--app-border)] pt-4 sm:grid-cols-2 lg:grid-cols-5">
                  <div>
                    <label className="block text-[11px] font-bold uppercase tracking-wider text-ink-soft">Sowing Date</label>
                    <input
                      type="date"
                      value={sowingDraft}
                      onChange={(e) => setSowingDraft(e.target.value)}
                      className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-xs text-ink"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold uppercase tracking-wider text-ink-soft">Expected Harvest Date</label>
                    <input
                      type="date"
                      value={expectedHarvestDraft}
                      onChange={(e) => setExpectedHarvestDraft(e.target.value)}
                      className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-xs text-ink"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                      Farmer Yield Estimate (Optional Override)
                    </label>
                    <div className="mt-1 flex gap-1.5">
                      <input
                        type="number"
                        step="0.1"
                        min="0.1"
                        value={farmerYieldVal}
                        onChange={(e) => setFarmerYieldVal(e.target.value)}
                        placeholder="e.g. 22"
                        className="w-24 rounded-xl border border-[var(--app-border)] bg-white px-2.5 py-2 text-xs text-ink"
                      />
                      <select
                        value={farmerYieldUnit}
                        onChange={(e) => setFarmerYieldUnit(e.target.value)}
                        className="min-w-0 flex-1 rounded-xl border border-[var(--app-border)] bg-white px-2 py-2 text-[11px] text-ink"
                      >
                        <option value="quintals_per_acre">q / acre</option>
                        <option value="tonnes_per_acre">tonnes / acre</option>
                        <option value="kg_per_acre">kg / acre</option>
                      </select>
                    </div>
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-bold uppercase tracking-wider text-ink-soft">Field Observations / Notes</label>
                    <input
                      type="text"
                      value={notesDraft}
                      onChange={(e) => setNotesDraft(e.target.value)}
                      placeholder="Variety maturity note, moisture level, or contractor reminder…"
                      className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-xs text-ink"
                    />
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                  <label className="inline-flex items-center gap-2 text-xs font-semibold text-ink">
                    <input
                      type="checkbox"
                      checked={confirmPlannerSave}
                      onChange={(e) => setConfirmPlannerSave(e.target.checked)}
                      className="h-4 w-4 rounded border-emerald text-emerald"
                    />
                    Confirm saving sowing date / yield estimate changes for {selectedPlanner.crop_name}
                  </label>
                  <div className="flex flex-wrap gap-2">
                    {selectedPlanner.expected_production?.provenance === 'farmer_estimate' && (
                      <button
                        type="button"
                        disabled={!confirmPlannerSave || savingPlanner}
                        onClick={() => handleSavePlannerConfig(true)}
                        className="rounded-xl border border-[var(--app-border)] px-3.5 py-2 text-xs font-semibold text-ink disabled:opacity-50"
                      >
                        Revert to Catalog Reference
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={!confirmPlannerSave || savingPlanner}
                      onClick={() => handleSavePlannerConfig(false)}
                      className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
                    >
                      {savingPlanner ? 'Saving…' : 'Save Harvest Planner Settings'}
                    </button>
                  </div>
                </div>
              </GlassCard>

              {/* Expected Production & Plan-vs-Actual */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <GlassCard className="p-6">
                  <div className="flex items-center justify-between border-b border-[var(--app-border)] pb-3">
                    <div className="flex items-center gap-2">
                      <Scale className="h-5 w-5 text-agri" />
                      <h3 className="font-display text-base font-bold text-ink">Expected Production Projection</h3>
                    </div>
                    <span className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                      selectedPlanner.expected_production?.provenance === 'verified_catalog_reference'
                        ? 'bg-emerald/15 text-agri'
                        : selectedPlanner.expected_production?.provenance === 'farmer_estimate'
                          ? 'bg-sky-100 text-sky-800'
                          : 'bg-amber-100 text-amber-800'
                    }`}>
                      {selectedPlanner.expected_production?.provenance?.replace(/_/g, ' ')}
                    </span>
                  </div>

                  {selectedPlanner.expected_production?.status === 'available' ? (
                    <div className="mt-4 space-y-3 text-xs">
                      <div className="grid grid-cols-2 gap-3">
                        <div className="rounded-xl bg-[var(--app-bg)] p-3.5">
                          <p className="text-[10px] font-bold uppercase text-ink-soft">Expected Yield / Acre</p>
                          <p className="mt-1 font-display text-lg font-bold text-ink">
                            {selectedPlanner.expected_production.yield_per_acre_quintals?.low} – {selectedPlanner.expected_production.yield_per_acre_quintals?.high} q/ac
                          </p>
                          <p className="text-[11px] text-ink-soft">
                            ({selectedPlanner.expected_production.yield_per_acre_tonnes?.low} – {selectedPlanner.expected_production.yield_per_acre_tonnes?.high} t/ac)
                          </p>
                        </div>
                        <div className="rounded-xl bg-emerald/10 p-3.5">
                          <p className="text-[10px] font-bold uppercase text-agri">Total ({selectedPlanner.allocated_acres} ac)</p>
                          <p className="mt-1 font-display text-lg font-bold text-agri">
                            {selectedPlanner.expected_production.total_expected_quintals?.low} – {selectedPlanner.expected_production.total_expected_quintals?.high} q
                          </p>
                          <p className="text-[11px] text-ink-soft">
                            Mid: {selectedPlanner.expected_production.total_expected_quintals?.mid} q (~{selectedPlanner.expected_production.total_expected_tonnes?.mid} tonnes)
                          </p>
                        </div>
                      </div>
                      <div className="rounded-xl border border-[var(--app-border)] p-3">
                        <p className="font-bold text-ink">
                          <BookOpen className="mr-1 inline h-3.5 w-3.5 text-agri" /> Source &amp; Units:
                        </p>
                        <p className="mt-0.5 text-ink-soft">
                          {selectedPlanner.expected_production.source}
                          {selectedPlanner.expected_production.reference_year ? ` (${selectedPlanner.expected_production.reference_year})` : ''}
                        </p>
                        <ul className="mt-1.5 space-y-0.5 text-[11px] text-ink-soft">
                          {(selectedPlanner.expected_production.units_and_assumptions || []).map((u, idx) => (
                            <li key={idx}>• {u}</li>
                          ))}
                        </ul>
                      </div>
                      {selectedPlanner.expected_production.regional_context && (
                        <p className="rounded-xl bg-[var(--app-bg)] px-3 py-2 text-[11px] text-ink-soft">
                          <strong>District Context ({selectedPlanner.expected_production.regional_context.district}):</strong>{' '}
                          {selectedPlanner.expected_production.regional_context.note}
                        </p>
                      )}
                    </div>
                  ) : (
                    <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
                      <p className="font-bold">Verified per-acre yield reference unavailable</p>
                      <p className="mt-1">{selectedPlanner.expected_production?.disclaimer}</p>
                    </div>
                  )}
                </GlassCard>

                {/* Weather + Plan vs Actual Summary */}
                <GlassCard className="p-6">
                  <div className="flex items-center gap-2 border-b border-[var(--app-border)] pb-3">
                    <Sun className="h-5 w-5 text-amber-500" />
                    <h3 className="font-display text-base font-bold text-ink">Harvest Timing, Weather &amp; Actual Progress</h3>
                  </div>

                  <p className="mt-3 rounded-xl bg-[var(--app-bg)] p-3 text-xs leading-relaxed text-ink">
                    {selectedPlanner.harvest_preparation?.weather_considerations?.value}
                  </p>

                  {weatherForecast.length > 0 && (
                    <div className="mt-3 flex items-center gap-2 overflow-x-auto pb-1">
                      {weatherForecast.map((day, idx) => (
                        <div key={idx} className="flex min-w-[66px] flex-col items-center rounded-xl border border-[var(--app-border)] bg-white px-2.5 py-1.5 text-center text-[11px]">
                          <span className="font-bold text-ink-soft">{day.day || `Day ${idx + 1}`}</span>
                          <span className="font-bold text-ink">{day.temp != null ? `${day.temp}°C` : '—'}</span>
                          <span className={day.rain >= 40 ? 'font-bold text-sky-600' : 'text-agri'}>{day.rain ?? 0}% rain</span>
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="mt-4 grid grid-cols-2 gap-2 text-center text-xs sm:grid-cols-3">
                    <div className="rounded-xl bg-[var(--app-bg)] p-3">
                      <p className="text-[10px] font-bold uppercase text-ink-soft">Actual Logged</p>
                      <p className="mt-1 font-display text-base font-bold text-agri">{selectedPlanner.actual_summary?.total_actual_quintals ?? 0} q</p>
                    </div>
                    <div className="rounded-xl bg-[var(--app-bg)] p-3">
                      <p className="text-[10px] font-bold uppercase text-ink-soft">In Storage</p>
                      <p className="mt-1 font-display text-base font-bold text-sky-700">{selectedPlanner.actual_summary?.total_stored_quintals ?? 0} q</p>
                    </div>
                    <div className="rounded-xl bg-[var(--app-bg)] p-3">
                      <p className="text-[10px] font-bold uppercase text-ink-soft">Remaining Unsold</p>
                      <p className="mt-1 font-display text-base font-bold text-emerald-700">{selectedPlanner.actual_summary?.total_remaining_quintals ?? 0} q</p>
                    </div>
                    <div className="rounded-xl bg-[var(--app-bg)] p-3">
                      <p className="text-[10px] font-bold uppercase text-ink-soft">Sold Stock</p>
                      <p className="mt-1 font-display text-base font-bold text-indigo-700">{selectedPlanner.actual_summary?.total_sold_quintals ?? 0} q</p>
                    </div>
                    <div className="rounded-xl bg-[var(--app-bg)] p-3">
                      <p className="text-[10px] font-bold uppercase text-ink-soft">Damaged</p>
                      <p className="mt-1 font-display text-base font-bold text-amber-700">{selectedPlanner.actual_summary?.total_damaged_quintals ?? 0} q</p>
                    </div>
                    <div className="rounded-xl bg-[var(--app-bg)] p-3">
                      <p className="text-[10px] font-bold uppercase text-ink-soft">Wastage</p>
                      <p className="mt-1 font-display text-base font-bold text-rose-700">{selectedPlanner.actual_summary?.total_wasted_quintals ?? 0} q</p>
                    </div>
                  </div>
                  <p className="mt-3 rounded-xl border border-[var(--app-border)] px-3 py-2 text-[11px] text-ink-soft">
                    {selectedPlanner.actual_summary?.linked_sales_count > 0
                      ? `Linked Realized Sales (${selectedPlanner.actual_summary.linked_sales_count} record(s)): ₹${selectedPlanner.actual_summary.linked_realized_revenue_inr?.toLocaleString('en-IN')} gross across ${selectedPlanner.actual_summary.linked_sales_quintals} q.`
                      : 'No realized crop sales recorded yet. Harvested stock is never automatically assumed sold.'}
                  </p>
                </GlassCard>
              </div>

              {/* Harvest Preparation & Checklist */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <GlassCard className="p-6">
                  <div className="flex items-center gap-2 border-b border-[var(--app-border)] pb-3">
                    <Wheat className="h-5 w-5 text-agri" />
                    <h3 className="font-display text-base font-bold text-ink">Crop-Specific Harvest Preparation</h3>
                  </div>
                  <div className="mt-4 space-y-3 text-xs leading-relaxed">
                    <div className="rounded-xl bg-emerald/5 p-3.5">
                      <p className="font-bold text-agri">Maturity Indicators ({selectedPlanner.harvest_preparation?.maturity_indicators?.provenance?.replace(/_/g, ' ')})</p>
                      <p className="mt-1 text-ink">{selectedPlanner.harvest_preparation?.maturity_indicators?.value}</p>
                    </div>
                    <div className="rounded-xl bg-[var(--app-bg)] p-3.5">
                      <p className="font-bold text-ink">Harvesting Method &amp; Timing</p>
                      <p className="mt-1 text-ink-soft">{selectedPlanner.harvest_preparation?.harvesting_method?.value}</p>
                      <p className="mt-1.5 text-ink-soft">{selectedPlanner.harvest_preparation?.timing_considerations?.value}</p>
                    </div>
                    <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-900">
                      <strong>PHI &amp; Spray Rule:</strong> {selectedPlanner.harvest_preparation?.timing_considerations?.phi_warning}
                    </div>
                    <div className="rounded-xl bg-[var(--app-bg)] p-3.5">
                      <p className="font-bold text-ink">Labour &amp; Equipment Check</p>
                      <p className="mt-1 text-ink-soft">{selectedPlanner.harvest_preparation?.labour_requirements?.value}</p>
                      <ul className="mt-1.5 space-y-0.5 text-ink-soft">
                        {(selectedPlanner.harvest_preparation?.equipment_and_tools?.items || []).map((eq, i) => (
                          <li key={i}>• {eq}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="rounded-xl bg-[var(--app-bg)] p-3.5">
                      <p className="font-bold text-ink">Field Handling &amp; Transport</p>
                      <p className="mt-1 text-ink-soft">{selectedPlanner.harvest_preparation?.handling_and_transportation?.value}</p>
                    </div>
                  </div>
                </GlassCard>

                {/* Interactive Checklist + Post-Harvest Management */}
                <div className="space-y-6">
                  <GlassCard className="p-6">
                    <div className="flex items-center justify-between border-b border-[var(--app-border)] pb-3">
                      <div className="flex items-center gap-2">
                        <ClipboardCheck className="h-5 w-5 text-agri" />
                        <h3 className="font-display text-base font-bold text-ink">Harvest Readiness Checklist</h3>
                      </div>
                      <span className="text-xs font-bold text-agri">
                        {selectedPlanner.harvest_preparation?.checklist_completed_count}/{selectedPlanner.harvest_preparation?.checklist_total_count} Done
                      </span>
                    </div>
                    <div className="mt-3 space-y-2">
                      {(selectedPlanner.harvest_preparation?.checklist || []).map((item) => (
                        <label
                          key={item.key}
                          className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2.5 text-xs hover:border-emerald/40"
                        >
                          <input
                            type="checkbox"
                            checked={item.completed}
                            onChange={() => handleToggleChecklist(item)}
                            className="mt-0.5 h-4 w-4 rounded border-emerald text-emerald"
                          />
                          <span className={item.completed ? 'line-through text-ink-soft' : 'text-ink'}>{item.label}</span>
                        </label>
                      ))}
                    </div>
                  </GlassCard>

                  <GlassCard className="p-6">
                    <div className="flex items-center gap-2 border-b border-[var(--app-border)] pb-3">
                      <Warehouse className="h-5 w-5 text-amber-600" />
                      <h3 className="font-display text-base font-bold text-ink">Post-Harvest Specs &amp; Handling Guidance</h3>
                    </div>

                    <div className="mt-3 rounded-xl border border-emerald/25 bg-emerald/5 p-3.5 text-xs">
                      <div className="flex items-center justify-between">
                        <strong className="text-agri">Verified Storage Specifications</strong>
                        <span className="rounded bg-white px-1.5 py-0.5 text-[10px] font-bold text-agri">
                          {selectedPlanner.post_harvest_management?.verified_storage_specifications?.provenance?.replace(/_/g, ' ')}
                        </span>
                      </div>
                      <p className="mt-1.5 text-ink"><strong>Curing/Drying:</strong> {selectedPlanner.post_harvest_management?.verified_storage_specifications?.curing_drying}</p>
                      <p className="mt-1 text-ink"><strong>Conditions:</strong> {selectedPlanner.post_harvest_management?.verified_storage_specifications?.storage_conditions}</p>
                      <p className="mt-1 text-ink"><strong>Shelf Life:</strong> {selectedPlanner.post_harvest_management?.verified_storage_specifications?.shelf_life}</p>
                    </div>

                    <div className="mt-3 space-y-1.5 rounded-xl bg-[var(--app-bg)] p-3.5 text-xs text-ink-soft">
                      <p className="font-bold text-ink">
                        <Truck className="mr-1 inline h-3.5 w-3.5 text-agri" /> Recommended Handling Practices (Agronomic Recommendation):
                      </p>
                      <p><strong>Sorting:</strong> {selectedPlanner.post_harvest_management?.management_recommendations?.sorting}</p>
                      <p><strong>Grading:</strong> {selectedPlanner.post_harvest_management?.management_recommendations?.grading}</p>
                      <p><strong>Cleaning:</strong> {selectedPlanner.post_harvest_management?.management_recommendations?.cleaning}</p>
                      <p><strong>Packaging:</strong> {selectedPlanner.post_harvest_management?.management_recommendations?.packaging}</p>
                      <p><strong>Quality &amp; Transport:</strong> {selectedPlanner.post_harvest_management?.management_recommendations?.quality_preservation}</p>
                    </div>
                  </GlassCard>
                </div>
              </div>

              {/* Actual Harvest Recording & Historical Rounds */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
                <GlassCard className="p-6 lg:col-span-2">
                  <div className="flex items-center justify-between border-b border-[var(--app-border)] pb-3">
                    <div className="flex items-center gap-2">
                      <Plus className="h-5 w-5 text-agri" />
                      <h3 className="font-display text-base font-bold text-ink">
                        {editingRecordId ? 'Edit Harvest Record' : 'Record Actual Harvest'}
                      </h3>
                    </div>
                    {editingRecordId && (
                      <button
                        type="button"
                        onClick={() => { setEditingRecordId(null); setRecQuantity(''); setRecStorage('0'); setRecSold('0'); setRecNotes('') }}
                        className="text-xs font-semibold text-ink-soft hover:text-ink"
                      >
                        Cancel Edit
                      </button>
                    )}
                  </div>

                  <form onSubmit={handleSaveHarvestRecord} className="mt-4 space-y-3 text-xs">
                    <p className="rounded-lg bg-[var(--app-bg)] px-3 py-2 font-semibold text-ink">
                      Crop: {selectedPlanner.crop_name}{selectedPlanner.plot_name ? ` · Plot: ${selectedPlanner.plot_name}` : ''}
                    </p>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block font-bold text-ink-soft">Harvest Date</label>
                        <input
                          type="date"
                          required
                          value={recDate}
                          onChange={(e) => setRecDate(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-ink"
                        />
                      </div>
                      <div>
                        <label className="block font-bold text-ink-soft">Harvest Round #</label>
                        <input
                          type="number"
                          min="1"
                          max="100"
                          required
                          value={recRound}
                          onChange={(e) => setRecRound(Number(e.target.value) || 1)}
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-ink"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block font-bold text-ink-soft">Harvested Quantity</label>
                        <input
                          type="number"
                          step="0.01"
                          min="0.01"
                          required
                          value={recQuantity}
                          onChange={(e) => setRecQuantity(e.target.value)}
                          placeholder="e.g. 24.5"
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-ink"
                        />
                      </div>
                      <div>
                        <label className="block font-bold text-ink-soft">Unit</label>
                        <select
                          value={recUnit}
                          onChange={(e) => setRecUnit(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-ink"
                        >
                          <option value="quintals">Quintals (100 kg)</option>
                          <option value="tonnes">Tonnes (1,000 kg)</option>
                          <option value="kg">Kilograms (kg)</option>
                        </select>
                      </div>
                    </div>

                    <div className="grid grid-cols-3 gap-2">
                      <div>
                        <label className="block font-bold text-ink-soft">Quality Grade</label>
                        <select
                          value={recGrade}
                          onChange={(e) => setRecGrade(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-2 py-2 text-ink"
                        >
                          {QUALITY_GRADES.map((g) => <option key={g} value={g}>{g}</option>)}
                        </select>
                      </div>
                      <div>
                        <label className="block font-bold text-ink-soft">Damaged ({recUnit})</label>
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          value={recDamaged}
                          onChange={(e) => setRecDamaged(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-2.5 py-2 text-ink"
                        />
                      </div>
                      <div>
                        <label className="block font-bold text-ink-soft">Wastage ({recUnit})</label>
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          value={recWastage}
                          onChange={(e) => setRecWastage(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-2.5 py-2 text-ink"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block font-bold text-ink-soft">Placed in Storage ({recUnit})</label>
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          value={recStorage}
                          onChange={(e) => setRecStorage(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-2.5 py-2 text-ink"
                        />
                      </div>
                      <div>
                        <label className="block font-bold text-ink-soft">Immediately Sold ({recUnit})</label>
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          value={recSold}
                          onChange={(e) => setRecSold(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white px-2.5 py-2 text-ink"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="block font-bold text-ink-soft">Notes (Moisture, Buyer/Storage Lot)</label>
                      <textarea
                        rows={2}
                        value={recNotes}
                        onChange={(e) => setRecNotes(e.target.value)}
                        placeholder="E.g., 1st picking in plastic crates, stored in ventilated shed…"
                        className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-white p-2.5 text-ink"
                      />
                    </div>

                    <label className="flex items-start gap-2 pt-1 font-semibold text-ink">
                      <input
                        type="checkbox"
                        checked={confirmRecordSave}
                        onChange={(e) => setConfirmRecordSave(e.target.checked)}
                        className="mt-0.5 h-4 w-4 rounded border-emerald text-emerald"
                      />
                      <span>I confirm these harvest quantities, date, and round number are accurate to save.</span>
                    </label>

                    <button
                      type="submit"
                      disabled={!confirmRecordSave || savingRecord || !recQuantity}
                      className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2.5 text-sm font-semibold text-white shadow-glow disabled:opacity-50"
                    >
                      <ShieldCheck className="h-4 w-4" />
                      {savingRecord ? 'Saving Record…' : editingRecordId ? 'Confirm & Update Harvest Record' : 'Confirm & Save Harvest Record'}
                    </button>
                  </form>
                </GlassCard>

                {/* Historical Harvest Records */}
                <GlassCard className="p-6 lg:col-span-3">
                  <div className="flex items-center justify-between border-b border-[var(--app-border)] pb-3">
                    <div className="flex items-center gap-2">
                      <Layers className="h-5 w-5 text-agri" />
                      <h3 className="font-display text-base font-bold text-ink">Actual Harvest History ({allRecords.length})</h3>
                    </div>
                  </div>

                  {allRecords.length === 0 ? (
                    <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
                      No actual harvest records logged yet. Use the form on the left to record harvest rounds per crop and plot.
                    </div>
                  ) : (
                    <div className="mt-4 space-y-3">
                      {allRecords.map((rec) => (
                        <div key={rec.id} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4 text-xs">
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div>
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-display text-sm font-bold text-ink">
                                  {rec.crop_name}{rec.variety ? ` (${rec.variety})` : ''} — Round {rec.round_number}
                                </span>
                                <span className="rounded-full bg-emerald/15 px-2 py-0.5 text-[10px] font-bold text-agri">
                                  {rec.quality_grade}
                                </span>
                              </div>
                              <p className="mt-0.5 text-ink-soft">
                                Date: <strong>{rec.harvest_date}</strong>
                                {rec.plot_name && <> · Plot: <strong>{rec.plot_name}</strong></>}
                              </p>
                            </div>
                            <button
                              type="button"
                              onClick={() => startEditRecord(rec)}
                              className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-2.5 py-1 text-[11px] font-semibold text-ink hover:border-emerald"
                            >
                              <Edit3 className="h-3 w-3" /> Edit
                            </button>
                          </div>

                          <div className="mt-2.5 flex flex-wrap gap-2 text-[11px]">
                            <span className="rounded-lg bg-emerald/10 px-2.5 py-1 font-bold text-agri">
                              Net Harvested: {rec.actual_quantity} {rec.quantity_unit} ({rec.actual_quantity_quintals} q)
                            </span>
                            {(rec.storage_quantity ?? 0) > 0 && (
                              <span className="rounded-lg bg-sky-50 px-2.5 py-1 font-semibold text-sky-800">
                                Stored: {rec.storage_quantity} {rec.quantity_unit}
                              </span>
                            )}
                            {(rec.sold_quantity ?? 0) > 0 && (
                              <span className="rounded-lg bg-indigo-50 px-2.5 py-1 font-semibold text-indigo-800">
                                Sold: {rec.sold_quantity} {rec.quantity_unit}
                              </span>
                            )}
                            {rec.remaining_quantity != null && (
                              <span className="rounded-lg bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-800">
                                Unsold Rem.: {rec.remaining_quantity} {rec.quantity_unit}
                              </span>
                            )}
                            <span className="rounded-lg bg-amber-50 px-2.5 py-1 font-semibold text-amber-800">
                              Damaged: {rec.damaged_quantity} {rec.quantity_unit}
                            </span>
                            <span className="rounded-lg bg-rose-50 px-2.5 py-1 font-semibold text-rose-800">
                              Wastage: {rec.wastage_quantity} {rec.quantity_unit}
                            </span>
                            {rec.historical_crop_mismatch && (
                              <span className="rounded-lg bg-slate-100 px-2.5 py-1 font-semibold text-slate-700">
                                Prior Crop History (Preserved)
                              </span>
                            )}
                          </div>
                          {rec.notes && <p className="mt-2 text-ink-soft">Note: {rec.notes}</p>}
                        </div>
                      ))}
                    </div>
                  )}
                </GlassCard>
              </div>
            </>
          )}
        </>
      )}
    </div>
  )
}
