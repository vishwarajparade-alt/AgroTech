import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Mail, Lock, Eye, EyeOff, ArrowRight } from 'lucide-react'
import AuthLayout from '../../components/auth/AuthLayout.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'

export default function LoginPage() {
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm({
    defaultValues: { email: localStorage.getItem('agrotech_registered_email') || '' },
  })
  const [showPw, setShowPw] = useState(false)
  const { login } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()
  const location = useLocation()

  const onSubmit = async (data) => {
    try {
      const farmer = await login({ email: data.email, password: data.password })
      showToast(`Welcome back, ${farmer.name || 'Farmer'}!`, 'success')
      const requestedPath = location.state?.from?.pathname
      navigate(requestedPath?.startsWith('/') ? requestedPath : '/profile', { replace: true })
    } catch (err) {
      const detail = err.response?.data?.detail
      const message = Array.isArray(detail)
        ? detail.map((item) => item.msg).join('. ')
        : detail || err.message || 'Could not connect to the login server.'
      showToast(message, 'error')
    }
  }

  return (
    <AuthLayout title="Welcome back" subtitle="Log in to continue to your AI farming workspace.">
      {location.state?.sessionExpired && (
        <div className="mb-4 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs font-medium text-ink">
          Your previous session expired. Please log in again to continue.
        </div>
      )}
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        <div>
          <label htmlFor="email" className="mb-1.5 block text-xs font-semibold text-ink-soft">Email Address or Mobile Number</label>
          <div className="flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-3 shadow-sm focus-within:border-emerald">
            <Mail className="h-4 w-4 text-ink-soft" />
            <input
              id="email"
              type="text"
              autoComplete="username"
              placeholder="farmer@example.com or 9876543210"
              className="w-full bg-transparent text-sm text-ink placeholder:text-ink-soft/50 focus:outline-none"
              {...register('email', {
                required: 'Email address or mobile number is required',
                validate: (val) => {
                  const s = (val || '').trim()
                  const isEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s)
                  const isMobile = /^[6-9]\d{9}$/.test(s.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, ''))
                  return (isEmail || isMobile) || 'Enter a valid email address or 10-digit mobile number'
                },
              })}
            />
          </div>
          {errors.email && <p className="mt-1 text-xs text-danger">{errors.email.message}</p>}
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <label htmlFor="password" className="block text-xs font-semibold text-ink-soft">Password</label>
            <Link to="/forgot-password" className="text-xs font-semibold text-agri hover:underline">Forgot password?</Link>
          </div>
          <div className="flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-3 shadow-sm focus-within:border-emerald">
            <Lock className="h-4 w-4 text-ink-soft" />
            <input
              id="password"
              type={showPw ? 'text' : 'password'}
              autoComplete="current-password"
              placeholder="••••••••"
              className="w-full bg-transparent text-sm text-ink placeholder:text-ink-soft/50 focus:outline-none"
              {...register('password', {
                required: 'Password is required',
              })}
            />
            <button type="button" onClick={() => setShowPw((s) => !s)} className="text-ink-soft">
              {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          {errors.password && <p className="mt-1 text-xs text-danger">{errors.password.message}</p>}
        </div>

        <button
          type="submit"
          disabled={isSubmitting}
          className="group flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest py-3 text-sm font-semibold text-white shadow-glow transition-colors disabled:opacity-70 btn-primary"
        >
          {isSubmitting ? 'Logging in…' : 'Log In'}
          <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
        </button>
      </form>

      <p className="mt-6 text-center text-sm text-ink-soft">
        New to AgroTech AI?{' '}
        <Link to="/register" className="font-semibold text-agri hover:underline">Create an account</Link>
      </p>
    </AuthLayout>
  )
}
