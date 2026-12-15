import { Link } from 'react-router-dom'
import { Wheat } from 'lucide-react'

export default function NotFoundPage() {
  return (
    <div className="bg-app flex min-h-screen flex-col items-center justify-center px-4 text-center">
      <span className="mb-5 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest shadow-glow">
        <Wheat className="h-6 w-6 text-white" />
      </span>
      <h1 className="font-display text-3xl font-extrabold text-ink">404</h1>
      <p className="mt-2 max-w-sm text-sm text-ink-soft">This field hasn't been planted yet. Let's get you back to solid ground.</p>
      <Link to="/" className="mt-6 rounded-xl bg-gradient-to-r from-emerald to-forest px-6 py-3 text-sm font-semibold text-white shadow-glow btn-primary">
        Back to Home
      </Link>
    </div>
  )
}
