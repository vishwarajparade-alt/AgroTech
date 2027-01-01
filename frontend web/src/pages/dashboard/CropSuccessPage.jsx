import { useEffect, useState } from 'react'
import { AlertTriangle, CloudSun, ExternalLink, RefreshCw, Sprout } from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import ProgressRing from '../../components/shared/ProgressRing.jsx'
import MetricBar from '../../components/shared/MetricBar.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { getCropSuccessScore } from '../../services/cropService.js'

export default function CropSuccessPage() {
  const { user } = useAuth()
  const { appMode } = useAppMode()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [refreshKey, setRefreshKey] = useState(0)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    getCropSuccessScore(user || {}, { mode: appMode })
      .then((scoreData) => {
        if (!active) return
        setData(scoreData)
        if (scoreData.score == null) setError('There is not enough current crop or farm data to calculate a score yet.')
      })
      .catch((scoreError) => {
        if (active) setError(scoreError.response?.data?.detail || scoreError.message || 'Could not calculate the crop fit score.')
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [
    user?.currentCrop,
    user?.currentCropId,
    user?.farmArea,
    user?.season,
    user?.waterAvailability,
    user?.weatherLocation,
    user?.village,
    user?.district,
    user?.state,
    user?.soilType,
    appMode,
    refreshKey,
  ])

  if (loading && !data) return <PageLoader label="Checking your crop, soil, water, and local weather…" />

  const score = data?.score
  const scoreTone = score >= 80 ? 'var(--app-primary)' : score >= 60 ? 'var(--app-accent)' : score >= 40 ? 'var(--app-warning)' : 'var(--app-danger)'
  const scoreStatus = score >= 80 ? 'Strong farm fit' : score >= 60 ? 'Fair farm fit' : score >= 40 ? 'Review the risks' : 'Poor fit for current conditions'
  const recommendation = data?.recommendation
  const assessment = recommendation?.crop_interest_assessment

  return (
    <div>
      <SectionHeader
        eyebrow="AI Crop Success Score"
        title="See how your selected crop fits your farm"
        description="This compatibility score combines your crop recommendation, Soil & Water Analysis, and the latest local weather forecast. It is not a yield or profit prediction."
      />

      <div className="mb-4 flex justify-end">
        <button
          type="button"
          disabled={loading}
          onClick={() => { setData(null); setRefreshKey((key) => key + 1) }}
          className="inline-flex items-center gap-2 rounded-xl border border-emerald/20 bg-white px-4 py-2.5 text-sm font-semibold text-agri transition hover:bg-emerald/5 disabled:cursor-wait disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          {loading ? 'Refreshing…' : 'Refresh score'}
        </button>
      </div>

      {error && (
        <GlassCard className="mb-5 border border-lime/20 bg-lime/5 p-4 text-sm text-ink">
          <div className="flex items-start gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-lime" /><p>{error}</p></div>
        </GlassCard>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <GlassCard className="flex flex-col items-center justify-center p-8 text-center lg:col-span-1">
          {score != null ? (
            <>
              <ProgressRing value={score} size={180} stroke={14} tone={scoreTone} label="FIT" />
              <p className="mt-4 font-display text-xl font-semibold" style={{ color: scoreTone }}>{scoreStatus}</p>
              <p className="mt-1 text-sm text-ink-soft">Compatibility score · {data.dataCoverage}% of weighted factors available</p>
            </>
          ) : (
            <>
              <Sprout className="h-12 w-12 text-agri" />
              <p className="mt-3 font-display text-lg font-bold text-ink">Select a crop to start</p>
              <p className="mt-1 text-sm text-ink-soft">Choose your crop in AI Crop Recommendation to calculate its farm fit.</p>
            </>
          )}
          <div className="mt-5 w-full border-t border-[var(--app-border)] pt-4 text-left">
            <p className="text-[10px] font-bold uppercase tracking-wide text-ink-soft">Selected crop</p>
            <p className="mt-1 font-display text-lg font-bold text-ink">{data?.cropName || user?.currentCrop || 'Not selected'}</p>
            <p className="mt-1 text-xs text-ink-soft">{data?.location || 'Location not provided'}</p>
          </div>
        </GlassCard>

        <GlassCard className="p-6 lg:col-span-2">
          <p className="mb-4 text-sm font-bold text-ink">What contributes to this score</p>
          {data?.breakdown?.length ? (
            <div className="space-y-4">
              {data.breakdown.map((factor) => (
                <div key={factor.label}>
                  <MetricBar label={`${factor.label} · ${factor.weightPercent}% weight`} value={factor.value} tone="from-agri to-emerald" />
                  <p className="mt-1 text-xs leading-relaxed text-ink-soft">{factor.detail}</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm leading-relaxed text-ink-soft">No score factors are available. Add a crop and farm location, then refresh.</p>
          )}
        </GlassCard>
      </div>

      {!!data?.suggestions?.length && (
        <GlassCard className="mt-6 border border-emerald/20 p-5">
          <p className="text-xs font-bold uppercase tracking-wide text-agri">Suggestions for your farm</p>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink">
            {data.suggestions.map((suggestion) => <li key={suggestion}>{suggestion}</li>)}
          </ul>
        </GlassCard>
      )}

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GlassCard className="p-5">
          <div className="flex items-center gap-2">
            <CloudSun className="h-5 w-5 text-sky" />
            <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Live weather used</p>
          </div>
          {data?.currentWeather ? (
            <>
              <p className="mt-3 font-display text-xl font-bold text-ink">{data.currentWeather.temperature != null ? `${Math.round(data.currentWeather.temperature)}°C` : 'Temperature unavailable'} · {data.currentWeather.condition}</p>
              <p className="mt-1 text-sm text-ink-soft">Humidity {data.currentWeather.humidity ?? '—'}% · Rain chance {data.currentWeather.rainChance ?? '—'}%</p>
              <p className="mt-2 text-xs text-ink-soft">{data.weatherSource || 'Weather source unavailable'}{data.observedAt ? ` · Updated ${new Date(data.observedAt).toLocaleString()}` : ''}</p>
            </>
          ) : <p className="mt-3 text-sm text-ink-soft">Live weather could not be loaded, so its score factor was left out.</p>}
          <p className="mt-3 text-[11px] leading-relaxed text-ink-soft">The temperature comparison uses the available 7-day forecast, not the full growing season.</p>
        </GlassCard>

        <GlassCard className="p-5">
          <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Soil & water data used</p>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <div className="rounded-xl bg-[var(--app-bg)] p-3"><p className="text-[10px] font-bold uppercase text-ink-soft">Soil health</p><p className="mt-1 font-display text-lg font-bold text-ink">{data?.soilData?.healthScore ?? '—'}{data?.soilData?.healthScore != null ? '/100' : ''}</p></div>
            <div className="rounded-xl bg-[var(--app-bg)] p-3"><p className="text-[10px] font-bold uppercase text-ink-soft">Field moisture</p><p className="mt-1 font-display text-lg font-bold text-ink">{data?.soilData?.moisture ?? '—'}{data?.soilData?.moisture != null ? '%' : ''}</p></div>
          </div>
          <p className="mt-3 text-xs leading-relaxed text-ink-soft">Values come from the Soil & Water Analysis module. Update them with a recent soil test or sensor reading for a more useful score.</p>
        </GlassCard>
      </div>

      {assessment?.field_fit?.reason && (
        <GlassCard className="mt-6 p-5">
          <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">AI Crop Recommendation detail</p>
          <p className="mt-2 text-sm leading-relaxed text-ink">{assessment.field_fit.reason}</p>
        </GlassCard>
      )}

      {data?.localProduction && (
        <GlassCard className="mt-6 p-5">
          <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">District crop record</p>
          <p className="mt-2 text-sm leading-relaxed text-ink">{data.localProduction.crop_name} production in {data.localProduction.district}: {Number(data.localProduction.production_latest).toLocaleString('en-IN')} thousand tonnes ({data.localProduction.year}).</p>
          <p className="mt-1 text-xs text-ink-soft">Historical district context from the recommendation service; it is not current-season planting or a score of expected success.</p>
          {data.localProduction.sourceUrl && <a href={data.localProduction.sourceUrl} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-agri underline">View data source <ExternalLink className="h-3 w-3" /></a>}
        </GlassCard>
      )}

      {!!data?.warnings?.length && (
        <GlassCard className="mt-6 p-5">
          <h3 className="flex items-center gap-2 font-display text-sm font-bold text-ink"><AlertTriangle className="h-4 w-4 text-lime" /> Data gaps</h3>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink-soft">
            {data.warnings.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
        </GlassCard>
      )}

      <GlassCard className="mt-6 p-5">
        <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Score limits and sources</p>
        <p className="mt-2 text-sm leading-relaxed text-ink">The score is an explainable match between your selected crop and the available farm information. It does not guarantee crop survival, yield, or profit. Live weather and the 7-day forecast come from Open-Meteo; crop guidance comes from the connected crop catalog and recommendation service. Use a current soil test and local agricultural advice before making field decisions.</p>
        <a href="https://open-meteo.com/" target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-agri underline">Open-Meteo weather data <ExternalLink className="h-3 w-3" /></a>
      </GlassCard>
    </div>
  )
}
