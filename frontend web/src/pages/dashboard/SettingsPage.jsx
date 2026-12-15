import { useState } from 'react'
import { Bell, Ruler, Wifi, ShieldCheck, LogOut, Moon, Sun } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { useTheme } from '../../context/ThemeContext.jsx'

function Toggle({ checked, onChange, label }) {
  return (
    <button
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 rounded-full transition-colors ${checked ? 'bg-gradient-to-r from-emerald to-forest' : 'bg-ink/15'}`}
      aria-pressed={checked}
      aria-label={label}
    >
      <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-lime shadow-sm transition-transform ${checked ? 'translate-x-5' : 'translate-x-0.5'}`} />
    </button>
  )
}

export default function SettingsPage() {
  const [notifications, setNotifications] = useState(true)
  const [smsAlerts, setSmsAlerts] = useState(false)
  const [units, setUnits] = useState('Metric')
  const { logout } = useAuth()
  const { theme, toggleTheme } = useTheme()
  const { showToast } = useToast()
  const navigate = useNavigate()

  return (
    <div>
      <SectionHeader eyebrow="Settings" title="Notifications, units & account" description="Control how AgroTech AI reaches you and reports your data." />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GlassCard className="p-6">
          <div className="mb-4 flex items-center gap-2">
            <Bell className="h-4.5 w-4.5 text-agri" />
            <p className="font-display text-sm font-bold text-ink">Notifications</p>
          </div>
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-ink">Push Notifications</p>
                <p className="text-xs text-ink-soft">Weather alerts, disease risk, and market updates</p>
              </div>
              <Toggle checked={notifications} onChange={(v) => { setNotifications(v); showToast(`Push notifications ${v ? 'enabled' : 'disabled'}.`, 'success') }} label="Toggle push notifications" />
            </div>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-ink">SMS Alerts</p>
                <p className="text-xs text-ink-soft">Critical alerts sent via SMS for low-connectivity areas</p>
              </div>
              <Toggle checked={smsAlerts} onChange={(v) => { setSmsAlerts(v); showToast(`SMS alerts ${v ? 'enabled' : 'disabled'}.`, 'success') }} label="Toggle SMS alerts" />
            </div>
          </div>
        </GlassCard>

        <GlassCard className="p-6">
          <div className="mb-4 flex items-center gap-2">
            {theme === 'dark' ? <Moon className="h-4.5 w-4.5 text-agri" /> : <Sun className="h-4.5 w-4.5 text-agri" />}
            <p className="font-display text-sm font-bold text-ink">Appearance</p>
          </div>
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium text-ink">Dark mode</p>
              <p className="text-xs text-ink-soft">Use a low-light indigo theme across the app</p>
            </div>
            <Toggle checked={theme === 'dark'} onChange={toggleTheme} label="Toggle dark mode" />
          </div>
        </GlassCard>

        <GlassCard className="p-6">
          <div className="mb-4 flex items-center gap-2">
            <Ruler className="h-4.5 w-4.5 text-agri" />
            <p className="font-display text-sm font-bold text-ink">Units & Display</p>
          </div>
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium text-ink">Measurement Units</p>
            <div className="flex overflow-hidden rounded-lg border border-[var(--app-border)]">
              {['Metric', 'Imperial'].map((u) => (
                <button
                  key={u}
                  onClick={() => { setUnits(u); showToast(`Units set to ${u}.`, 'success') }}
                  className={`px-3 py-1.5 text-xs font-semibold ${units === u ? 'bg-gradient-to-r from-emerald to-forest text-white' : 'bg-[var(--app-surface)] text-ink-soft'}`}
                >
                  {u}
                </button>
              ))}
            </div>
          </div>
        </GlassCard>

        <GlassCard className="p-6">
          <div className="mb-4 flex items-center gap-2">
            <Wifi className="h-4.5 w-4.5 text-agri" />
            <p className="font-display text-sm font-bold text-ink">Connected Devices</p>
          </div>
          <div className="space-y-2">
            {['Soil Moisture Sensor — Field Alpha-7', 'Weather Station — Home Farm'].map((d) => (
              <div key={d} className="flex items-center justify-between rounded-xl bg-[var(--app-surface)] px-3.5 py-2.5 text-sm text-ink-soft">
                {d}
                <span className="rounded-full bg-emerald/15 px-2 py-0.5 text-[10px] font-bold text-agri">Connected</span>
              </div>
            ))}
          </div>
        </GlassCard>

        <GlassCard className="p-6">
          <div className="mb-4 flex items-center gap-2">
            <ShieldCheck className="h-4.5 w-4.5 text-agri" />
            <p className="font-display text-sm font-bold text-ink">Account</p>
          </div>
          <p className="mb-4 text-xs text-ink-soft">Manage your session and account security.</p>
          <button
            onClick={() => { logout(); navigate('/') }}
            className="inline-flex items-center gap-2 rounded-xl border border-danger/30 bg-danger/12 px-4 py-2.5 text-sm font-semibold text-danger hover:bg-danger/20"
          >
            <LogOut className="h-4 w-4" /> Log Out
          </button>
        </GlassCard>
      </div>
    </div>
  )
}
