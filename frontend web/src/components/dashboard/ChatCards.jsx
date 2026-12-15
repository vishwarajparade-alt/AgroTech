import { CloudSun, Droplets, Wind, Sprout, TrendingUp, Bug, CheckCircle2 } from 'lucide-react'
import ProgressRing from '../shared/ProgressRing.jsx'

export function WeatherCard() {
  return (
    <div className="gradient-border glass-strong mt-2 max-w-sm rounded-2xl p-4 shadow-card">
      <div className="flex items-center justify-between">
        <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">Nashik, Maharashtra</p>
        <CloudSun className="h-5 w-5 text-info" />
      </div>
      <div className="mt-2 flex items-end gap-3">
        <p className="font-display text-3xl font-extrabold text-ink">31°C</p>
        <p className="mb-1 text-xs text-ink-soft">Partly cloudy, feels like 33°C</p>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center text-[11px]">
        {['Today', 'Tomorrow', 'Day 3'].map((d, i) => (
          <div key={d} className="rounded-lg bg-[var(--app-surface)] py-2">
            <p className="font-semibold text-ink">{d}</p>
            <CloudSun className="mx-auto my-1 h-4 w-4 text-info" />
            <p className="text-ink-soft">{30 + i}°C</p>
          </div>
        ))}
      </div>
      <div className="mt-3 flex gap-3 text-[11px] text-ink-soft">
        <span className="flex items-center gap-1"><Droplets className="h-3.5 w-3.5 text-info" />78% humidity</span>
        <span className="flex items-center gap-1"><Wind className="h-3.5 w-3.5 text-info" />12 km/h</span>
      </div>
    </div>
  )
}

export function CropCard() {
  return (
    <div className="gradient-border glass-strong mt-2 max-w-sm rounded-2xl p-4 shadow-card">
      <div className="flex items-center gap-3">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest">
          <Sprout className="h-5 w-5 text-white" />
        </span>
        <div>
          <p className="font-display text-sm font-bold text-ink">Soybean — Top Match</p>
          <p className="text-xs text-ink-soft">94% confidence for Field Alpha-7</p>
        </div>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center text-[11px]">
        <div className="rounded-lg bg-[var(--app-surface)] py-2">
          <p className="font-semibold text-ink">₹4,820</p>
          <p className="text-ink-soft">₹48.20 per kg</p>
        </div>
        <div className="rounded-lg bg-[var(--app-surface)] py-2">
          <p className="font-semibold text-ink">110 days</p>
          <p className="text-ink-soft">maturity</p>
        </div>
        <div className="rounded-lg bg-[var(--app-surface)] py-2">
          <p className="font-semibold text-ink">Low</p>
          <p className="text-ink-soft">water need</p>
        </div>
      </div>
      <button className="mt-3 w-full rounded-lg bg-gradient-to-r from-emerald to-forest py-2 text-xs font-semibold text-white shadow-glow btn-primary">
        View full cultivation guide
      </button>
    </div>
  )
}

export function DiseaseReportCard() {
  return (
    <div className="gradient-border glass-strong mt-2 max-w-sm rounded-2xl p-4 shadow-card">
      <div className="flex items-center gap-3">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-wheat to-earth">
          <Bug className="h-5 w-5 text-white" />
        </span>
        <div>
          <p className="font-display text-sm font-bold text-ink">Early Blight Detected</p>
          <p className="text-xs text-ink-soft">96.4% confidence · Tomato leaf, Field B</p>
        </div>
      </div>
      <ul className="mt-3 space-y-1.5 text-xs text-ink-soft">
        <li className="flex items-start gap-1.5"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />Apply copper-based fungicide within 48 hours</li>
        <li className="flex items-start gap-1.5"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />Remove and destroy affected lower leaves</li>
        <li className="flex items-start gap-1.5"><CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />Improve airflow — space plants 45cm apart next season</li>
      </ul>
      <button className="mt-3 w-full rounded-lg bg-gradient-to-r from-wheat to-earth py-2 text-xs font-semibold text-white shadow-glow">
        See medicine recommendations
      </button>
    </div>
  )
}

export function MarketTable() {
  const rows = [
    { mandi: 'Nashik APMC', price: '₹4,820', trend: '+3.1%' },
    { mandi: 'Pune Market Yard', price: '₹4,760', trend: '+1.8%' },
    { mandi: 'Aurangabad Mandi', price: '₹4,690', trend: '-0.4%' },
  ]
  return (
    <div className="gradient-border glass-strong mt-2 max-w-sm overflow-hidden rounded-2xl shadow-card">
      <div className="flex items-center gap-2 border-b border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-3">
        <TrendingUp className="h-4 w-4 text-agri" />
        <p className="text-xs font-bold text-ink">Soybean — Nearby Mandi Prices</p>
      </div>
      <table className="w-full text-xs">
        <thead>
          <tr className="text-ink-soft">
            <th className="px-4 py-2 text-left font-medium">Mandi</th>
            <th className="px-4 py-2 text-right font-medium">Price/qtl · /kg</th>
            <th className="px-4 py-2 text-right font-medium">Trend</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.mandi} className="border-t border-[var(--app-border)]">
              <td className="px-4 py-2 font-medium text-ink">{r.mandi}</td>
              <td className="px-4 py-2 text-right text-ink">{r.price}<span className="block text-[10px] text-ink-soft">₹{(Number(r.price.replace(/[₹,]/g, '')) / 100).toFixed(2)}/kg</span></td>
              <td className={`px-4 py-2 text-right font-semibold ${r.trend.startsWith('-') ? 'text-danger' : 'text-agri'}`}>
                {r.trend}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function ScoreCard() {
  return (
    <div className="gradient-border glass-strong mt-2 flex max-w-sm items-center gap-4 rounded-2xl p-4 shadow-card">
      <ProgressRing value={87} size={72} stroke={7} tone="var(--app-primary)" />
      <div>
        <p className="font-display text-sm font-bold text-ink">Crop Success Score: 87</p>
        <p className="mt-1 text-xs leading-relaxed text-ink-soft">
          Trending up (+4 this week). Irrigation and soil nitrogen are the strongest
          contributors right now.
        </p>
      </div>
    </div>
  )
}
