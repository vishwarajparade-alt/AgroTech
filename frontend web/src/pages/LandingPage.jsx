import LandingNavbar from '../components/landing/LandingNavbar.jsx'
import LandingHero from '../components/landing/LandingHero.jsx'
import LandingStats from '../components/landing/LandingStats.jsx'
import LandingDecisionEngine from '../components/landing/LandingDecisionEngine.jsx'
import LandingHowItWorks from '../components/landing/LandingHowItWorks.jsx'
import LandingModules from '../components/landing/LandingModules.jsx'
import LandingCTA from '../components/landing/LandingCTA.jsx'
import LandingFooter from '../components/landing/LandingFooter.jsx'

export default function LandingPage() {
  return (
    <div className="min-h-screen overflow-x-hidden bg-app font-body text-ink">
      <LandingNavbar />
      <main>
        <LandingHero />
        <LandingStats />
        <LandingDecisionEngine />
        <LandingHowItWorks />
        <LandingModules />
        <LandingCTA />
      </main>
      <LandingFooter />
    </div>
  )
}
