import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  Bug,
  CalendarCheck,
  CloudSun,
  Compass,
  Droplets,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Sprout,
  Tractor,
  Wheat,
  Wind,
} from 'lucide-react'
import ProgressRing from '../shared/ProgressRing.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import { getCurrentWeather } from '../../services/weatherService.js'
import { getFarmDashboardSummary } from '../../services/farmerService.js'
import { getSeasonalPlanners } from '../../services/seasonalService.js'
import { getDiseaseHistory } from '../../services/diseaseService.js'
import { getHarvestPlanners } from '../../services/harvestService.js'

function deriveWeatherAdvisory(weather, lang) {
  if (!weather) return null
  const rain = Number(weather.rainChance ?? weather.rain_chance ?? 0)
  const wind = Number(weather.wind ?? 0)
  const temp = Number(weather.temperature ?? weather.temp ?? 0)

  if (rain >= 60) {
    return {
      tone: 'warning',
      text:
        lang === 'mr'
          ? `पावसाची शक्यता ${rain}% आहे — फवारणी व खते देणे पुढे ढकला आणि शेतात निचरा तपासा.`
          : lang === 'hi'
          ? `बारिश की संभावना ${rain}% है — छिड़काव और खाद डालना टालें व खेत में जल निकासी जांचें।`
          : `Rain chance is ${rain}% — delay foliar sprays or fertilizer top-dressing and check field drainage.`,
    }
  }
  if (wind >= 25) {
    return {
      tone: 'warning',
      text:
        lang === 'mr'
          ? `वाऱ्याचा वेग ${wind} km/h आहे — फवारणी करताना ड्रीफ्ट होऊ शकतो, शांत वेळ निवडा.`
          : lang === 'hi'
          ? `हवा की गति ${wind} km/h है — छिड़काव में बहाव हो सकता है, शांत समय चुनें।`
          : `Wind is ${wind} km/h — hold pesticide spraying until calmer morning/evening conditions.`,
    }
  }
  if (temp >= 38) {
    return {
      tone: 'warning',
      text:
        lang === 'mr'
          ? `उच्च तापमान (${Math.round(temp)}°C) — ओलावा टिकवण्यासाठी सकाळी किंवा संध्याकाळी सिंचन करा.`
          : lang === 'hi'
          ? `उच्च तापमान (${Math.round(temp)}°C) — नमी बनाए रखने के लिए सुबह या शाम सिंचाई करें।`
          : `High heat (${Math.round(temp)}°C) — schedule irrigation early morning or evening to reduce evaporation.`,
    }
  }
  return {
    tone: 'ok',
    text:
      lang === 'mr'
        ? 'सध्याच्या हवामान नोंदीनुसार तीव्र हवामान इशारा नाही.'
        : lang === 'hi'
        ? 'वर्तमान मौसम आंकड़ों के अनुसार कोई गंभीर मौसम चेतावनी नहीं है।'
        : 'No severe weather alert in current forecast data.',
  }
}

