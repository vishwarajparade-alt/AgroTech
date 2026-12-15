import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Gauge, ShieldAlert, Wallet, CloudSun, ArrowRight, BrainCircuit } from 'lucide-react'
import SectionHeader from '../shared/SectionHeader.jsx'
import StatsCard from '../shared/StatsCard.jsx'
import ModuleCard from '../shared/ModuleCard.jsx'
import GlassCard from '../shared/GlassCard.jsx'
import { MODULE_LIST } from '../../data/modules.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { t } from '../../data/translations.js'
import { getForecast } from '../../services/weatherService.js'

const gridModules = MODULE_LIST.filter((m) => !['dashboard', 'chat', 'decision-engine', 'crop-recommendation'].includes(m.id))

export default function Overview() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const { lang } = useLanguage()
  const [rainProbability, setRainProbability] = useState(null)
  const firstName = user?.name?.trim().split(/\s+/)[0] || (lang === 'mr' ? 'शेतकरी' : lang === 'hi' ? 'किसान' : 'Farmer')

  const quickStats = [
    { icon: Gauge, label: t('overview.cropSuccessScore', lang), value: '87', tone: 'from-emerald to-forest', trend: '+4' },
    { icon: ShieldAlert, label: t('overview.riskIndex', lang), value: '18%', tone: 'from-wheat to-earth', trend: '-2%' },
    { icon: Wallet, label: t('overview.projectedProfit', lang), value: '₹45,600', tone: 'from-sky to-emerald', trend: '+6.5%' },
    { icon: CloudSun, label: t('overview.rainProbability', lang), value: rainProbability == null ? '—' : `${rainProbability}%`, tone: 'from-sky to-forest' },
  ]

  useEffect(() => {
    let active = true
    getForecast(user)
      .then((days) => {
        if (active) setRainProbability(days[0]?.rain ?? null)
      })
      .catch(() => {
        if (active) setRainProbability(null)
      })
    return () => { active = false }
  }, [user])

  const localizedGreeting = lang === 'mr'
    ? `नमस्कार, ${firstName} भाऊ 👋`
    : lang === 'hi'
    ? `नमस्ते, ${firstName} जी 👋`
    : `Good to see you, ${firstName} 👋`

  const localizedDescription = lang === 'mr'
    ? 'तुमच्या शेताची आजची ताजी स्थिती — अॅग्रोटेक एआय द्वारे विश्लेषित.'
    : lang === 'hi'
    ? 'आपके खेत की आज की वास्तविक स्थिति — एग्रोटेक एआई द्वारा विश्लेषित।'
    : "Here's where your farm stands today, powered by the AgroTech AI Decision Engine."

  return (
    <div>
      <SectionHeader
        eyebrow={t('common.welcomeBack', lang)}
        title={localizedGreeting}
        description={localizedDescription}
        action={
          <button
            onClick={() => navigate('/ai-chat')}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2.5 text-sm font-semibold text-white shadow-glow btn-primary"
          >
            {t('common.askAi', lang)}
            <ArrowRight className="h-4 w-4" />
          </button>
        }
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {quickStats.map((s) => (
          <StatsCard key={s.label} {...s} />
        ))}
      </div>

      <GlassCard className="mt-6 flex flex-col items-center gap-4 p-6 sm:flex-row sm:justify-between">
        <div className="flex items-center gap-4">
          <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-forest via-emerald to-olive shadow-glow animate-glow-pulse">
            <BrainCircuit className="h-7 w-7 text-white" />
          </span>
          <div>
            <p className="font-display text-base font-bold text-ink">
              {t('overview.decisionEngineCardTitle', lang)}
            </p>
            <p className="mt-0.5 text-sm text-ink-soft">
              {t('overview.decisionEngineCardDesc', lang)}
            </p>
          </div>
        </div>
        <button
          onClick={() => navigate('/decision-engine')}
          className="w-full shrink-0 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-5 py-2.5 text-sm font-semibold text-ink shadow-sm hover:border-emerald/40 hover:text-agri sm:w-auto"
        >
          {t('overview.viewEngine', lang)}
        </button>
      </GlassCard>

      <div className="mt-8">
        <p className="mb-4 text-xs font-bold uppercase tracking-wide text-ink-soft">
          {t('overview.allAiModules', lang)}
        </p>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4">
          {gridModules.map((m, i) => (
            <ModuleCard key={m.id} module={m} delay={i * 0.03} onClick={() => navigate(m.path)} />
          ))}
        </div>
      </div>
    </div>
  )
}
