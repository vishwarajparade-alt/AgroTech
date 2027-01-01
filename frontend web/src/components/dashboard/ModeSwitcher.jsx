import { Check, Compass, Lock, Tractor } from 'lucide-react'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'

const MODE_CARDS = [
  {
    id: APP_MODES.DAILY_USE,
    title: 'DAILY USE',
    hiLabel: 'दैनिक उपयोग',
    mrLabel: 'दैनंदिन वापर',
    icon: Compass,
    testId: 'home-mode-card-daily-use',
    subtitle: 'Public agricultural guidance and everyday farming tools — ready immediately with no farm profile required.',
    features: [
      'General agricultural information',
      'Crop guidance and recommendations',
      'Weather and climate',
      'AgroTech Guide',
      'Public agricultural intelligence',
    ],
  },
  {
    id: APP_MODES.MY_FARM,
    title: 'MY FARM',
    hiLabel: 'मेरा खेत',
    mrLabel: 'माझे शेत',
    icon: Tractor,
    testId: 'home-mode-card-my-farm',
    subtitle: 'Personalized farm management workspace connected to your saved farmer profile, acreage, and farm records.',
    features: [
      'Personal farmer profile',
      'My plots and crop allocations',
      'Budget and actual expenses',
      'Seasonal planner',
      'Disease and harvest history',
      'Market and financial reports',
      'Personal farm intelligence',
    ],
  },
]

export function HomeModeSelectionCards({ className = '' }) {
  const { isDailyUse, isMyFarm, setAppMode, syncingMode } = useAppMode()
  const { user } = useAuth()
  const { lang } = useLanguage()
  const isAuthenticated = Boolean(user)

  const heading =
    lang === 'mr'
      ? 'तुमचा वापर मोड निवडा'
      : lang === 'hi'
      ? 'अपना उपयोग मोड चुनें'
      : 'Choose Your Workspace Mode'

  const subheading =
    lang === 'mr'
      ? 'सर्वसामान्य शेती मार्गदर्शनासाठी Daily Use किंवा वैयक्तिक शेत व्यवस्थापनासाठी My Farm निवडा.'
      : lang === 'hi'
      ? 'सामान्य कृषि मार्गदर्शन के लिए Daily Use या निजी खेत प्रबंधन के लिए My Farm चुनें।'
      : 'Switch anytime between Everyday Daily Use guidance and your personal My Farm workspace.'

  return (
    <section
      aria-label="Home workspace mode selection"
      data-testid="home-mode-selection"
      className={className}
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-xs font-bold uppercase tracking-wider text-agri">{heading}</p>
          <p className="mt-0.5 text-xs text-ink-soft">{subheading}</p>
        </div>

        <span
          data-testid="active-mode-badge"
          className="inline-flex items-center gap-2 rounded-full border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1 text-[11px] font-semibold text-ink shadow-xs"
        >
          <span className="h-2 w-2 rounded-full bg-agri" />
          <span>Active: {isMyFarm ? 'MY FARM' : 'DAILY USE'}</span>
          {syncingMode && <span className="text-ink-soft">(Saving...)</span>}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {MODE_CARDS.map((card) => {
          const Icon = card.icon
          const selected = card.id === APP_MODES.DAILY_USE ? isDailyUse : isMyFarm
          const isMyFarmCard = card.id === APP_MODES.MY_FARM
          const localizedSub = lang === 'mr' ? card.mrLabel : lang === 'hi' ? card.hiLabel : null

          return (
            <button
              key={card.id}
              type="button"
              onClick={() => setAppMode(card.id)}
              aria-pressed={selected}
              data-testid={card.testId}
              className={`group flex h-full w-full cursor-pointer flex-col justify-between rounded-2xl p-4 text-left transition-all sm:p-5 ${
                selected
                  ? 'border-2 border-agri bg-gradient-to-br from-emerald/12 via-[var(--app-surface)] to-forest/8 shadow-glow ring-2 ring-agri/20'
                  : 'border border-[var(--app-border)] bg-[var(--app-surface)] shadow-card hover:border-agri/55 hover:bg-emerald/5'
              }`}
            >
              <div>
                <div className="flex items-center justify-between gap-2.5">
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition-colors sm:h-11 sm:w-11 ${
                        selected
                          ? 'bg-gradient-to-br from-emerald to-forest text-white shadow-sm'
                          : 'bg-[var(--app-bg)] text-ink-soft group-hover:text-agri'
                      }`}
                    >
                      <Icon className="h-5 w-5" />
                    </span>

                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                        <h2 className="font-display text-base font-bold tracking-tight text-ink sm:text-lg">
                          {card.title}
                        </h2>
                        {localizedSub && (
                          <span className="text-xs font-medium text-ink-soft">· {localizedSub}</span>
                        )}
                      </div>
                    </div>
                  </div>

                  {selected ? (
                    <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-gradient-to-r from-emerald to-forest px-2.5 py-1 text-[11px] font-bold text-white shadow-xs">
                      <Check className="h-3.5 w-3.5" />
                      Selected
                    </span>
                  ) : isMyFarmCard && !isAuthenticated ? (
                    <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-amber-500/35 bg-amber-500/10 px-2.5 py-1 text-[11px] font-semibold text-amber-700 dark:text-amber-300">
                      <Lock className="h-3 w-3" />
                      Sign In Required
                    </span>
                  ) : (
                    <span className="inline-flex shrink-0 items-center rounded-full border border-[var(--app-border)] bg-[var(--app-bg)] px-2.5 py-1 text-[11px] font-semibold text-ink-soft group-hover:border-agri/50 group-hover:text-agri">
                      Select
                    </span>
                  )}
                </div>

                <p className="mt-2.5 text-xs leading-relaxed text-ink-soft">{card.subtitle}</p>

                <ul className="mt-3.5 space-y-1.5">
                  {card.features.map((feature) => (
                    <li key={feature} className="flex items-start gap-2 text-xs leading-snug text-ink-soft">
                      <span
                        className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
                          selected ? 'bg-agri' : 'bg-ink-soft/45 group-hover:bg-agri/70'
                        }`}
                      />
                      <span className={selected ? 'font-medium text-ink' : ''}>{feature}</span>
                    </li>
                  ))}
                </ul>
              </div>

              {isMyFarmCard ? (
                <div
                  className={`mt-4 flex items-center gap-1.5 border-t border-[var(--app-border)] pt-3 text-[11px] font-medium ${
                    isAuthenticated ? 'text-agri' : 'text-amber-700 dark:text-amber-300'
                  }`}
                >
                  {isAuthenticated ? (
                    <>
                      <Check className="h-3.5 w-3.5 shrink-0" />
                      <span>Connected to your authenticated farmer account.</span>
                    </>
                  ) : (
                    <>
                      <Lock className="h-3.5 w-3.5 shrink-0" />
                      <span>
                        {selected
                          ? 'Sign in below with your farmer account to view private farm records.'
                          : 'Requires farmer login to access saved plots, expenses, and reports.'}
                      </span>
                    </>
                  )}
                </div>
              ) : (
                <div className="mt-4 flex items-center gap-1.5 border-t border-[var(--app-border)] pt-3 text-[11px] font-medium text-agri">
                  <Compass className="h-3.5 w-3.5 shrink-0" />
                  <span>Public agricultural mode — personal farm financials stay hidden.</span>
                </div>
              )}
            </button>
          )
        })}
      </div>
    </section>
  )
}

