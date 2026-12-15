import { Leaf } from 'lucide-react'

export function PageLoader({ label = 'Loading…' }) {
  return (
    <div className="flex min-h-[40vh] flex-col items-center justify-center gap-3">
      <span className="flex h-12 w-12 animate-spin-slow items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest shadow-glow">
        <Leaf className="h-5 w-5 text-white" />
      </span>
      <p className="text-sm font-medium text-ink-soft">{label}</p>
    </div>
  )
}

export function SkeletonCard({ className = '' }) {
  return <div className={`skeleton rounded-2xl ${className}`} />
}

export function SkeletonRow({ className = '' }) {
  return <div className={`skeleton h-4 rounded-lg ${className}`} />
}
