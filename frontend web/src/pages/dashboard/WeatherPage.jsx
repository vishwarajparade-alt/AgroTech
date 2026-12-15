import { useEffect, useState } from 'react'
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts'
import { Droplets, Wind, Sun, CloudRain, Thermometer } from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { getCurrentWeather, getForecast, getFarmingAdvisory, getFarmerLocation } from '../../services/weatherService.js'
import { saveWeatherLocation } from '../../services/farmerService.js'
import { useAuth } from '../../context/AuthContext.jsx'

function formatForecastDay(date) {
  return new Date(`${date}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric' })
}

export default function WeatherPage() {
  const { user, updateUserProfile } = useAuth()
  const [location, setLocation] = useState(() => getFarmerLocation(user))
  const [activeLocation, setActiveLocation] = useState(() => getFarmerLocation(user))
  const [refreshKey, setRefreshKey] = useState(0)
  const [current, setCurrent] = useState(null)
  const [forecast, setForecast] = useState([])
  const [advisory, setAdvisory] = useState([])
  const [error, setError] = useState(() => getFarmerLocation(user) ? '' : 'Enter your village, district, or city to load its local weather.')

  useEffect(() => {
    if (!activeLocation) return undefined
    let active = true
    Promise.all([getCurrentWeather(activeLocation), getForecast(activeLocation), getFarmingAdvisory(activeLocation)])
      .then(([conditions, days, tips]) => {
        if (!active) return
        setCurrent(conditions)
        setForecast(days)
        setAdvisory(tips)
        setError('')
      })
      .catch((weatherError) => {
        if (active) setError(weatherError.response?.data?.detail || weatherError.message || 'Could not load local weather.')
      })
    return () => { active = false }
  }, [activeLocation, refreshKey])

  const handleLocationSubmit = async (event) => {
    event.preventDefault()
    const nextLocation = location.trim()
    if (!nextLocation) return
    await saveWeatherLocation(nextLocation)
    updateUserProfile({ weatherLocation: nextLocation })
    setCurrent(null)
    setError('')
    setActiveLocation(nextLocation)
    setRefreshKey((key) => key + 1)
  }

  const locationForm = (
    <form onSubmit={handleLocationSubmit} className="mb-5 flex flex-col gap-2 rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 sm:flex-row">
      <label className="sr-only" htmlFor="weather-location">Farm location</label>
      <input
        id="weather-location"
        value={location}
        onChange={(event) => setLocation(event.target.value)}
        placeholder="Enter village, district, or city"
        className="min-w-0 flex-1 rounded-xl bg-[var(--app-surface)] px-4 py-3 text-sm text-ink placeholder:text-ink-soft/60 focus:outline-none focus:ring-2 focus:ring-emerald/40"
        required
      />
      <button type="submit" className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-3 text-sm font-semibold text-white shadow-glow btn-primary">
        Show local weather
      </button>
    </form>
  )

  if (!current && !error && activeLocation) return <PageLoader label="Fetching weather for your farm location…" />

  if (error) {
    return (
      <div>
        <SectionHeader eyebrow="Weather & Climate Analysis" title="Local farm weather" description="Enter your farm location to see current conditions and the seven-day forecast." />
        {locationForm}
        <GlassCard className="p-6 text-sm text-ink-soft">{error}</GlassCard>
      </div>
    )
  }

  return (
    <div>
      <SectionHeader
        eyebrow="Weather & Climate Analysis"
        title={current.location}
        description={`Current conditions and a 7-day forecast for ${current.location}. Source: ${current.source}.`}
      />

      {locationForm}

      <p className="mb-4 text-sm text-ink-soft">{current.condition} · Updated {current.observedAt}</p>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatsCard icon={Thermometer} label={`Feels like ${current.feelsLike ?? '—'}°C`} value={`${current.temperature ?? '—'}°C`} tone="from-sky to-sky" />
        <StatsCard icon={Droplets} label="Humidity" value={`${current.humidity ?? '—'}%`} tone="from-sky to-emerald" />
        <StatsCard icon={Wind} label="Wind Speed" value={`${current.wind ?? '—'} km/h`} tone="from-sky to-forest" />
        <StatsCard icon={CloudRain} label="Rain Chance" value={`${current.rainChance ?? '—'}%`} tone="from-sky to-emerald" />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <GlassCard className="p-5 lg:col-span-2">
          <p className="mb-4 text-sm font-bold text-ink">7-Day Temperature & Rain Outlook</p>
          <ResponsiveContainer width="100%" height={260}>
            <AreaChart data={forecast}>
              <defs>
                <linearGradient id="tempGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--app-info)" stopOpacity={0.4} />
                  <stop offset="100%" stopColor="var(--app-info)" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="rainGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--app-info)" stopOpacity={0.35} />
                  <stop offset="100%" stopColor="var(--app-info)" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(191,226,198,0.12)" />
              <XAxis dataKey="day" tick={{ fontSize: 12, fill: 'var(--app-primary-dark)' }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 12, fill: 'var(--app-primary-dark)' }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={{ borderRadius: 12, border: '1px solid rgba(191,226,198,0.12)' }} />
              <Area type="monotone" dataKey="temp" stroke="var(--app-info)" fill="url(#tempGrad)" strokeWidth={2.5} name="Max temp (°C)" />
              <Area type="monotone" dataKey="rain" stroke="var(--app-info)" fill="url(#rainGrad)" strokeWidth={2.5} name="Rain (%)" />
            </AreaChart>
          </ResponsiveContainer>
        </GlassCard>

        <GlassCard className="p-5">
          <p className="mb-4 text-sm font-bold text-ink">Next 7 Days</p>
          <div className="space-y-2">
            {forecast.map((f) => (
              <div key={f.day} className="flex items-center justify-between rounded-xl bg-[var(--app-surface)] px-3 py-2.5">
                <span className="text-xs font-semibold text-ink" title={f.condition}>{formatForecastDay(f.day)}</span>
                <span className="flex items-center gap-1 text-xs text-info"><CloudRain className="h-3.5 w-3.5" />{f.rain ?? '—'}%</span>
                <span className="flex items-center gap-1 text-xs text-ink"><Sun className="h-3.5 w-3.5 text-wheat" />{f.temp ?? '—'}°C</span>
              </div>
            ))}
          </div>
        </GlassCard>
      </div>

      <div className="mt-6">
        <p className="mb-3 text-xs font-bold uppercase tracking-wide text-ink-soft">AI Farming Advisory</p>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {advisory.map((a) => (
            <GlassCard key={a.title} className="p-4">
              <p className="text-sm font-bold text-ink">{a.title}</p>
              <p className="mt-1.5 text-xs leading-relaxed text-ink-soft">{a.detail}</p>
            </GlassCard>
          ))}
        </div>
      </div>
    </div>
  )
}