export default function ModeSwitcher({ compact = false, fullWidth = false, variant = 'pill', className = '' }) {
  const { appMode, setAppMode } = useAppMode()
  const { lang } = useLanguage()

  if (variant === 'cards') {
    return <HomeModeSelectionCards className={className} />
  }

  const labels = {
    daily: lang === 'mr' ? 'दैनंदिन वापर' : lang === 'hi' ? 'दैनिक उपयोग' : 'Daily Use',
    myFarm: lang === 'mr' ? 'माझे शेत' : lang === 'hi' ? 'मेरा खेत' : 'My Farm',
  }

  return (
    <div
      role="group"
      aria-label="Application mode"
      data-testid="app-mode-switcher"
      className={`inline-flex items-center rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-0.5 shadow-xs ${
        fullWidth ? 'w-full' : ''
      }`}
    >
      <button
        type="button"
        onClick={() => setAppMode(APP_MODES.DAILY_USE)}
        aria-pressed={appMode === APP_MODES.DAILY_USE}
        className={`inline-flex items-center justify-center rounded-lg font-semibold transition-all ${
          fullWidth ? 'flex-1 gap-1.5 py-1.5 text-xs' : compact ? 'gap-1 px-2 py-1 text-[11px]' : 'gap-1.5 px-3 py-1.5 text-xs'
        } ${
          appMode === APP_MODES.DAILY_USE
            ? 'bg-gradient-to-r from-emerald to-forest text-white shadow-sm'
            : 'text-ink-soft hover:text-ink'
        }`}
      >
        <Compass className={`${compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} shrink-0`} />
        <span>{labels.daily}</span>
      </button>
      <button
        type="button"
        onClick={() => setAppMode(APP_MODES.MY_FARM)}
        aria-pressed={appMode === APP_MODES.MY_FARM}
        className={`inline-flex items-center justify-center rounded-lg font-semibold transition-all ${
          fullWidth ? 'flex-1 gap-1.5 py-1.5 text-xs' : compact ? 'gap-1 px-2 py-1 text-[11px]' : 'gap-1.5 px-3 py-1.5 text-xs'
        } ${
          appMode === APP_MODES.MY_FARM
            ? 'bg-gradient-to-r from-emerald to-forest text-white shadow-sm'
            : 'text-ink-soft hover:text-ink'
        }`}
      >
        <Tractor className={`${compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} shrink-0`} />
        <span>{labels.myFarm}</span>
      </button>
    </div>
  )
}
