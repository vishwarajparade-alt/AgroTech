import { useEffect, useState } from 'react'
import { CloudSun, Droplets, Wind, ShieldAlert, Sparkles } from 'lucide-react'
import ProgressRing from '../shared/ProgressRing.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { t } from '../../data/translations.js'
import { getCurrentWeather } from '../../services/weatherService.js'

export default function RightPanel() {
  const { user } = useAuth()
  const { lang } = useLanguage()
  const [weather, setWeather] = useState(null)

  useEffect(() => {
    let active = true
    getCurrentWeather(user).then((data) => {
      if (active) setWeather(data)
    }).catch(() => {
      if (active) setWeather(null)
    })
    return () => { active = false }
  }, [user])

  const copy = {
    farmWeather: lang === 'mr' ? 'तुमच्या शेतातील हवामान' : lang === 'hi' ? 'आपके खेत का मौसम' : 'Your farm weather',
    humidity: lang === 'mr' ? 'आर्द्रता' : lang === 'hi' ? 'आर्द्रता' : 'humidity',
    onTrack: lang === 'mr' ? 'योग्य मार्गावर' : lang === 'hi' ? 'सही दिशा में' : 'On track',
    scoreGain: lang === 'mr' ? '+4 गुण या आठवड्यात वाढले' : lang === 'hi' ? '+4 अंक इस सप्ताह बढ़े' : '+4 points this week',
    pestRisk: lang === 'mr' ? 'मध्यम कीड जोखीम — मावा (aphid) वाढण्याची शक्यता' : lang === 'hi' ? 'मध्यम कीट जोखिम — माहू (aphid) का प्रकोप संभव' : 'Medium pest risk — aphid activity rising nearby.',
    tipTitle: lang === 'mr' ? 'आजचा एआय सल्ला' : lang === 'hi' ? 'आज की एआई सलाह' : 'AI Tip of the Day',
    tipText: lang === 'mr'
      ? 'पाऊस सुरू होण्यापूर्वी शाकीय वाढीस मदत होण्यासाठी पुढील 3 दिवसांत नत्राचा (युरिया) दुसरा डोस द्या.'
      : lang === 'hi'
      ? 'बारिश शुरू होने से पहले वानस्पतिक वृद्धि के लिए अगले 3 दिनों के भीतर नाइट्रोजन (यूरिया) का छिड़काव/प्रयोग करें।'
      : 'Top-dress nitrogen within the next 3 days to support the vegetative stage before the forecast rain.',
  }

  return (
    <aside className="no-scrollbar hidden w-80 shrink-0 space-y-4 overflow-y-auto border-l border-[var(--app-border)] bg-[var(--app-bg)] p-5 xl:block">
      {/* Weather */}
      <div className="glass-strong rounded-[18px] p-4">
        <div className="flex items-center justify-between">
          <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">{weather?.location || copy.farmWeather}</p>
          <CloudSun className="h-5 w-5 text-info" />
        </div>
        <p className="mt-2 font-display text-3xl font-extrabold text-ink">{weather?.temperature != null ? `${Math.round(weather.temperature)}°C` : '—'}</p>
        <p className="text-xs text-ink-soft">
          {weather
            ? `${weather.condition} · ${lang === 'mr' ? 'पाऊस शक्यता' : lang === 'hi' ? 'बारिश संभावना' : 'Rain chance'} ${weather.rainChance ?? '—'}%`
            : (lang === 'mr' ? 'हवामानासाठी प्रोफाइलमध्ये गाव व जिल्हा जोडा.' : lang === 'hi' ? 'मौसम के लिए प्रोफाइल में गांव व जिला जोड़ें।' : 'Add your village and district to your profile for local weather.')}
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
      </div>

      {/* Crop success + risk */}
      <div className="glass-strong rounded-[18px] p-4">
        <p className="text-xs font-bold uppercase tracking-wide text-ink-soft">{t('overview.cropSuccessScore', lang)}</p>
        <div className="mt-2 flex items-center gap-4">
          <ProgressRing value={87} size={76} stroke={7} tone="var(--app-primary)" />
          <div>
            <p className="text-sm font-semibold text-agri">{copy.onTrack}</p>
            <p className="mt-1 text-xs leading-relaxed text-ink-soft">
              {copy.scoreGain}
            </p>
          </div>
        </div>
        <div className="mt-4 flex items-center gap-2 rounded-lg bg-wheat/12 px-3 py-2 text-xs font-medium text-lime">
          <ShieldAlert className="h-4 w-4 shrink-0 text-lime" />
          {copy.pestRisk}
        </div>
      </div>

      {/* Tip of the day */}
      <div className="rounded-[18px] border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-lime" />
          <p className="text-xs font-bold uppercase tracking-wide text-lime">{copy.tipTitle}</p>
        </div>
        <p className="mt-2 text-sm leading-relaxed text-ink">
          {copy.tipText}
        </p>
      </div>
    </aside>
  )
}
