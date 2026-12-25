import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, ShieldCheck, Mail, Phone, RefreshCw, Eye, EyeOff } from 'lucide-react'
import AuthLayout from '../../components/auth/AuthLayout.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { INDIAN_STATES_AND_UTS } from '../../data/indianStates.js'
import { requestRegistrationOtp, verifyRegistrationOtp } from '../../services/farmerService.js'
import { PASSWORD_FORM_RULES, PASSWORD_HELPER_TEXT } from '../../utils/passwordValidation.js'

const field =
  'w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-soft/50 shadow-sm focus:border-emerald focus:outline-none transition-colors'
const label = 'mb-1.5 block text-xs font-semibold text-ink-soft'
const errorText = 'mt-1 text-xs text-danger font-medium'

function extractErrorMessage(err, fallback) {
  const detail = err?.response?.data?.detail
  if (Array.isArray(detail)) return detail.map((item) => item.msg).join('. ')
  return detail || err?.message || fallback
}

export default function RegisterPage() {
  const [step, setStep] = useState('form') // 'form' | 'otp'
  const [pendingPayload, setPendingPayload] = useState(null)
  const [maskedTarget, setMaskedTarget] = useState('')
  const [otpCode, setOtpCode] = useState('')
  const [otpError, setOtpError] = useState('')
  const [verifying, setVerifying] = useState(false)
  const [resending, setResending] = useState(false)
  const [cooldown, setCooldown] = useState(0)
  const [showPw, setShowPw] = useState(false)

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm({
    defaultValues: {
      state: 'Maharashtra',
      district: 'Nashik',
      village: 'Sinnar',
      farmArea: '6.4 acres',
      soilType: 'Black Cotton Soil',
      water: 'Moderate (borewell + canal)',
      currentCrop: 'Soybean',
      language: 'English',
      verificationChannel: 'email',
    },
  })

  const { completeOtpRegistration } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const timer = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000)
    return () => clearInterval(timer)
  }, [cooldown])

  const onSubmitRegistration = async (data) => {
    setOtpError('')
    try {
      const res = await requestRegistrationOtp(data)
      setPendingPayload({ ...data, email: res.email || data.email, mobile: res.mobile || data.mobile })
      setMaskedTarget(res.masked_target || data.email)
      setCooldown(res.cooldown_seconds || 60)
      setOtpCode('')
      setStep('otp')
      showToast(res.message || 'Verification OTP sent!', 'success')
    } catch (err) {
      const message = extractErrorMessage(err, 'Could not connect to the registration server.')
      setOtpError(message)
      showToast(message, 'error')
    }
  }

  const handleVerifyOtp = async (e) => {
    e.preventDefault()
    setOtpError('')
    const trimmed = otpCode.replace(/\D/g, '')
    if (trimmed.length !== 6) {
      setOtpError('Enter the 6-digit numeric OTP.')
      return
    }
    setVerifying(true)
    try {
      const farmer = await verifyRegistrationOtp({
        email: pendingPayload.email,
        mobile: pendingPayload.mobile,
        channel: pendingPayload.verificationChannel || 'email',
        otp: trimmed,
      })
      completeOtpRegistration(farmer)
      showToast(`Verified! Welcome, ${farmer.name}!`, 'success')
      navigate('/profile')
    } catch (err) {
      const message = extractErrorMessage(err, 'OTP verification failed.')
      setOtpError(message)
      showToast(message, 'error')
    } finally {
      setVerifying(false)
    }
  }

  const handleResendOtp = async () => {
    if (cooldown > 0 || resending || !pendingPayload) return
    setResending(true)
    setOtpError('')
    try {
      const res = await requestRegistrationOtp(pendingPayload)
      setMaskedTarget(res.masked_target || maskedTarget)
      setCooldown(res.cooldown_seconds || 60)
      showToast('A fresh verification OTP has been sent.', 'success')
    } catch (err) {
      const message = extractErrorMessage(err, 'Failed to resend OTP.')
      setOtpError(message)
      showToast(message, 'error')
    } finally {
      setResending(false)
    }
  }

  return (
    <AuthLayout
      title={step === 'form' ? 'Create your farmer profile' : 'Verify your account'}
      subtitle={
        step === 'form'
          ? 'Register your farm and verify via real OTP to receive personalized AI insights.'
          : `Enter the 6-digit OTP sent to ${maskedTarget} to activate your AgroTech AI account.`
      }
    >
      {otpError && (
        <div className="mb-3 rounded-xl border border-danger/30 bg-danger/10 px-3.5 py-2.5 text-xs font-medium text-danger">
          {otpError}
        </div>
      )}

      {step === 'otp' ? (
        <form onSubmit={handleVerifyOtp} className="space-y-4" noValidate>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-3.5 py-3 text-xs text-ink-soft">
            Verification OTP sent via <strong className="uppercase text-ink">{pendingPayload?.verificationChannel}</strong> to{' '}
            <strong className="text-ink">{maskedTarget}</strong>. Expires in 10 minutes.
          </div>

          <div>
            <label htmlFor="reg-otp" className={label}>6-Digit Verification OTP *</label>
            <div className="flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-3 shadow-sm focus-within:border-emerald">
              <ShieldCheck className="h-4 w-4 shrink-0 text-agri" />
              <input
                id="reg-otp"
                type="text"
                inputMode="numeric"
                maxLength={6}
                autoComplete="one-time-code"
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                placeholder="Enter 6-digit OTP"
                className="w-full bg-transparent text-base font-bold tracking-[0.35em] text-ink placeholder:tracking-normal placeholder:font-normal placeholder:text-sm placeholder:text-ink-soft/50 focus:outline-none"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={verifying}
            className="group flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest py-3 text-sm font-semibold text-white shadow-glow transition-colors disabled:opacity-70 btn-primary"
          >
            {verifying ? 'Verifying & Activating Account…' : 'Verify OTP & Create Account'}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
          </button>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
            <button
              type="button"
              onClick={() => { setStep('form'); setOtpError('') }}
              className="font-medium text-ink-soft hover:text-agri hover:underline"
            >
              ← Edit details
            </button>
            <button
              type="button"
              disabled={cooldown > 0 || resending}
              onClick={handleResendOtp}
              className="inline-flex items-center gap-1.5 font-semibold text-agri disabled:text-ink-soft disabled:cursor-not-allowed hover:underline"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${resending ? 'animate-spin' : ''}`} />
              {cooldown > 0 ? `Resend OTP in ${cooldown}s` : resending ? 'Resending…' : 'Resend OTP'}
            </button>
          </div>
        </form>
      ) : (
        <form
          onSubmit={handleSubmit(onSubmitRegistration)}
          className="max-h-[72vh] space-y-4 overflow-y-auto pr-1 no-scrollbar"
          noValidate
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label className={label}>Full Name *</label>
              <input
                className={field}
                placeholder="e.g. Vishwaraj Parade"
                {...register('name', { required: 'Full name is required' })}
              />
              {errors.name && <p className={errorText}>{errors.name.message}</p>}
            </div>

            <div>
              <label className={label}>Mobile Number *</label>
              <input
                type="tel"
                className={field}
                placeholder="10-digit mobile number"
                {...register('mobile', {
                  required: 'Mobile number is required',
                  pattern: {
                    value: /^[6-9]\d{9}$/,
                    message: 'Enter a valid 10-digit mobile number',
                  },
                })}
              />
              {errors.mobile && <p className={errorText}>{errors.mobile.message}</p>}
            </div>

            <div>
              <label className={label}>Email Address *</label>
              <input
                type="email"
                autoComplete="email"
                className={field}
                placeholder="farmer@agrotech.ai"
                {...register('email', {
                  required: 'Email address is required',
                  pattern: {
                    value: /^[^\s@]+@[^\s@]+\.[^\s@]+$/,
                    message: 'Enter a valid email address',
                  },
                })}
              />
              {errors.email && <p className={errorText}>{errors.email.message}</p>}
            </div>

            <div className="sm:col-span-2">
              <label className={label}>Verify Account Via *</label>
              <div className="grid grid-cols-2 gap-2">
                <label className="flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs font-semibold text-ink-soft has-[:checked]:border-emerald has-[:checked]:bg-emerald/10 has-[:checked]:text-agri">
                  <input type="radio" value="email" defaultChecked className="sr-only" {...register('verificationChannel')} />
                  <Mail className="h-3.5 w-3.5" />
                  <span>Email OTP</span>
                </label>
                <label className="flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs font-semibold text-ink-soft has-[:checked]:border-emerald has-[:checked]:bg-emerald/10 has-[:checked]:text-agri">
                  <input type="radio" value="mobile" className="sr-only" {...register('verificationChannel')} />
                  <Phone className="h-3.5 w-3.5" />
                  <span>Mobile SMS OTP</span>
                </label>
              </div>
            </div>

            <div className="sm:col-span-2">
              <label className={label}>Password *</label>
              <div className="flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] pr-3 shadow-sm focus-within:border-emerald">
                <input
                  type={showPw ? 'text' : 'password'}
                  autoComplete="new-password"
                  className="w-full rounded-xl bg-transparent px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-soft/50 focus:outline-none"
                  placeholder="Min 5 characters with letters & numbers"
                  {...register('password', PASSWORD_FORM_RULES)}
                />
                <button type="button" onClick={() => setShowPw((s) => !s)} className="text-ink-soft">
                  {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {errors.password && <p className={errorText}>{errors.password.message}</p>}
              <p className="mt-1 text-[11px] text-ink-soft">{PASSWORD_HELPER_TEXT}</p>
            </div>

            <div>
              <label className={label}>State</label>
              <select className={field} {...register('state', { required: 'Select your state or union territory' })}>
                {INDIAN_STATES_AND_UTS.map((state) => <option key={state} value={state}>{state}</option>)}
              </select>
            </div>

            <div>
              <label className={label}>District</label>
              <input className={field} {...register('district', { required: true })} />
            </div>

            <div>
              <label className={label}>Village / Taluka</label>
              <input className={field} {...register('village', { required: true })} />
            </div>

            <div>
              <label className={label}>Farm Area (acres)</label>
              <input className={field} placeholder="e.g. 5 acres" {...register('farmArea', { required: true })} />
            </div>

            <div>
              <label className={label}>Soil Type</label>
              <select className={field} {...register('soilType')}>
                <option>Black Cotton Soil</option>
                <option>Alluvial Soil</option>
                <option>Red Soil</option>
                <option>Sandy Loam</option>
                <option>Clay Loam</option>
              </select>
            </div>

            <div>
              <label className={label}>Water Source</label>
              <select className={field} {...register('water')}>
                <option>Moderate (borewell + canal)</option>
                <option>Borewell</option>
                <option>Canal</option>
                <option>Rain-fed (Monsoon)</option>
                <option>Drip Irrigation</option>
              </select>
            </div>

            <div>
              <label className={label}>Current Crop</label>
              <input className={field} placeholder="e.g. Soybean, Cotton, Onion" {...register('currentCrop')} />
            </div>

            <div>
              <label className={label}>Preferred Language</label>
              <select className={field} {...register('language')}>
                <option>English</option>
                <option>मराठी (Marathi)</option>
                <option>हिंदी (Hindi)</option>
              </select>
            </div>
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="group flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest py-3 text-sm font-semibold text-white shadow-glow transition-colors disabled:opacity-70 btn-primary"
          >
            {isSubmitting ? (
              'Sending verification OTP…'
            ) : (
              <>
                Send Verification OTP
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
              </>
            )}
          </button>

          <p className="pt-1 text-center text-xs text-ink-soft">
            Already registered?{' '}
            <Link to="/login" className="font-semibold text-agri hover:underline">
              Log in to your farm
            </Link>
          </p>
        </form>
      )}
    </AuthLayout>
  )
}
