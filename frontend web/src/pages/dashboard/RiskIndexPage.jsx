import { useEffect, useState } from 'react'
import { AlertTriangle, CloudSun, ExternalLink, RefreshCw, ShieldCheck, Sprout } from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import RiskGauge from '../../components/shared/RiskGauge.jsx'
import MetricBar from '../../components/shared/MetricBar.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { getRiskIndex } from '../../services/cropService.js'

function DataValue({ label, value, unit = '' }) {
  const hasTextUnit = typeof value === 'string' && /[A-Za-z]/.test(value)
  const displayValue = value == null || value === '' ? '—' : `${value}${hasTextUnit ? '' : unit}`
  return (
    <div className="rounded-xl bg-[var(--app-bg)] p-3">
      <p className="text-[10px] font-bold uppercase text-ink-soft">{label}</p>
      <p className="mt-1 font-display text-lg font-bold text-ink">{displayValue}</p>
    </div>
  )
}

export default function RiskIndexPage() {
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
    getRiskIndex(user || {}, { mode: appMode })
      .then((riskData) => { if (active) setData(riskData) })
      .catch((riskError) => {
        if (active) setError(riskError.response?.data?.detail || riskError.message || 'Could not calculate the Risk Index.')
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [
    user?.currentCrop,
    user?.currentCropId,
    user?.cropRecommendationInputs,
    user?.farmArea,
    user?.season,
    user?.waterAvailability,
    user?.weatherLocation,
    user?.village,
    user?.district,
    user?.state,
    user?.soilType,
    user?.soilPh,
    user?.nitrogen,
    user?.phosphorus,
    user?.potassium,
    user?.totalBudget,
    appMode,
    refreshKey,
  ])

  if (loading && !data) return <PageLoader label="Combining crop fit, local weather, soil, and water data…" />

  const riskTone = (value) => value >= 70 ? 'from-red-400 to-rose-500' : value >= 40 ? 'from-lime to-lime' : 'from-agri to-emerald'
  const soil = data?.soilData
  const weather = data?.currentWeather
  const forecast = data?.forecast || []
  const recommendation = data?.recommendation
  const assessment = recommendation?.crop_interest_assessment
  const selectedRecommendation = data?.selectedRecommendation
  const score = data?.score

  return (
    <div>
      <SectionHeader
        eyebrow="AI Risk Index"
        title="Understand the risks for your selected crop"
        description="The index combines AI Crop Recommendation fit, local weather and forecast, Soil & Water Analysis, and budget affordability when a published crop-cost reference is available."
      />

      <div className="mb-4 flex justify-end">
        <button
          type="button"
          disabled={loading}
          onClick={() => { setData(null); setRefreshKey((key) => key + 1) }}
          className="inline-flex items-center gap-2 rounded-xl border border-emerald/20 bg-white px-4 py-2.5 text-sm font-semibold text-agri transition hover:bg-emerald/5 disabled:cursor-wait disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          {loading ? 'Refreshing…' : 'Refresh risk index'}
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
              <RiskGauge value={score} />
              <p className="mt-4 text-sm text-ink-soft">{data.level} · Lower is better</p>
              <p className="mt-1 text-xs text-ink-soft">Based on {data.dataCoverage}% of weighted factors available</p>
              <div className="mt-5 w-full border-t border-[var(--app-border)] pt-4 text-left">
                <p className="text-[10px] font-bold uppercase tracking-wide text-ink-soft">Selected crop and area</p>
                <p className="mt-1 font-display text-lg font-bold text-ink">{data.cropName}</p>
                <p className="mt-1 text-xs text-ink-soft">{data.location}</p>
                <p className="mt-3 text-xs text-ink-soft">Related Crop Success Score: <strong className="text-ink">{data.successScore}%</strong></p>
              </div>
            </>
          ) : (
            <>
              <Sprout className="h-12 w-12 text-agri" />
              <p className="mt-3 font-display text-lg font-bold text-ink">More farm data is needed</p>
              <p className="mt-1 text-sm text-ink-soft">Select a crop in AI Crop Recommendation and add your farm location and conditions.</p>
            </>
          )}
        </GlassCard>

        <GlassCard className="p-6 lg:col-span-2">
          <p className="mb-4 text-sm font-bold text-ink">What contributes to this risk</p>
          {data?.breakdown?.length ? (
            <div className="space-y-4">
              {data.breakdown.map((factor) => (
                <div key={factor.label}>
                  <MetricBar label={`${factor.label} · ${factor.weightPercent}% weight`} value={factor.value} tone={riskTone(factor.value)} />
                  <p className="mt-1 text-xs leading-relaxed text-ink-soft">{factor.detail}</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm leading-relaxed text-ink-soft">No score factors are available yet. Add a selected crop and farm details, then refresh.</p>
          )}
        </GlassCard>
      </div>

      {!!data?.suggestions?.length && (
        <div className="mt-6">
          <p className="mb-3 text-xs font-bold uppercase tracking-wide text-ink-soft">Actions based on the risk factors</p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {data.suggestions.map((suggestion) => (
              <GlassCard key={suggestion} className="flex items-start gap-3 p-4">
                <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-agri" />
                <p className="text-sm leading-relaxed text-ink-soft">{suggestion}</p>
              </GlassCard>
            ))}
          </div>
        </div>
      )}

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GlassCard className="p-5">
          <div className="flex items-center gap-2">
            <CloudSun className="h-5 w-5 text-sky" />
            <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Local weather used</p>
          </div>
          {weather ? (
            <>
              <p className="mt-3 font-display text-xl font-bold text-ink">{weather.temperature != null ? `${Math.round(weather.temperature)}°C` : 'Temperature unavailable'} · {weather.condition || 'Conditions unavailable'}</p>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <DataValue label="Humidity" value={weather.humidity} unit="%" />
                <DataValue label="Rain chance" value={weather.rainChance} unit="%" />
                <DataValue label="Rainfall" value={weather.rainfall} unit=" mm" />
                <DataValue label="Wind" value={weather.wind} unit=" km/h" />
              </div>
              <p className="mt-3 text-xs text-ink-soft">{data.weatherSource || 'Weather source unavailable'}{data.observedAt ? ` · Updated ${new Date(data.observedAt).toLocaleString()}` : ''}</p>
            </>
          ) : <p className="mt-3 text-sm text-ink-soft">Local weather could not be loaded, so it is not included in the score.</p>}
          {forecast.length > 0 && (
            <div className="mt-4 border-t border-[var(--app-border)] pt-4">
              <p className="text-xs font-bold text-ink">7-day forecast{data.forecastPeriod ? ` · ${data.forecastPeriod}` : ''}</p>
              <div className="mt-2 space-y-2">
                {forecast.map((day) => (
                  <div key={day.day} className="flex items-center justify-between gap-3 text-xs text-ink-soft">
                    <span className="min-w-20">{day.day}</span>
                    <span>{day.condition || '—'}</span>
                    <span className="font-semibold text-ink">{day.low ?? '—'}° / {day.temp ?? '—'}°C</span>
                    <span>Rain {day.rain ?? '—'}%</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          <a href="https://open-meteo.com/" target="_blank" rel="noreferrer" className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-agri underline">Open-Meteo weather data <ExternalLink className="h-3 w-3" /></a>
        </GlassCard>

        <GlassCard className="p-5">
          <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Soil & water conditions used</p>
          {soil ? (
            <>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <DataValue label="Soil health" value={soil.healthScore} unit="/100" />
                <DataValue label="Soil pH" value={soil.ph} />
                <DataValue label="Nitrogen (N)" value={soil.nitrogen} unit=" kg/ha" />
                <DataValue label="Phosphorus (P)" value={soil.phosphorus} unit=" kg/ha" />
                <DataValue label="Potassium (K)" value={soil.potassium} unit=" kg/ha" />
                <DataValue label="Moisture" value={soil.moisture} unit="%" />
              </div>
              <p className="mt-3 text-xs leading-relaxed text-ink-soft">{soil.soilType || 'Soil type unavailable'} · Water availability: {user?.waterAvailability || soil.waterAvailability || 'Not provided'}</p>
              <p className="mt-2 text-[11px] leading-relaxed text-ink-soft">Soil type, pH, and N-P-K show your saved Crop Recommendation entries where provided. Soil health and moisture currently use sample readings, not verified farm measurements; replace them with a current soil test before relying on those parts of this index.</p>
            </>
          ) : <p className="mt-3 text-sm text-ink-soft">Soil & Water Analysis data could not be loaded, so that factor is left out.</p>}
        </GlassCard>
      </div>

      {(assessment?.field_fit?.reason || recommendation?.best_crop?.crop_name || selectedRecommendation) && (
        <GlassCard className="mt-6 p-5">
          <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">AI Crop Recommendation details</p>
          {assessment?.field_fit?.reason && <p className="mt-2 text-sm leading-relaxed text-ink">{assessment.field_fit.reason}</p>}
          {recommendation?.best_crop?.crop_name && <p className="mt-2 text-xs text-ink-soft">Top alternative from current recommendation: <strong className="text-ink">{recommendation.best_crop.crop_name}</strong></p>}
          {selectedRecommendation && (
            <div className="mt-4 rounded-xl bg-[var(--app-bg)] p-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <DataValue label="Selected crop ranking" value={selectedRecommendation.recommendation_score || selectedRecommendation.suitability_score || '—'} />
                <DataValue label="Reference cost / acre" value={selectedRecommendation.estimated_cost_per_acre != null ? `₹${Number(selectedRecommendation.estimated_cost_per_acre).toLocaleString('en-IN')}` : 'Not available'} />
                <DataValue label="Total budget entered" value={data.budgetContext?.total_budget != null ? `₹${Number(data.budgetContext.total_budget).toLocaleString('en-IN')}` : 'Not entered'} />
              </div>
              <p className="mt-3 text-xs leading-relaxed text-ink-soft">{selectedRecommendation.budget_fit || 'Budget comparison is not available.'}</p>
              {selectedRecommendation.cost_reference_source_url && <a href={selectedRecommendation.cost_reference_source_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-agri underline">View historical cost source <ExternalLink className="h-3 w-3" /></a>}
              <p className="mt-2 text-[11px] text-ink-soft">Historical cost context supports planning; it is not a current quote. Affordability is shown alongside the risk index.</p>
            </div>
          )}
        </GlassCard>
      )}

      {data?.localProduction && (
        <GlassCard className="mt-6 p-5">
          <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Online district crop context</p>
          <p className="mt-2 text-sm leading-relaxed text-ink">{data.localProduction.crop_name} production in {data.localProduction.district}: {Number(data.localProduction.production_latest).toLocaleString('en-IN')} thousand tonnes ({data.localProduction.year}).</p>
          <p className="mt-1 text-xs text-ink-soft">Historical government crop context supplied by AI Crop Recommendation; it is not current-season planting or a direct risk measurement.</p>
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
        <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">How to read this index</p>
        <p className="mt-2 text-sm leading-relaxed text-ink">Crop recommendation, 7-day weather, soil health, and water-fit risk factors are the inverse of their Crop Success Score matches. When your selected crop has an official historical cost reference and you entered a total budget, the index also includes affordability risk. Missing factors are excluded and available weights are normalized. Weather and district crop context come from online services; soil readings currently use sample values until current farm test results are connected. This is a screening aid, not a prediction of disease, yield, market prices, or profit.</p>
      </GlassCard>
    </div>
  )
}
