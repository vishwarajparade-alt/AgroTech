import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  Bell,
  CalendarCheck,
  CalendarClock,
  Check,
  CheckCircle2,
  CloudSun,
  History,
  Info,
  Layers,
  Lock,
  Pencil,
  Plus,
  RefreshCw,
  SkipForward,
  Sprout,
  Trash2,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import { ProvenanceBadge } from '../../components/dashboard/CropComparisonPanel.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { getWeatherSnapshot } from '../../services/weatherService.js'
import {
  adjustCropSchedule,
  createCustomTask,
  deleteFarmingTask,
  generateCropPlanner,
  getSeasonalPlanners,
  updateFarmingTask,
} from '../../services/seasonalService.js'

const field =
  'w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-sm text-ink placeholder:text-ink-soft/50 shadow-sm focus:border-emerald focus:outline-none'
const label = 'mb-1 block text-xs font-semibold text-ink-soft'

const PRIORITY_BADGE = {
  high: 'bg-danger/10 text-danger border-danger/25',
  medium: 'bg-amber-500/10 text-amber-700 border-amber-500/25 dark:text-amber-300',
  low: 'bg-emerald/10 text-agri border-emerald/25',
}

const STATUS_BADGE = {
  pending: 'bg-sky-500/10 text-sky-700 border-sky-500/25 dark:text-sky-300',
  in_progress: 'bg-indigo-500/15 text-indigo-700 border-indigo-500/30 dark:text-indigo-300',
  completed: 'bg-emerald/15 text-agri border-emerald/30',
  postponed: 'bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300',
  skipped: 'bg-black/10 text-ink-soft border-[var(--app-border)]',
  needs_review: 'bg-danger/10 text-danger border-danger/30',
}

function todayIso() {
  return new Date().toISOString().slice(0, 10)
}

function extractMsg(err, fallback) {
  const d = err?.response?.data?.detail
  if (d && typeof d === 'object' && !Array.isArray(d)) return d.message || fallback
  if (Array.isArray(d)) return d.map((x) => x.msg).join('. ')
  return d || err?.message || fallback
}

