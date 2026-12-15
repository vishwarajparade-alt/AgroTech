import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router-dom'
import { Mail, ArrowRight, CheckCircle2 } from 'lucide-react'
import AuthLayout from '../../components/auth/AuthLayout.jsx'

export default function ForgotPasswordPage() {
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm()
  const [sent, setSent] = useState(false)

  const onSubmit = async () => {
    await new Promise((r) => setTimeout(r, 600))
    setSent(true)
  }

  return (
    <AuthLayout title="Reset your password" subtitle="Enter your email and we'll send you a reset link.">
      {sent ? (
        <div className="flex flex-col items-center gap-3 rounded-2xl bg-emerald/10 px-5 py-8 text-center">
          <CheckCircle2 className="h-8 w-8 text-agri" />
          <p className="text-sm font-semibold text-ink">Check your inbox</p>
          <p className="text-xs text-ink-soft">We've sent a password reset link to your email address.</p>
        </div>
      ) : (
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <div>
            <label htmlFor="email" className="mb-1.5 block text-xs font-semibold text-ink-soft">Email Address</label>
            <div className="flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-3 shadow-sm focus-within:border-emerald">
              <Mail className="h-4 w-4 text-ink-soft" />
              <input
                id="email"
                type="email"
                placeholder="you@example.com"
                className="w-full bg-transparent text-sm text-ink placeholder:text-ink-soft/50 focus:outline-none"
                {...register('email', { required: 'Email is required' })}
              />
            </div>
            {errors.email && <p className="mt-1 text-xs text-danger">{errors.email.message}</p>}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="group flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest py-3 text-sm font-semibold text-white shadow-glow transition-colors disabled:opacity-70 btn-primary"
          >
            {isSubmitting ? 'Sending…' : 'Send Reset Link'}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
          </button>
        </form>
      )}

      <p className="mt-6 text-center text-sm text-ink-soft">
        Remembered your password?{' '}
        <Link to="/login" className="font-semibold text-agri hover:underline">Back to login</Link>
      </p>
    </AuthLayout>
  )
}