export default function RightPanel() {
  const { user } = useAuth()
  const { lang } = useLanguage()
  const { isDailyUse, setAppMode } = useAppMode()
  const navigate = useNavigate()

  const [weather, setWeather] = useState(null)
  const [weatherLoading, setWeatherLoading] = useState(false)
  const [farmSummary, setFarmSummary] = useState(null)
  const [seasonalSummary, setSeasonalSummary] = useState(null)
  const [diseaseRecords, setDiseaseRecords] = useState([])
  const [harvestSummary, setHarvestSummary] = useState(null)
  const [signalsLoading, setSignalsLoading] = useState(false)
  const [signalsError, setSignalsError] = useState('')

  useEffect(() => {
    let active = true
    setWeatherLoading(true)
    getCurrentWeather(user)
      .then((data) => {
        if (active) setWeather(data)
      })
      .catch(() => {
        if (active) setWeather(null)
      })
      .finally(() => {
        if (active) setWeatherLoading(false)
      })
    return () => {
      active = false
    }
  }, [user])

  const loadFarmSignals = useCallback(async () => {
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (isDailyUse || (!user && !hasToken)) {
      setFarmSummary(null)
      setSeasonalSummary(null)
      setDiseaseRecords([])
      setHarvestSummary(null)
      setSignalsError('')
      setSignalsLoading(false)
      return
    }

    setSignalsLoading(true)
    setSignalsError('')
    try {
      const [summaryRes, seasonalRes, diseaseRes, harvestRes] = await Promise.all([
        getFarmDashboardSummary(),
        getSeasonalPlanners().catch(() => null),
        getDiseaseHistory({ limit: 4 }).catch(() => null),
        getHarvestPlanners().catch(() => null),
      ])
      setFarmSummary(summaryRes || null)
      setSeasonalSummary(seasonalRes || null)
      setDiseaseRecords(Array.isArray(diseaseRes?.records) ? diseaseRes.records : [])
      setHarvestSummary(harvestRes || null)
    } catch (err) {
      const status = err?.response?.status
      if (status === 401 || status === 403) {
        setSignalsError('Sign in to view your saved farm alerts and schedule.')
      } else {
        setSignalsError('Could not load saved farm signals right now.')
      }
      setFarmSummary(null)
      setSeasonalSummary(null)
      setDiseaseRecords([])
      setHarvestSummary(null)
    } finally {
      setSignalsLoading(false)
    }
  }, [isDailyUse, user])

  useEffect(() => {
    loadFarmSignals()
  }, [loadFarmSignals])

  const weatherAdvisory = deriveWeatherAdvisory(weather, lang)
  const copy = {
    farmWeather: lang === 'mr' ? 'हवामान व सल्ला' : lang === 'hi' ? 'मौसम व सलाह' : 'Weather & Field Check',
    humidity: lang === 'mr' ? 'आर्द्रता' : lang === 'hi' ? 'आर्द्रता' : 'humidity',
  }

  const completeness = farmSummary?.profileCompleteness
  const seasonalCounts = seasonalSummary?.counts || {}
  const dueOrOverdueCount = Number(seasonalCounts.today ?? 0) + Number(seasonalCounts.overdue ?? 0)
  const upcomingCount = Number(seasonalCounts.upcoming ?? 0)
  const harvestReadyCount = Number(harvestSummary?.counts?.ready_or_approaching ?? 0)
  const latestDisease = diseaseRecords[0] || null

  const seasonalProgressPct =
    seasonalCounts.total > 0 && seasonalCounts.completed != null
      ? Math.round((Number(seasonalCounts.completed) / Number(seasonalCounts.total)) * 100)
      : null

  const ringValue = seasonalProgressPct != null ? seasonalProgressPct : (completeness?.percentage ?? 0)
  const ringLabel = seasonalProgressPct != null ? 'Seasonal Task Progress' : 'Profile & Farm Readiness'

  return (
    <aside
      data-testid="dashboard-right-panel"
      className="no-scrollbar hidden w-80 shrink-0 space-y-4 overflow-y-auto border-l border-[var(--app-border)] bg-[var(--app-bg)] p-5 xl:block"
    >
      {/* Live Weather & Advisory Card */}
      <div className="glass-strong rounded-[18px] p-4">
        <div className="flex items-center justify-between">
          <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">
            {weather?.location || copy.farmWeather}
          </p>
          <CloudSun className="h-5 w-5 text-info" />
        </div>
        {weatherLoading && !weather ? (
          <div className="mt-3 space-y-2">
            <div className="h-8 w-24 animate-pulse rounded-lg bg-[var(--app-surface)]" />
            <div className="h-4 w-full animate-pulse rounded bg-[var(--app-surface)]" />
          </div>
        ) : (
          <>
            <p className="mt-2 font-display text-3xl font-extrabold text-ink">
              {weather?.temperature != null ? `${Math.round(weather.temperature)}°C` : '—'}
            </p>
            <p className="text-xs text-ink-soft">
              {weather
                ? `${weather.condition} · ${lang === 'mr' ? 'पाऊस शक्यता' : lang === 'hi' ? 'बारिश संभावना' : 'Rain chance'} ${weather.rainChance ?? '—'}%`
                : 'Add your village or district in Profile or Weather page for local weather updates.'}
            </p>
            <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
              <div className="flex items-center gap-1.5 rounded-lg bg-[var(--app-surface)] px-2.5 py-2">
                <Droplets className="h-3.5 w-3.5 text-info" />
                <span className="font-semibold text-ink">{weather?.humidity ?? '—'}%</span>
                <span className="text-ink-soft">{copy.humidity}</span>
              </div>
              <div className="flex items-center gap-1.5 rounded-lg bg-[var(--app-surface)] px-2.5 py-2">
                <Wind className="h-3.5 w-3.5 text-info" />
                <span className="font-semibold text-ink">{weather?.wind ?? '—'} km/h</span>
              </div>
            </div>
            {weatherAdvisory && (
              <div
                className={`mt-3 flex items-start gap-2 rounded-lg px-3 py-2 text-[11px] leading-relaxed ${
                  weatherAdvisory.tone === 'warning'
                    ? 'bg-amber-500/12 text-amber-800 dark:text-amber-300'
                    : 'bg-[var(--app-surface)] text-ink-soft'
                }`}
              >
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{weatherAdvisory.text}</span>
              </div>
            )}
          </>
        )}
      </div>

      {isDailyUse ? (
        /* Daily Use Mode Panel — no fabricated farmer scores, clean Everyday Tools */
        <>
          <div className="glass-strong rounded-[18px] p-4">
            <div className="flex items-center gap-2">
              <Compass className="h-4 w-4 text-agri" />
              <p className="text-xs font-bold uppercase tracking-wide text-agri">Daily Use · AgroTech Guide</p>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-ink-soft">
              General farming help works immediately without a completed farm profile. Questions asked in Daily Use never change your saved farm records.
            </p>
            <div className="mt-3 space-y-2">
              <button
                type="button"
                onClick={() => navigate('/ai-chat')}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-3 py-2 text-xs font-semibold text-white shadow-sm"
              >
                <Sparkles className="h-3.5 w-3.5" />
                Ask AgroTech Guide
              </button>
              <button
                type="button"
                onClick={() => setAppMode(APP_MODES.MY_FARM)}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs font-semibold text-ink hover:border-agri hover:text-agri"
              >
                <Tractor className="h-3.5 w-3.5" />
                Switch to My Farm
              </button>
            </div>
          </div>

          <div className="rounded-[18px] border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Everyday Quick Links</p>
            <div className="mt-2.5 space-y-1.5 text-xs">
              <button type="button" onClick={() => navigate('/cultivation-guide')} className="block w-full rounded-lg px-2.5 py-2 text-left font-medium text-ink hover:bg-emerald/10 hover:text-agri">
                Crop Cultivation &amp; Fertilizer Guide
              </button>
              <button type="button" onClick={() => navigate('/disease-detection')} className="block w-full rounded-lg px-2.5 py-2 text-left font-medium text-ink hover:bg-emerald/10 hover:text-agri">
                Disease &amp; Pest Photo Check
              </button>
              <button type="button" onClick={() => navigate('/market-analysis')} className="block w-full rounded-lg px-2.5 py-2 text-left font-medium text-ink hover:bg-emerald/10 hover:text-agri">
                Mandi Prices &amp; Benchmarks
              </button>
              <button type="button" onClick={() => navigate('/government-schemes')} className="block w-full rounded-lg px-2.5 py-2 text-left font-medium text-ink hover:bg-emerald/10 hover:text-agri">
                Government Farming Schemes
              </button>
            </div>
          </div>
        </>
      ) : signalsLoading && !farmSummary ? (
        <div className="glass-strong rounded-[18px] p-4 space-y-3">
          <div className="h-4 w-32 animate-pulse rounded bg-[var(--app-surface)]" />
          <div className="h-20 w-full animate-pulse rounded-xl bg-[var(--app-surface)]" />
          <p className="text-xs text-ink-soft">Loading saved farm signals…</p>
        </div>
      ) : signalsError || !farmSummary ? (
        <div className="glass-strong rounded-[18px] p-4">
          <div className="flex items-start gap-2 text-xs text-ink">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <div>
              <p className="font-bold">My Farm Signals Unavailable</p>
              <p className="mt-1 text-ink-soft">
                {signalsError || 'Sign in to inspect your real farm acreage, tasks, and health alerts.'}
              </p>
              <div className="mt-3 flex gap-2">
                {!user ? (
                  <button
                    type="button"
                    onClick={() => navigate('/login')}
                    className="rounded-lg bg-gradient-to-r from-emerald to-forest px-3 py-1.5 text-[11px] font-semibold text-white"
                  >
                    Log In
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={loadFarmSignals}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-[11px] font-semibold text-ink"
                  >
                    <RefreshCw className="h-3 w-3" /> Retry
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      ) : (
        /* My Farm Mode — Real Farmer Completion, Tasks, Harvest & Disease Records */
        <>
          {/* Real Farm Readiness & Land Utilization */}
          <div className="glass-strong rounded-[18px] p-4">
            <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">{ringLabel}</p>
            <div className="mt-2.5 flex items-center gap-4">
              <ProgressRing value={ringValue} size={74} stroke={7} tone="var(--app-primary)" />
              <div className="min-w-0">
                <p className="text-sm font-bold text-ink">{farmSummary.farmStatus || 'Setup needed'}</p>
                <p className="mt-0.5 text-xs text-ink-soft">
                  {farmSummary.activeCropCount ?? 0} active crop(s) · {farmSummary.remainingAcres != null ? `${farmSummary.remainingAcres} ac free` : 'Land not set'}
                </p>
                {completeness?.missingFields?.length > 0 && (
                  <p className="mt-1 text-[11px] text-amber-700 dark:text-amber-300">
                    Missing: {completeness.missingFields.slice(0, 2).join(', ')}
                  </p>
                )}
              </div>
            </div>
            {completeness?.missingFields?.length > 0 && (
              <button
                type="button"
                onClick={() => navigate('/profile')}
                className="mt-3 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs font-semibold text-ink hover:border-agri hover:text-agri"
              >
                Complete Farm Profile ({completeness.completedCount}/{completeness.totalChecks})
              </button>
            )}
          </div>

          {/* Upcoming Seasonal Tasks & Harvest Status */}
          <div className="glass-strong rounded-[18px] p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-ink-soft">
                <CalendarCheck className="h-3.5 w-3.5 text-agri" />
                Tasks &amp; Harvest
              </span>
              <button
                type="button"
                onClick={() => navigate('/seasonal-planner')}
                className="text-[11px] font-semibold text-agri hover:underline"
              >
                Planner
              </button>
            </div>
            {seasonalSummary?.planners?.length ? (
              <div className="space-y-1.5 text-xs">
                <p className="font-semibold text-ink">
                  {dueOrOverdueCount > 0
                    ? `${dueOrOverdueCount} task(s) due or overdue`
                    : 'No overdue tasks today'}
                </p>
                <p className="text-[11px] text-ink-soft">
                  {upcomingCount} upcoming · {seasonalCounts.completed ?? 0} completed
                </p>
              </div>
            ) : (
              <p className="text-xs text-ink-soft">
                No seasonal task schedule created yet. Open Seasonal Planner to generate crop tasks.
              </p>
            )}

            <div className="border-t border-[var(--app-border)] pt-2.5">
              {harvestSummary?.planners?.length ? (
                <button
                  type="button"
                  onClick={() => navigate('/harvest-planner')}
                  className="flex w-full items-center justify-between text-left text-xs hover:text-agri"
                >
                  <span className="inline-flex items-center gap-1.5 font-medium text-ink">
                    <Wheat className="h-3.5 w-3.5 text-agri" />
                    Harvest Approaching
                  </span>
                  <span className="rounded-full bg-emerald/12 px-2 py-0.5 text-[11px] font-bold text-agri">
                    {harvestReadyCount}
                  </span>
                </button>
              ) : (
                <p className="text-[11px] text-ink-soft">No harvest schedules yet — add active crops in Profile.</p>
              )}
            </div>
          </div>

          {/* Actual Disease Screenings / Records */}
          <div className="rounded-[18px] border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-ink-soft">
                <Bug className="h-3.5 w-3.5 text-agri" />
                Recorded Crop Health
              </span>
              <button
                type="button"
                onClick={() => navigate('/disease-detection')}
                className="text-[11px] font-semibold text-agri hover:underline"
              >
                Scan
              </button>
            </div>
            {latestDisease ? (
              <div className="mt-2.5 space-y-1 text-xs">
                <span className="inline-block rounded bg-emerald/10 px-1.5 py-0.5 text-[10px] font-bold text-agri">
                  Saved Screening Record
                </span>
                <p className="font-bold text-ink">{latestDisease.disease || 'Screening recorded'}</p>
                <p className="text-[11px] text-ink-soft">
                  {latestDisease.crop || 'Crop'}
                  {latestDisease.diagnosis_date ? ` · ${String(latestDisease.diagnosis_date).slice(0, 10)}` : ''}
                </p>
              </div>
            ) : (
              <div className="mt-2 flex items-start gap-2 text-xs text-ink-soft">
                <Sprout className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />
                <span>No disease screenings recorded yet for your farm.</span>
              </div>
            )}
          </div>
        </>
      )}
    </aside>
  )
}