export default function SeasonalPlannerPage() {
  const { user, updateUserProfile } = useAuth()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const { showToast } = useToast()

  const [loading, setLoading] = useState(true)
  const [authRequired, setAuthRequired] = useState(false)
  const [dashboardData, setDashboardData] = useState(null)
  const [selectedAllocationId, setSelectedAllocationId] = useState('')
  const [taskScope, setTaskScope] = useState('selected')
  const [activeBucket, setActiveBucket] = useState('today')

  const [sowingDateInput, setSowingDateInput] = useState(todayIso())
  const [growthStageInput, setGrowthStageInput] = useState('')
  const [scheduleReason, setScheduleReason] = useState('')
  const [confirmScheduleAdjust, setConfirmScheduleAdjust] = useState(false)
  const [lastScheduleExplanation, setLastScheduleExplanation] = useState(null)
  const [generating, setGenerating] = useState(false)

  const [weatherSnapshot, setWeatherSnapshot] = useState(null)
  const [notifStatus, setNotifStatus] = useState(() =>
    typeof window !== 'undefined' && 'Notification' in window ? window.Notification.permission : 'unsupported'
  )

  const [showCustomForm, setShowCustomForm] = useState(false)
  const [customDraft, setCustomDraft] = useState({
    title: '',
    description: '',
    recommended_date: todayIso(),
    recommended_end_date: todayIso(),
    growth_stage: '',
    priority: 'medium',
  })

  const [activeActionTaskId, setActiveActionTaskId] = useState(null)
  const [actionMode, setActionMode] = useState('')
  const [actionForm, setActionForm] = useState({
    recommended_date: todayIso(),
    skip_reason: '',
    completion_notes: '',
    observation_note: '',
    title: '',
    description: '',
    priority: 'medium',
    growth_stage: '',
  })

  const applySummaryState = useCallback((data) => {
    setDashboardData(data)
    const allocs = Array.isArray(data?.allocations) ? data.allocations : []
    const activeAllocs = allocs.filter((a) => ['active', 'planned'].includes(a.cropStatus))
    const pool = activeAllocs.length ? activeAllocs : allocs
    setSelectedAllocationId((prev) => {
      if (prev && pool.some((a) => a.id === prev)) return prev
      return pool[0]?.id || ''
    })
  }, [])

  const loadPlanners = useCallback(async () => {
    if (isDailyUse) {
      setDashboardData(null)
      setAuthRequired(false)
      setLoading(false)
      return
    }
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (!user && !hasToken) {
      setAuthRequired(true)
      setLoading(false)
      return
    }
    setLoading(true)
    try {
      const res = await getSeasonalPlanners(undefined, undefined, appMode)
      setAuthRequired(false)
      applySummaryState(res)
    } catch (err) {
      if (err?.response?.status === 401 || err?.response?.status === 403) {
        setAuthRequired(true)
      } else {
        showToast(extractMsg(err, 'Could not load seasonal planners.'), 'error')
      }
    } finally {
      setLoading(false)
    }
  }, [user, applySummaryState, showToast, isDailyUse, appMode])

  useEffect(() => {
    loadPlanners()
  }, [loadPlanners])

  useEffect(() => {
    const loc = [user?.village, user?.district, user?.state].filter(Boolean).join(', ') || user?.weatherLocation
    if (!loc) return undefined
    let active = true
    getWeatherSnapshot({ ...user, weatherLocation: loc })
      .then((snap) => { if (active) setWeatherSnapshot(snap) })
      .catch(() => {})
    return () => { active = false }
  }, [user])

  const allocations = useMemo(() => {
    const list = Array.isArray(dashboardData?.allocations) ? dashboardData.allocations : []
    return list.filter((a) => ['active', 'planned'].includes(a.cropStatus))
  }, [dashboardData])

  const planners = useMemo(() => dashboardData?.planners || [], [dashboardData])
  const selectedAllocation = useMemo(
    () => allocations.find((a) => a.id === selectedAllocationId) || null,
    [allocations, selectedAllocationId]
  )
  const selectedPlanner = useMemo(
    () => planners.find((p) => p.allocation_id === selectedAllocationId) || null,
    [planners, selectedAllocationId]
  )

  useEffect(() => {
    if (selectedPlanner) {
      setSowingDateInput(selectedPlanner.sowing_date || todayIso())
      setGrowthStageInput(selectedPlanner.current_growth_stage || '')
    } else if (selectedAllocation) {
      setSowingDateInput(selectedAllocation.sowingDate || selectedAllocation.plantingDate || todayIso())
      setGrowthStageInput(selectedAllocation.currentGrowthStage || '')
    }
    setConfirmScheduleAdjust(false)
  }, [selectedAllocation, selectedPlanner])

  const handleGeneratePlanner = async () => {
    if (!selectedAllocationId) {
      showToast('Add a crop allocation in Farm Profile first.', 'error')
      return
    }
    if (!sowingDateInput) {
      showToast('Select a valid sowing / planting date (YYYY-MM-DD).', 'error')
      return
    }
    setGenerating(true)
    try {
      const res = await generateCropPlanner({
        allocation_id: selectedAllocationId,
        sowing_date: sowingDateInput,
        expected_harvest_date: selectedAllocation?.expectedHarvestDate || undefined,
        current_growth_stage: growthStageInput || undefined,
        actual_weather: weatherSnapshot?.current || undefined,
        weather_forecast: weatherSnapshot?.forecast || undefined,
        weather_source: weatherSnapshot?.source || undefined,
        confirmed: Boolean(selectedPlanner),
      }, appMode)
      applySummaryState({ ...dashboardData, ...res })
      if (res.schedule_explanation) setLastScheduleExplanation(res.schedule_explanation)
      if (user) {
        updateUserProfile({
          ...user,
          seasonalPlan: { ...user.seasonalPlan, planners: Object.fromEntries((res.planners || []).map((p) => [p.allocation_id, p])) },
        })
      }
      showToast(`Seasonal planner ready for ${res.planner?.crop_name}.`, 'success')
    } catch (err) {
      const detail = err?.response?.data?.detail
      if (err?.response?.status === 409 && detail?.code === 'CONFIRMATION_REQUIRED') {
        showToast('Use the Schedule Adjustment confirmation below to update an existing planner.', 'error')
      } else {
        showToast(extractMsg(err, 'Could not generate crop planner.'), 'error')
      }
    } finally {
      setGenerating(false)
    }
  }

  const handleAdjustSchedule = async (e) => {
    e.preventDefault()
    if (!selectedAllocationId || !selectedPlanner) return
    if (!confirmScheduleAdjust) {
      showToast('Please tick the confirmation checkbox before shifting future tasks.', 'error')
      return
    }
    setGenerating(true)
    try {
      const res = await adjustCropSchedule(selectedAllocationId, {
        sowing_date: sowingDateInput,
        expected_harvest_date: selectedAllocation?.expectedHarvestDate || undefined,
        current_growth_stage: growthStageInput || undefined,
        actual_weather: weatherSnapshot?.current || undefined,
        weather_forecast: weatherSnapshot?.forecast || undefined,
        weather_source: weatherSnapshot?.source || undefined,
        confirmed: true,
        reason: scheduleReason.trim() || undefined,
      }, appMode)
      applySummaryState({ ...dashboardData, ...res })
      setLastScheduleExplanation(res.schedule_explanation)
      setConfirmScheduleAdjust(false)
      setScheduleReason('')
      showToast('Schedule recalculated. Completed history and custom tasks preserved.', 'success')
    } catch (err) {
      showToast(extractMsg(err, 'Could not recalculate schedule.'), 'error')
    } finally {
      setGenerating(false)
    }
  }

  const handleCreateCustomTask = async (e) => {
    e.preventDefault()
    if (!selectedAllocationId || !customDraft.title.trim()) {
      showToast('Select a crop allocation and enter a task title.', 'error')
      return
    }
    try {
      const res = await createCustomTask({
        allocation_id: selectedAllocationId,
        title: customDraft.title.trim(),
        description: customDraft.description.trim(),
        recommended_date: customDraft.recommended_date,
        recommended_end_date: customDraft.recommended_end_date || customDraft.recommended_date,
        growth_stage: customDraft.growth_stage.trim() || undefined,
        priority: customDraft.priority,
      }, appMode)
      applySummaryState({ ...dashboardData, ...res })
      setShowCustomForm(false)
      setCustomDraft({
        title: '',
        description: '',
        recommended_date: todayIso(),
        recommended_end_date: todayIso(),
        growth_stage: '',
        priority: 'medium',
      })
      showToast('Custom farming task added.', 'success')
    } catch (err) {
      showToast(extractMsg(err, 'Could not add custom task.'), 'error')
    }
  }

  const openTaskAction = (task, mode) => {
    setActiveActionTaskId(task.id)
    setActionMode(mode)
    setActionForm({
      recommended_date: task.recommended_date || todayIso(),
      skip_reason: task.skip_reason || '',
      completion_notes: task.completion_notes || '',
      observation_note: '',
      title: task.title || '',
      description: task.description || '',
      priority: task.priority || 'medium',
      growth_stage: task.growth_stage || '',
    })
  }

  const submitTaskAction = async (task, overrides = {}) => {
    try {
      const res = await updateFarmingTask(task.id, overrides, appMode)
      applySummaryState({ ...dashboardData, ...res })
      setActiveActionTaskId(null)
      setActionMode('')
      showToast('Farming task updated.', 'success')
    } catch (err) {
      showToast(extractMsg(err, 'Could not update task.'), 'error')
    }
  }

  const handleDeleteTask = async (taskId) => {
    try {
      const res = await deleteFarmingTask(taskId, appMode)
      applySummaryState({ ...dashboardData, ...res })
      showToast('Custom task removed.', 'success')
    } catch (err) {
      showToast(extractMsg(err, 'Could not delete task.'), 'error')
    }
  }

  const requestBrowserNotifications = async () => {
    if (typeof window === 'undefined' || !('Notification' in window)) {
      setNotifStatus('unsupported')
      return
    }
    try {
      const permission = await window.Notification.requestPermission()
      setNotifStatus(permission)
      if (permission === 'granted') {
        const count = dashboardData?.counts?.today ?? 0
        new window.Notification('AgroTech AI Farming Tasks', {
          body: count > 0
            ? `You have ${count} task(s) scheduled today while this app stays open.`
            : 'In-app task reminders enabled while the web application is open.',
        })
      }
    } catch {
      // Ignore permission rejection cleanly
    }
  }

  if (loading) return <PageLoader label="Loading your crop seasonal planners & daily tasks…" />

  if (isDailyUse) {
    return (
      <div className="mx-auto max-w-xl py-10">
        <GlassCard className="p-8 text-center">
          <span className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-amber-500/15 text-amber-600">
            <Lock className="h-7 w-7" />
          </span>
          <h2 className="font-display text-xl font-bold text-ink">Seasonal Planner Requires My Farm Mode</h2>
          <p className="mt-2 text-sm text-ink-soft">
            Crop-specific seasonal planners and private daily farming tasks stay isolated from Daily Use mode.
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <button
              type="button"
              onClick={() => setAppMode(APP_MODES.MY_FARM)}
              className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow"
            >
              Switch to My Farm
            </button>
          </div>
        </GlassCard>
      </div>
    )
  }

  if (authRequired) {
    return (
      <div className="mx-auto max-w-xl py-10">
        <GlassCard className="p-8 text-center">
          <span className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald/10 text-agri">
            <Lock className="h-7 w-7" />
          </span>
          <h2 className="font-display text-xl font-bold text-ink">Sign in to manage your Seasonal Planners</h2>
          <p className="mt-2 text-sm text-ink-soft">
            Crop-wise cultivation stages, daily tasks, and field observations are tied to your private farm allocations.
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <Link to="/login" className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow">
              Log In
            </Link>
          </div>
        </GlassCard>
      </div>
    )
  }

  const counts = dashboardData?.counts || { active_planners: 0, today: 0, weekly: 0, overdue: 0, upcoming: 0, in_progress: 0, needs_review: 0, completed: 0, skipped: 0 }
  const bucketMap = {
    today: dashboardData?.today_tasks || [],
    weekly: dashboardData?.weekly_tasks || [],
    in_progress: dashboardData?.in_progress_tasks || [],
    overdue: dashboardData?.overdue_tasks || [],
    upcoming: dashboardData?.upcoming_tasks || [],
    needs_review: dashboardData?.needs_review_tasks || [],
    completed: dashboardData?.completed_tasks || [],
    skipped: dashboardData?.skipped_tasks || [],
  }
  const calendarDays = Array.isArray(dashboardData?.calendar_days) ? dashboardData.calendar_days : []
  const cropChangeNotices = Array.isArray(dashboardData?.crop_change_notices) ? dashboardData.crop_change_notices : []
  const visibleTasksRaw = bucketMap[activeBucket] || []
  const visibleTasks =
    taskScope === 'selected' && selectedAllocationId
      ? visibleTasksRaw.filter((t) => t.allocation_id === selectedAllocationId)
      : visibleTasksRaw

  const progressList = dashboardData?.crop_progress || []
  const scheduleHistory = dashboardData?.scheduleHistory || []

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Session 6 · Seasonal Lifecycle & Daily Operations"
        title="Multi-Crop Seasonal Planner & Daily Tasks"
        description="Independent crop-specific lifecycles, daily and weekly farming calendars, observed vs. forecast weather context, and crop-change review protection."
        action={
          <div className="flex flex-wrap gap-2">
            {notifStatus !== 'unsupported' && (
              <button
                type="button"
                onClick={requestBrowserNotifications}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
              >
                <Bell className="h-3.5 w-3.5 text-agri" />
                {notifStatus === 'granted' ? 'In-App Reminders Enabled' : 'Enable Browser Reminders'}
              </button>
            )}
            <button
              type="button"
              onClick={loadPlanners}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink hover:text-agri"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </button>
          </div>
        }
      />

      {/* Task Counts Overview */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatsCard icon={Layers} label="Active Crop Planners" value={String(counts.active_planners)} tone="from-emerald to-forest" />
        <StatsCard icon={CalendarCheck} label="Today / This Week" value={`${counts.today} / ${counts.weekly ?? 0}`} tone="from-sky to-emerald" />
        <StatsCard icon={AlertTriangle} label="Overdue / Review" value={`${counts.overdue} / ${counts.needs_review ?? 0}`} tone="from-wheat to-earth" />
        <StatsCard icon={CheckCircle2} label="Completed Tasks" value={String(counts.completed)} tone="from-agri to-emerald" />
      </div>

      {/* Session 4 Crop-Change Review Notices */}
      {cropChangeNotices.length > 0 && (
        <GlassCard className="border border-amber-500/35 bg-amber-500/5 p-4">
          <div className="flex items-start gap-3 text-xs">
            <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <p className="font-bold text-ink">
                Crop Change Review Notice — Historical Completed Tasks Preserved
              </p>
              <p className="text-ink-soft">
                Pending tasks from approved crop changes are flagged under <strong>Needs Review</strong> and are never silently transferred to a different crop.
              </p>
              {cropChangeNotices.slice(0, 3).map((n, idx) => (
                <p key={`${n.proposal_id || idx}`} className="text-ink">
                  • {n.from_crop} → {n.to_crop} ({n.flagged_pending_tasks ?? 0} pending task(s) flagged for review)
                </p>
              ))}
            </div>
          </div>
        </GlassCard>
      )}

      {/* Allocation / Independent Planner Generator */}
      <GlassCard className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-wide text-agri">Independent Crop Allocations</p>
            <h2 className="font-display text-lg font-bold text-ink">Select or initialize a crop seasonal planner</h2>
          </div>
          <Link to="/profile" className="text-xs font-semibold text-agri underline">
            Manage allocations in Farm Profile
          </Link>
        </div>

        {allocations.length === 0 ? (
          <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-5 text-center text-sm text-ink-soft">
            No active or planned crop allocations found. Add a crop allocation in{' '}
            <Link to="/profile" className="font-semibold text-agri underline">Farm Profile</Link> first so each planner stays tied to your real land &amp; plot.
          </div>
        ) : (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap gap-2">
              {allocations.map((alloc) => {
                const hasPlanner = planners.some((p) => p.allocation_id === alloc.id)
                const isSelected = selectedAllocationId === alloc.id
                return (
                  <button
                    key={alloc.id}
                    type="button"
                    onClick={() => setSelectedAllocationId(alloc.id)}
                    className={`rounded-xl border px-3.5 py-2 text-left text-xs transition ${
                      isSelected
                        ? 'border-emerald bg-emerald/15 text-ink ring-1 ring-emerald/30'
                        : 'border-[var(--app-border)] bg-[var(--app-surface)] text-ink hover:border-emerald/40'
                    }`}
                  >
                    <p className="font-bold">
                      {alloc.cropName}
                      {alloc.variety ? ` (${alloc.variety})` : ''} · {alloc.allocatedAcres} ac
                    </p>
                    <p className="text-[10px] text-ink-soft">
                      {alloc.plotName ? `${alloc.plotName} · ` : ''}
                      {hasPlanner ? 'Planner active ✓' : 'Needs sowing date setup'}
                    </p>
                  </button>
                )
              })}
            </div>

            {selectedAllocation && (
              <div className="grid grid-cols-1 gap-4 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4 lg:grid-cols-4">
                <div>
                  <label className={label}>Sowing / Cycle Start Date *</label>
                  <input
                    type="date"
                    value={sowingDateInput}
                    onChange={(e) => setSowingDateInput(e.target.value)}
                    className={field}
                  />
                </div>
                <div>
                  <label className={label}>Current Growth Stage</label>
                  <input
                    value={growthStageInput}
                    onChange={(e) => setGrowthStageInput(e.target.value)}
                    placeholder={selectedPlanner?.stages?.[0]?.name || 'e.g. Vegetative Growth'}
                    className={field}
                  />
                </div>
                <div>
                  <p className={label}>Allocation Context</p>
                  <p className="text-xs text-ink">
                    {selectedAllocation.allocatedAcres} acres · {selectedAllocation.plotName || 'Farm-level'}
                  </p>
                  <p className="mt-0.5 text-[11px] text-ink-soft">
                    Irrigation: {selectedAllocation.irrigationMethod || selectedAllocation.irrigationInfo || user?.irrigationFacilities || 'Unset'}
                  </p>
                </div>
                <div className="flex items-end">
                  {!selectedPlanner ? (
                    <button
                      type="button"
                      disabled={generating}
                      onClick={handleGeneratePlanner}
                      className="w-full rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2.5 text-xs font-semibold text-white shadow-glow disabled:opacity-60"
                    >
                      {generating ? 'Generating…' : 'Generate Crop Planner'}
                    </button>
                  ) : (
                    <div className="text-xs text-agri font-semibold">
                      Expected Harvest Window:<br />
                      <span className="text-ink">{selectedPlanner.expected_harvest_start} to {selectedPlanner.expected_harvest_end}</span>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Schedule Adjustment & Confirmation when planner already exists */}
            {selectedPlanner && (
              <form onSubmit={handleAdjustSchedule} className="rounded-xl border border-emerald/25 bg-emerald/5 p-4 space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-bold text-ink">
                    Adjust Sowing Date or Growth Stage ({selectedPlanner.crop_name})
                  </p>
                  <span className="text-[11px] text-ink-soft">Preserves completed tasks &amp; custom tasks without duplicating</span>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <input
                    value={scheduleReason}
                    onChange={(e) => setScheduleReason(e.target.value)}
                    placeholder="Reason for schedule adjustment (optional, e.g. Monsoon delay)"
                    className={field}
                  />
                  <label className="flex items-center gap-2 font-semibold text-ink cursor-pointer">
                    <input
                      type="checkbox"
                      checked={confirmScheduleAdjust}
                      onChange={(e) => setConfirmScheduleAdjust(e.target.checked)}
                      className="h-4 w-4 accent-emerald"
                    />
                    Confirm shifting pending future tasks while keeping completed history
                  </label>
                </div>
                <button
                  type="submit"
                  disabled={generating || !confirmScheduleAdjust}
                  className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
                >
                  {generating ? 'Recalculating…' : 'Recalculate Schedule'}
                </button>
              </form>
            )}

            {lastScheduleExplanation && (
              <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-xs text-ink">
                <strong>Schedule Adjustment Note:</strong> {lastScheduleExplanation.summary}
              </div>
            )}
          </div>
        )}
      </GlassCard>

      {/* Weather Advisory + Crop Lifecycle Stages */}
      {selectedPlanner && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <GlassCard className="p-5 lg:col-span-2">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] pb-3">
              <div>
                <h3 className="font-display text-base font-bold text-ink">
                  {selectedPlanner.crop_name} Cultivation Lifecycle ({selectedPlanner.duration_label})
                </h3>
                <p className="text-xs text-ink-soft">
                  Sowing: {selectedPlanner.sowing_date} · Plot: {selectedPlanner.plot_name || 'Farm-level'}
                </p>
              </div>
              <ProvenanceBadge provenance={selectedPlanner.in_catalog ? 'verified_reference' : 'estimate'} />
            </div>
            <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {(selectedPlanner.stages || []).map((st, idx) => (
                <div
                  key={st.id}
                  className={`rounded-xl border p-3 text-xs ${
                    st.name === selectedPlanner.current_growth_stage
                      ? 'border-emerald bg-emerald/10'
                      : 'border-[var(--app-border)] bg-[var(--app-surface)]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-ink">
                      {idx + 1}. {st.name}
                    </span>
                    <span className="text-[10px] font-semibold text-ink-soft">
                      {st.start_date} – {st.end_date}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-ink-soft">{st.goal}</p>
                </div>
              ))}
            </div>
          </GlassCard>

          <GlassCard className="p-5 space-y-4">
            <div>
              <h3 className="font-display text-base font-bold text-ink">Crop-Wise Progress</h3>
              <div className="mt-3 space-y-3">
                {progressList.map((cp) => (
                  <div key={cp.allocation_id} className="rounded-xl bg-[var(--app-surface)] p-3 text-xs">
                    <div className="flex justify-between font-bold text-ink">
                      <span>{cp.crop_name}{cp.plot_name ? ` · ${cp.plot_name}` : ''}</span>
                      <span className="text-agri">{cp.progress_pct}%</span>
                    </div>
                    <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-black/10 dark:bg-white/10">
                      <div className="h-full bg-gradient-to-r from-emerald to-forest" style={{ width: `${cp.progress_pct}%` }} />
                    </div>
                    <p className="mt-1 text-[11px] text-ink-soft">
                      Stage: {cp.current_growth_stage} · {cp.completed_count}/{cp.total_count} tasks done
                    </p>
                    {cp.next_milestone && (
                      <p className="mt-0.5 text-[11px] text-agri">
                        Next: {cp.next_milestone.title} ({cp.next_milestone.recommended_date})
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {weatherSnapshot ? (
              <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3 text-xs space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 font-bold text-ink">
                    <CloudSun className="h-4 w-4 text-agri" /> Weather Context ({weatherSnapshot.location})
                  </span>
                  <span className="text-[10px] font-semibold uppercase text-ink-soft">
                    {weatherSnapshot.source || 'Open-Meteo'}
                  </span>
                </div>
                {weatherSnapshot.current && (
                  <p className="text-[11px] text-ink">
                    <strong>Observed Now:</strong> {weatherSnapshot.current.temp}°C · {weatherSnapshot.current.condition || 'Current observation'} · Rain {weatherSnapshot.current.precipitation ?? 0} mm
                  </p>
                )}
                {weatherSnapshot.forecast?.length > 0 && (
                  <p className="text-[11px] text-ink-soft">
                    <strong>Provisional Forecast:</strong> Next {weatherSnapshot.forecast[0]?.day} · High {weatherSnapshot.forecast[0]?.temp}°C · Rain chance {weatherSnapshot.forecast[0]?.rain ?? 0}%. Forecasts are advisory, not guaranteed.
                  </p>
                )}
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-[var(--app-border)] p-3 text-[11px] text-ink-soft">
                Weather context unavailable — add your village/district in Profile to connect live weather advisories (no weather alerts are fabricated).
              </div>
            )}
          </GlassCard>
        </div>
      )}

      {/* Daily Farming Task Manager */}
      <GlassCard className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-4">
          <div className="flex flex-wrap items-center gap-2">
            {[
              ['today', `Today (${counts.today})`],
              ['weekly', `This Week (${counts.weekly ?? 0})`],
              ['in_progress', `In Progress (${counts.in_progress ?? 0})`],
              ['overdue', `Overdue (${counts.overdue})`],
              ['upcoming', `Upcoming (${counts.upcoming})`],
              ['needs_review', `Needs Review (${counts.needs_review ?? 0})`],
              ['completed', `Completed (${counts.completed})`],
              ['skipped', `Skipped (${counts.skipped})`],
              ['calendar', '14-Day Calendar'],
            ].map(([id, text]) => (
              <button
                key={id}
                type="button"
                onClick={() => setActiveBucket(id)}
                className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                  activeBucket === id
                    ? 'bg-gradient-to-r from-emerald to-forest text-white shadow-sm'
                    : 'border border-[var(--app-border)] bg-[var(--app-surface)] text-ink hover:border-emerald/40'
                }`}
              >
                {text}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={taskScope}
              onChange={(e) => setTaskScope(e.target.value)}
              className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs font-semibold text-ink"
            >
              <option value="selected">Selected crop only</option>
              <option value="all">All active crops</option>
            </select>
            {selectedAllocationId && (
              <button
                type="button"
                onClick={() => setShowCustomForm((s) => !s)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-emerald/40 bg-emerald/10 px-3.5 py-1.5 text-xs font-semibold text-agri hover:bg-emerald/15"
              >
                <Plus className="h-3.5 w-3.5" /> Add Custom Task
              </button>
            )}
          </div>
        </div>

        {showCustomForm && (
          <form onSubmit={handleCreateCustomTask} className="mt-4 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4 space-y-3">
            <p className="font-display text-sm font-bold text-ink">
              Add Custom Farming Task ({selectedAllocation?.cropName})
            </p>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label className={label}>Task Title *</label>
                <input
                  value={customDraft.title}
                  onChange={(e) => setCustomDraft((p) => ({ ...p, title: e.target.value }))}
                  placeholder="e.g. Clean drip filter & flush laterals"
                  className={field}
                  required
                />
              </div>
              <div>
                <label className={label}>Recommended Date *</label>
                <input
                  type="date"
                  value={customDraft.recommended_date}
                  onChange={(e) => setCustomDraft((p) => ({ ...p, recommended_date: e.target.value, recommended_end_date: e.target.value }))}
                  className={field}
                  required
                />
              </div>
              <div>
                <label className={label}>Priority</label>
                <select
                  value={customDraft.priority}
                  onChange={(e) => setCustomDraft((p) => ({ ...p, priority: e.target.value }))}
                  className={field}
                >
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
              </div>
              <div className="sm:col-span-2 lg:col-span-3">
                <label className={label}>Description / Notes</label>
                <input
                  value={customDraft.description}
                  onChange={(e) => setCustomDraft((p) => ({ ...p, description: e.target.value }))}
                  placeholder="Task instructions or field inspection focus"
                  className={field}
                />
              </div>
            </div>
            <div className="flex gap-2">
              <button type="submit" className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white">
                Save Custom Task
              </button>
              <button type="button" onClick={() => setShowCustomForm(false)} className="rounded-xl border border-[var(--app-border)] px-4 py-2 text-xs font-semibold text-ink-soft">
                Cancel
              </button>
            </div>
          </form>
        )}

        <div className="mt-4 space-y-3">
          {activeBucket === 'calendar' ? (
            calendarDays.length === 0 ? (
              <div className="rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
                No tasks scheduled inside the upcoming 14-day multi-crop calendar window.
              </div>
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {calendarDays.map((day) => {
                  const dayTasks = taskScope === 'selected' && selectedAllocationId
                    ? day.tasks.filter((t) => t.allocation_id === selectedAllocationId)
                    : day.tasks
                  if (!dayTasks.length) return null
                  return (
                    <div key={day.date} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5 text-xs space-y-2">
                      <p className="font-bold text-ink border-b border-[var(--app-border)] pb-1">{day.date}</p>
                      {dayTasks.map((dt) => (
                        <div key={dt.id} className="flex items-center justify-between gap-2">
                          <span className="font-medium text-ink">
                            {dt.crop_name}: {dt.title}
                          </span>
                          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${STATUS_BADGE[dt.status] || STATUS_BADGE.pending}`}>
                            {dt.status.replace(/_/g, ' ')}
                          </span>
                        </div>
                      ))}
                    </div>
                  )
                })}
              </div>
            )
          ) : visibleTasks.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
              No tasks in this category right now.
            </div>
          ) : (
            visibleTasks.map((task) => {
              const isActionOpen = activeActionTaskId === task.id
              return (
                <div key={task.id} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Sprout className="h-4 w-4 text-agri" />
                        <span className="font-display text-sm font-bold text-ink">{task.title}</span>
                        <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${PRIORITY_BADGE[task.priority] || PRIORITY_BADGE.medium}`}>
                          {task.priority}
                        </span>
                        <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${STATUS_BADGE[task.status] || STATUS_BADGE.pending}`}>
                          {task.status.replace(/_/g, ' ')}
                        </span>
                        {task.is_overdue && (
                          <span className="rounded-full border border-danger/30 bg-danger/10 px-2 py-0.5 text-[10px] font-bold uppercase text-danger">
                            Overdue
                          </span>
                        )}
                        <ProvenanceBadge provenance={task.provenance} />
                      </div>
                      <p className="text-xs font-semibold text-agri">
                        {task.crop_name}
                        {task.variety ? ` (${task.variety})` : ''} · {task.plot_name || 'Farm-level'}
                        {task.allocated_acres ? ` · ${task.allocated_acres} ac` : ''} · Stage: {task.growth_stage}
                      </p>
                      <p className="text-xs text-ink-soft">
                        Scheduled: <strong>{task.recommended_date}</strong>
                        {task.recommended_end_date && task.recommended_end_date !== task.recommended_date ? ` to ${task.recommended_end_date}` : ''}
                        {task.postponed_from ? ` (postponed from ${task.postponed_from})` : ''}
                        {task.completed_at ? ` · Completed: ${String(task.completed_at).slice(0, 10)}` : ''}
                      </p>
                      {task.review_reason && (
                        <p className="rounded-lg bg-danger/10 px-2.5 py-1.5 text-[11px] font-medium text-danger">
                          Review needed: {task.review_reason}
                        </p>
                      )}
                      {task.description && <p className="text-xs text-ink leading-relaxed">{task.description}</p>}
                      {task.weather_note && (
                        <p className="rounded-lg bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-800 dark:text-amber-200">
                          {task.weather_note}
                        </p>
                      )}
                      {task.completion_notes && (
                        <p className="text-[11px] text-agri">
                          <strong>Completion notes:</strong> {task.completion_notes}
                        </p>
                      )}
                      {task.skip_reason && (
                        <p className="text-[11px] text-ink-soft">
                          <strong>Skip reason:</strong> {task.skip_reason}
                        </p>
                      )}
                      {Array.isArray(task.observations) && task.observations.length > 0 && (
                        <div className="mt-1 space-y-1">
                          {task.observations.map((obs) => (
                            <p key={obs.id} className="text-[11px] text-ink-soft">
                              Observation ({obs.recorded_at?.slice(0, 10)}): {obs.note}
                            </p>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      {task.status !== 'completed' && (
                        <>
                          {task.status !== 'in_progress' && task.status !== 'skipped' && (
                            <button
                              type="button"
                              onClick={() => submitTaskAction(task, { status: 'in_progress' })}
                              className="inline-flex items-center gap-1 rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-1.5 text-xs font-semibold text-indigo-700 dark:text-indigo-300"
                            >
                              Start Task
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => openTaskAction(task, 'complete')}
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald/15 px-2.5 py-1.5 text-xs font-semibold text-agri hover:bg-emerald/25"
                          >
                            <Check className="h-3.5 w-3.5" /> Complete
                          </button>
                          <button
                            type="button"
                            onClick={() => openTaskAction(task, 'postpone')}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-2.5 py-1.5 text-xs font-semibold text-ink hover:border-emerald/40"
                          >
                            <CalendarClock className="h-3.5 w-3.5" /> Postpone
                          </button>
                          <button
                            type="button"
                            onClick={() => openTaskAction(task, 'skip')}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-2.5 py-1.5 text-xs font-semibold text-ink-soft hover:text-ink"
                          >
                            <SkipForward className="h-3.5 w-3.5" /> Skip
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        onClick={() => openTaskAction(task, 'edit')}
                        className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-2.5 py-1.5 text-xs font-semibold text-ink hover:border-emerald/40"
                      >
                        <Pencil className="h-3.5 w-3.5" /> Edit / Observe
                      </button>
                      {task.task_type === 'custom' && (
                        <button
                          type="button"
                          onClick={() => handleDeleteTask(task.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-danger/30 px-2.5 py-1.5 text-xs font-semibold text-danger hover:bg-danger/10"
                        >
                          <Trash2 className="h-3.5 w-3.5" /> Delete
                        </button>
                      )}
                    </div>
                  </div>

                  {isActionOpen && (
                    <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 space-y-2.5 text-xs">
                      {actionMode === 'complete' && (
                        <>
                          <label className={label}>Completion Notes &amp; Field Observation (Optional)</label>
                          <input
                            value={actionForm.completion_notes}
                            onChange={(e) => setActionForm((p) => ({ ...p, completion_notes: e.target.value }))}
                            placeholder="e.g. Irrigated evenly for 3 hours, moisture looks good"
                            className={field}
                          />
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                submitTaskAction(task, {
                                  status: 'completed',
                                  completion_notes: actionForm.completion_notes,
                                  observation_note: actionForm.observation_note || undefined,
                                })
                              }
                              className="rounded-lg bg-gradient-to-r from-emerald to-forest px-3.5 py-1.5 font-semibold text-white"
                            >
                              Mark Completed
                            </button>
                            <button type="button" onClick={() => setActiveActionTaskId(null)} className="rounded-lg border border-[var(--app-border)] px-3 py-1.5 text-ink-soft">
                              Cancel
                            </button>
                          </div>
                        </>
                      )}

                      {actionMode === 'postpone' && (
                        <>
                          <label className={label}>New Target Date *</label>
                          <input
                            type="date"
                            value={actionForm.recommended_date}
                            onChange={(e) => setActionForm((p) => ({ ...p, recommended_date: e.target.value }))}
                            className={field}
                          />
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                submitTaskAction(task, {
                                  status: 'postponed',
                                  recommended_date: actionForm.recommended_date,
                                })
                              }
                              className="rounded-lg bg-amber-600 px-3.5 py-1.5 font-semibold text-white"
                            >
                              Save Postponed Date
                            </button>
                            <button type="button" onClick={() => setActiveActionTaskId(null)} className="rounded-lg border border-[var(--app-border)] px-3 py-1.5 text-ink-soft">
                              Cancel
                            </button>
                          </div>
                        </>
                      )}

                      {actionMode === 'skip' && (
                        <>
                          <label className={label}>Reason for Skipping *</label>
                          <input
                            value={actionForm.skip_reason}
                            onChange={(e) => setActionForm((p) => ({ ...p, skip_reason: e.target.value }))}
                            placeholder="e.g. Heavy rain already moistened the field"
                            className={field}
                          />
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                submitTaskAction(task, {
                                  status: 'skipped',
                                  skip_reason: actionForm.skip_reason,
                                })
                              }
                              className="rounded-lg bg-slate-700 px-3.5 py-1.5 font-semibold text-white"
                            >
                              Skip with Reason
                            </button>
                            <button type="button" onClick={() => setActiveActionTaskId(null)} className="rounded-lg border border-[var(--app-border)] px-3 py-1.5 text-ink-soft">
                              Cancel
                            </button>
                          </div>
                        </>
                      )}

                      {actionMode === 'edit' && (
                        <div className="grid gap-2.5 sm:grid-cols-2">
                          <div>
                            <label className={label}>Task Title</label>
                            <input value={actionForm.title} onChange={(e) => setActionForm((p) => ({ ...p, title: e.target.value }))} className={field} />
                          </div>
                          <div>
                            <label className={label}>Target Date</label>
                            <input type="date" value={actionForm.recommended_date} onChange={(e) => setActionForm((p) => ({ ...p, recommended_date: e.target.value }))} className={field} />
                          </div>
                          <div className="sm:col-span-2">
                            <label className={label}>Log Field Observation</label>
                            <input
                              value={actionForm.observation_note}
                              onChange={(e) => setActionForm((p) => ({ ...p, observation_note: e.target.value }))}
                              placeholder="Record pest check, moisture depth, leaf health..."
                              className={field}
                            />
                          </div>
                          <div className="sm:col-span-2 flex gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                submitTaskAction(task, {
                                  title: actionForm.title,
                                  recommended_date: actionForm.recommended_date,
                                  observation_note: actionForm.observation_note || undefined,
                                })
                              }
                              className="rounded-lg bg-gradient-to-r from-emerald to-forest px-3.5 py-1.5 font-semibold text-white"
                            >
                              Save Changes
                            </button>
                            <button type="button" onClick={() => setActiveActionTaskId(null)} className="rounded-lg border border-[var(--app-border)] px-3 py-1.5 text-ink-soft">
                              Cancel
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )
            })
          )}
        </div>
      </GlassCard>

      {scheduleHistory.length > 0 && (
        <GlassCard className="p-5">
          <div className="flex items-center gap-2 mb-3">
            <History className="h-4 w-4 text-agri" />
            <h3 className="font-display text-sm font-bold text-ink">Schedule Adjustment History</h3>
          </div>
          <div className="space-y-2 text-xs">
            {scheduleHistory.slice(0, 5).map((item) => (
              <div key={item.id} className="rounded-xl bg-[var(--app-surface)] px-3.5 py-2.5">
                <p className="font-semibold text-ink">{item.summary}</p>
                <p className="text-[11px] text-ink-soft">
                  {new Date(item.recorded_at).toLocaleString()}
                  {item.reason ? ` · Reason: ${item.reason}` : ''}
                </p>
              </div>
            ))}
          </div>
        </GlassCard>
      )}

      <div className="flex items-start gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 text-xs text-ink-soft">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-agri" />
        <p>{dashboardData?.reminders_note}</p>
      </div>
    </div>
  )
}
