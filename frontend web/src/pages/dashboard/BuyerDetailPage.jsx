import { ArrowLeft, ShieldAlert } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import GlassCard from '../../components/shared/GlassCard.jsx'

export default function BuyerDetailPage() {
  const navigate = useNavigate()

  return (
    <div className="flex min-h-[55vh] items-center justify-center py-10">
      <GlassCard className="max-w-lg p-7 text-center">
        <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-amber-100 text-amber-700"><ShieldAlert className="h-6 w-6" /></span>
        <h1 className="mt-4 font-display text-xl font-bold text-ink">Buyer details are not published</h1>
        <p className="mt-2 text-sm leading-relaxed text-ink-soft">The previous buyer detail pages contained unverified example contacts. Use official mandi channels to verify a buyer before contacting them.</p>
        <button type="button" onClick={() => navigate('/best-buyer')} className="btn-primary mt-5 inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold">
          <ArrowLeft className="h-4 w-4" /> Back to buyer discovery
        </button>
      </GlassCard>
    </div>
  )
}
