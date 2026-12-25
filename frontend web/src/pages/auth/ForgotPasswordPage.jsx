import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'
import { Mail, Phone, ShieldCheck, Lock, Eye, EyeOff, ArrowRight, CheckCircle2, RefreshCw } from 'lucide-react'
import AuthLayout from '../../components/auth/AuthLayout.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import {
  getOtpProviderStatus,
  requestForgotPasswordOtp,
  verifyForgotPasswordOtp,
  resetPasswordConfirm,
} from '../../services/farmerService.js'
import { PASSWORD_FORM_RULES, PASSWORD_HELPER_TEXT } from '../../utils/passwordValidation.js'

const inputWrap =
  'flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-3 shadow-sm focus-within:border-emerald'

function extractErrorMessage(err, fallback) {
  const detail = err?.response?.data?.detail
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join('. ')
  return detail || err?.message || fallback
}

export default function ForgotPasswordPage() {
  const [step, setStep] = useState('request') // 'request' | 'otp' | 'reset' | 'done'
  const [identifier, setIdentifier] = useState('')
  const [channel, setChannel] = useState('auto')
  const [resolvedChannel, setResolvedChannel] = useState('email')
  const [maskedTarget, setMaskedTarget] = useState('')
  const [resetToken, setResetToken] = useState('')
  const [cooldown, setCooldown] = useState(0)
  const [resending, setResending] = useState(false)
  const [showNewPw, setShowNewPw] = useState(false)
  const [showConfirmPw, setShowConfirmPw] = useState(false)
  const [formError, setFormError] = useState('')
  const [formSuccess, setFormSuccess] = useState('')
  const [providerCaps, setProviderCaps] = useState(null)

  const { showToast } = useToast()
  const navigate = useNavigate()

  const step1Form = useForm({ defaultValues: { channel: 'auto', identifier: '' } })
  const step2Form = useForm()
  const step3Form = useForm()

  const watchedIdentifier = step1Form.watch('identifier') || ''
  const isTypingMobile =
    !watchedIdentifier.includes('@') && /^(\+?91[\s-]?)?0?[6-9][\d\s-]{2,}$/.test(watchedIdentifier.trim())

  useEffect(() => {
    getOtpProviderStatus().then((caps) => setProviderCaps(caps)).catch(() => setProviderCaps(null))
  }, [])

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const t = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000)
    return () => clearInterval(t)
  }, [cooldown])

  const onRequestOtp = async (data) => {
    setFormError('')
    setFormSuccess('')
    try {
      const res = await requestForgotPasswordOtp(data.identifier, data.channel || 'auto')
      setIdentifier(data.identifier.trim())
      setChannel(data.channel || 'auto')
      setResolvedChannel(res.resolved_channel || res.channel || 'email')
      setMaskedTarget(res.masked_target || data.identifier.trim())
      setCooldown(res.cooldown_seconds || 60)
      setStep('otp')
      const okMsg = res.message || 'Verification OTP sent.'
      setFormSuccess(okMsg)
      showToast(okMsg, 'success')
    } catch (err) {
      const msg = extractErrorMessage(err, 'Could not send OTP right now.')
      setFormError(msg)
      showToast(msg, 'error')
    }
  }

  const onResendOtp = async () => {
    if (cooldown > 0 || resending) return
    setResending(true)
    setFormError('')
    setFormSuccess('')
    try {
      const res = await requestForgotPasswordOtp(identifier, resolvedChannel || channel)
      setMaskedTarget(res.masked_target || maskedTarget)
      setCooldown(res.cooldown_seconds || 60)
      const okMsg = res.message || 'A new verification OTP has been sent.'
      setFormSuccess(okMsg)
      showToast(okMsg, 'success')
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to resend OTP.')
      setFormError(msg)
      showToast(msg, 'error')
    } finally {
      setResending(false)
    }
  }

  const onVerifyOtp = async (data) => {
    setFormError('')
    setFormSuccess('')
    try {
      const res = await verifyForgotPasswordOtp(identifier, resolvedChannel, data.otp)
      setResetToken(res.reset_token)
      setStep('reset')
      const okMsg = res.message || 'OTP verified. Create your new password.'
      setFormSuccess(okMsg)
      showToast(okMsg, 'success')
    } catch (err) {
      const msg = extractErrorMessage(err, 'Invalid or expired OTP.')
      setFormError(msg)
      showToast(msg, 'error')
    }
  }

  const onResetPassword = async (data) => {
    setFormError('')
    if (data.new_password !== data.confirm_password) {
      step3Form.setError('confirm_password', { type: 'validate', message: 'Passwords do not match' })
      return
    }
    try {
      const res = await resetPasswordConfirm({
        reset_token: resetToken,
        new_password: data.new_password,
        confirm_password: data.confirm_password,
      })
      setStep('done')
      showToast(res.message || 'Password updated successfully.', 'success')
      setTimeout(() => navigate('/login', { replace: true }), 2200)
    } catch (err) {
      const msg = extractErrorMessage(err, 'Could not reset password.')
      setFormError(msg)
      showToast(msg, 'error')
    }
  }

  return (
    <AuthLayout
      title={
        step === 'request' ? 'Reset your password' :
        step === 'otp' ? 'Enter verification OTP' :
        step === 'reset' ? 'Create a new password' :
        'Password reset complete'
      }
      subtitle={
        step === 'request' ? 'Enter your registered email address or mobile number to receive a 6-digit OTP.' :
        step === 'otp' ? `Enter the 6-digit OTP sent to ${maskedTarget}.` :
        step === 'reset' ? 'Choose a strong password to secure your AgroTech AI account.' :
        'Your password has been securely updated.'
      }
    >
      {/* Step indicator */}
      {step !== 'done' && (
        <div className="mb-5 flex items-center justify-between gap-2 text-[11px] font-semibold">
          {[
            { id: 'request', label: '1. Contact' },
            { id: 'otp', label: '2. Verify OTP' },
            { id: 'reset', label: '3. New Password' },
          ].map((s) => {
            const active = step === s.id
            const done = (step === 'otp' && s.id === 'request') || (step === 'reset' && s.id !== 'reset')
            return (
              <div
                key={s.id}
                className={`flex-1 rounded-lg border px-2 py-1.5 text-center transition-colors ${
                  active ? 'border-emerald bg-emerald/10 text-agri' :
                  done ? 'border-emerald/40 bg-emerald/5 text-ink' :
                  'border-[var(--app-border)] text-ink-soft'
                }`}
              >
                {s.label}
              </div>
            )
          })}
        </div>
      )}

      {formError && (
        <div className="mb-4 rounded-xl border border-danger/30 bg-danger/10 px-3.5 py-2.5 text-xs font-medium text-danger">
          {formError}
        </div>
      )}

      {formSuccess && step !== 'done' && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-emerald/35 bg-emerald/10 px-3.5 py-2.5 text-xs font-medium text-agri">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{formSuccess}</span>
        </div>
      )}

      {step === 'request' && (
        <form onSubmit={step1Form.handleSubmit(onRequestOtp)} className="space-y-4" noValidate>
          <div>
            <label htmlFor="identifier" className="mb-1.5 block text-xs font-semibold text-ink-soft">
              Registered Email or 10-Digit Mobile Number *
            </label>
            <div className={inputWrap}>
              {isTypingMobile ? (
                <Phone className="h-4 w-4 shrink-0 text-agri" aria-label="Mobile number" />
              ) : (
                <Mail className="h-4 w-4 shrink-0 text-ink-soft" aria-label="Email address" />
              )}
              <input
                id="identifier"
                type="text"
                autoComplete="username"
                placeholder="farmer@example.com or 9876543210"
                className="w-full bg-transparent text-sm text-ink placeholder:text-ink-soft/50 focus:outline-none"
                {...step1Form.register('identifier', {
                  required: 'Enter your registered email or mobile number',
                  validate: (v) => {
                    const val = (v || '').trim()
                    const isEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val)
                    const digits = val.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '').replace(/^0(?=\d{10}$)/, '')
                    const isMobile = /^[6-9]\d{9}$/.test(digits)
                    return (isEmail || isMobile) || 'Enter a valid email address or 10-digit Indian mobile number (+91)'
                  },
                })}
              />
            </div>
            {step1Form.formState.errors.identifier && (
              <p className="mt-1 text-xs text-danger">{step1Form.formState.errors.identifier.message}</p>
            )}
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="channel" className="block text-xs font-semibold text-ink-soft">
                Delivery Method
              </label>
              {providerCaps && (
                <span className="text-[10px] text-ink-soft">
                  Email: {providerCaps.email ? 'Ready' : 'Not configured'} · SMS: {providerCaps.sms ? 'Ready' : 'Not configured'}
                </span>
              )}
            </div>
            <div className="grid grid-cols-3 gap-2">
              {[
                { value: 'auto', label: 'Auto Match', Icon: ShieldCheck },
                { value: 'email', label: 'Email OTP', Icon: Mail },
                { value: 'mobile', label: 'SMS OTP', Icon: Phone },
              ].map((opt) => (
                <label
                  key={opt.value}
                  className="flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-2.5 text-xs font-semibold text-ink-soft has-[:checked]:border-emerald has-[:checked]:bg-emerald/10 has-[:checked]:text-agri"
                >
                  <input
                    type="radio"
                    value={opt.value}
                    defaultChecked={opt.value === 'auto'}
                    className="sr-only"
                    {...step1Form.register('channel')}
                  />
                  <opt.Icon className="h-3.5 w-3.5" />
                  <span>{opt.label}</span>
                </label>
              ))}
            </div>
          </div>

          <button
            type="submit"
            disabled={step1Form.formState.isSubmitting}
            className="group flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest py-3 text-sm font-semibold text-white shadow-glow transition-colors disabled:opacity-70 btn-primary"
          >
            {step1Form.formState.isSubmitting ? 'Sending OTP…' : 'Send Verification OTP'}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
          </button>
        </form>
      )}

      {step === 'otp' && (
        <form onSubmit={step2Form.handleSubmit(onVerifyOtp)} className="space-y-4" noValidate>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-3.5 py-2.5 text-xs text-ink-soft">
            OTP sent via <strong className="text-ink uppercase">{resolvedChannel}</strong> to{' '}
            <strong className="text-ink">{maskedTarget}</strong>. Valid for 10 minutes.
          </div>

          <div>
            <label htmlFor="otp" className="mb-1.5 block text-xs font-semibold text-ink-soft">
              6-Digit Verification OTP *
            </label>
            <div className={inputWrap}>
              <ShieldCheck className="h-4 w-4 shrink-0 text-agri" />
              <input
                id="otp"
                type="text"
                inputMode="numeric"
                maxLength={6}
                autoComplete="one-time-code"
                placeholder="Enter 6-digit OTP"
                className="w-full bg-transparent text-base font-bold tracking-[0.35em] text-ink placeholder:tracking-normal placeholder:font-normal placeholder:text-sm placeholder:text-ink-soft/50 focus:outline-none"
                {...step2Form.register('otp', {
                  required: 'Verification OTP is required',
                  pattern: { value: /^\d{6}$/, message: 'Enter the exact 6-digit numeric OTP' },
                })}
              />
            </div>
            {step2Form.formState.errors.otp && (
              <p className="mt-1 text-xs text-danger">{step2Form.formState.errors.otp.message}</p>
            )}
          </div>

          <button
            type="submit"
            disabled={step2Form.formState.isSubmitting}
            className="group flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest py-3 text-sm font-semibold text-white shadow-glow transition-colors disabled:opacity-70 btn-primary"
          >
            {step2Form.formState.isSubmitting ? 'Verifying OTP…' : 'Verify OTP'}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
          </button>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
            <button
              type="button"
              onClick={() => { setStep('request'); setFormError('') }}
              className="font-medium text-ink-soft hover:text-agri hover:underline"
            >
              Change email / mobile
            </button>
            <button
              type="button"
              disabled={cooldown > 0 || resending}
              onClick={onResendOtp}
              className="inline-flex items-center gap-1.5 font-semibold text-agri disabled:text-ink-soft disabled:cursor-not-allowed hover:underline"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${resending ? 'animate-spin' : ''}`} />
              {cooldown > 0 ? `Resend OTP in ${cooldown}s` : resending ? 'Resending…' : 'Resend OTP'}
            </button>
          </div>
        </form>
      )}

      {step === 'reset' && (
        <form onSubmit={step3Form.handleSubmit(onResetPassword)} className="space-y-4" noValidate>
          <div>
            <label htmlFor="new_password" className="mb-1.5 block text-xs font-semibold text-ink-soft">
              New Password *
            </label>
            <div className={inputWrap}>
              <Lock className="h-4 w-4 shrink-0 text-ink-soft" />
              <input
                id="new_password"
                type={showNewPw ? 'text' : 'password'}
                autoComplete="new-password"
                placeholder="Min 5 chars, letters & numbers"
                className="w-full bg-transparent text-sm text-ink placeholder:text-ink-soft/50 focus:outline-none"
                {...step3Form.register('new_password', PASSWORD_FORM_RULES)}
              />
              <button type="button" onClick={() => setShowNewPw((s) => !s)} className="text-ink-soft">
                {showNewPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
            {step3Form.formState.errors.new_password && (
              <p className="mt-1 text-xs text-danger">{step3Form.formState.errors.new_password.message}</p>
            )}
            <p className="mt-1 text-[11px] text-ink-soft">{PASSWORD_HELPER_TEXT}</p>
          </div>

          <div>
            <label htmlFor="confirm_password" className="mb-1.5 block text-xs font-semibold text-ink-soft">
              Confirm New Password *
            </label>
            <div className={inputWrap}>
              <Lock className="h-4 w-4 shrink-0 text-ink-soft" />
              <input
                id="confirm_password"
                type={showConfirmPw ? 'text' : 'password'}
                autoComplete="new-password"
                placeholder="Re-enter your new password"
                className="w-full bg-transparent text-sm text-ink placeholder:text-ink-soft/50 focus:outline-none"
                {...step3Form.register('confirm_password', {
                  required: 'Please confirm your new password',
                  validate: (val) => val === step3Form.getValues('new_password') || 'Passwords do not match',
                })}
              />
              <button type="button" onClick={() => setShowConfirmPw((s) => !s)} className="text-ink-soft">
                {showConfirmPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
            {step3Form.formState.errors.confirm_password && (
              <p className="mt-1 text-xs text-danger">{step3Form.formState.errors.confirm_password.message}</p>
            )}
          </div>

          <button
            type="submit"
            disabled={step3Form.formState.isSubmitting}
            className="group flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest py-3 text-sm font-semibold text-white shadow-glow transition-colors disabled:opacity-70 btn-primary"
          >
            {step3Form.formState.isSubmitting ? 'Saving new password…' : 'Update Password'}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
          </button>
        </form>
      )}

      {step === 'done' && (
        <div className="flex flex-col items-center gap-3 rounded-2xl bg-emerald/10 px-5 py-8 text-center">
          <CheckCircle2 className="h-9 w-9 text-agri" />
          <p className="text-base font-bold text-ink">Password updated successfully!</p>
          <p className="text-xs text-ink-soft">Redirecting you to the login page cleanly…</p>
          <Link
            to="/login"
            className="mt-2 inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-xs font-semibold text-white shadow-glow btn-primary"
          >
            Go to Login <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}

      <p className="mt-6 text-center text-sm text-ink-soft">
        Remembered your password?{' '}
        <Link to="/login" className="font-semibold text-agri hover:underline">Back to login</Link>
      </p>
    </AuthLayout>
  )
}
