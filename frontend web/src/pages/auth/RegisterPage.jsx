import { useEffect, useMemo, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, Mail, Phone, RefreshCw, Eye, EyeOff, Plus, Trash2, Sprout, MapPin, User } from 'lucide-react'
import AuthLayout from '../../components/auth/AuthLayout.jsx'
import OtpDigitInput from '../../components/auth/OtpDigitInput.jsx'
import LocationPermissionControl from '../../components/shared/LocationPermissionControl.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { INDIAN_STATES_AND_UTS } from '../../data/indianStates.js'
import { requestRegistrationOtp, verifyRegistrationOtp } from '../../services/farmerService.js'
import { getCropNames } from '../../services/knowledgeService.js'
import { PASSWORD_FORM_RULES, PASSWORD_HELPER_TEXT } from '../../utils/passwordValidation.js'

const EXPERIENCE_OPTIONS = [
  'Less than 2 years',
  '2–5 years',
  '5–10 years',
  '10–20 years',
  '20+ years',
]

const FARMING_TYPE_OPTIONS = [
  'Mixed / Traditional',
  'Conventional (Irrigated + Inputs)',
  'Organic Farming',
  'Natural / Zero-Budget Farming',
  'Integrated Farming (Crop + Livestock)',
  'Rain-fed Farming',
  'Horticulture / Orchard',
  'Greenhouse / Polyhouse',
]

const GROWTH_STAGE_OPTIONS = [
  'Land Preparation',
  'Sowing',
  'Germination',
  'Vegetative',
  'Flowering',
  'Fruiting / Grain Filling',
  'Maturity / Ready for Harvest',
]

function createEmptyInitialCrop() {
  return {
    cropName: '',
    allocatedAcres: '',
    sowingDate: '',
    currentGrowthStage: '',
    expectedHarvestDate: '',
  }
}

function roundTwo(val) {
  return Math.round((val + Number.EPSILON) * 100) / 100
}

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
  const [cropOptions, setCropOptions] = useState([])
  const [initialCrops, setInitialCrops] = useState([])
  const [cultivableTouched, setCultivableTouched] = useState(false)
  const [locationMeta, setLocationMeta] = useState({
    latitude: null,
    longitude: null,
    locationPermissionStatus: 'unknown',
    locationSource: 'manual',
  })

  const {
    register,
    handleSubmit,
    setValue,
    watch,
    formState: { errors, isSubmitting },
  } = useForm({
    defaultValues: {
      country: 'India',
      state: 'Maharashtra',
      district: 'Nashik',
      taluka: 'Sinnar',
      village: 'Sinnar',
      farmArea: '10',
      cultivableAcres: '10',
      nonCultivableAcres: '0',
      soilType: 'Black Cotton Soil',
      soilTestInfo: '',
      water: 'Moderate (borewell + canal)',
      waterSource: 'Borewell + Canal',
      irrigationFacilities: 'Drip & Sprinkler',
      farmingExperience: '5–10 years',
      farmingType: 'Mixed / Traditional',
      currentCrop: '',
      language: 'English',
      verificationChannel: 'email',
    },
  })

  const { completeOtpRegistration } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()

  const watchedTotalRaw = watch('farmArea')
  const watchedCultivableRaw = watch('cultivableAcres')
  const watchedNonCultivableRaw = watch('nonCultivableAcres')

  useEffect(() => {
    let active = true
    getCropNames()
      .then((list) => {
        if (active && Array.isArray(list)) setCropOptions(list)
      })
      .catch(() => {})
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!cultivableTouched) {
      const t = parseFloat(String(watchedTotalRaw || '').replace(/[^0-9.]/g, ''))
      if (Number.isFinite(t) && t >= 0) {
        setValue('cultivableAcres', String(roundTwo(t)))
        setValue('nonCultivableAcres', '0')
      }
    }
  }, [watchedTotalRaw, cultivableTouched, setValue])

  const landPreview = useMemo(() => {
    const totalNum = parseFloat(String(watchedTotalRaw || '').replace(/[^0-9.]/g, ''))
    const total = Number.isFinite(totalNum) && totalNum >= 0 ? roundTwo(totalNum) : 0
    const cultParsed = parseFloat(String(watchedCultivableRaw ?? ''))
    const cultivable = Number.isFinite(cultParsed) && cultParsed >= 0 ? roundTwo(cultParsed) : total
    const nonCultParsed = parseFloat(String(watchedNonCultivableRaw ?? ''))
    const nonCultivable = Number.isFinite(nonCultParsed) && nonCultParsed >= 0
      ? roundTwo(nonCultParsed)
      : roundTwo(Math.max(0, total - cultivable))
    const allocated = roundTwo(
      initialCrops.reduce((acc, row) => {
        const a = parseFloat(row.allocatedAcres)
        return acc + (Number.isFinite(a) && a > 0 ? a : 0)
      }, 0)
    )
    const remaining = roundTwo(cultivable - allocated)
    const breakdownMismatch = roundTwo(cultivable + nonCultivable) !== total
    return {
      total,
      cultivable,
      nonCultivable,
      allocated,
      remaining,
      breakdownMismatch,
      overAllocated: remaining < 0,
    }
  }, [watchedTotalRaw, watchedCultivableRaw, watchedNonCultivableRaw, initialCrops])

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const timer = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000)
    return () => clearInterval(timer)
  }, [cooldown])

  const addCropRow = () => {
    setInitialCrops((prev) => [...prev, createEmptyInitialCrop()])
  }

  const updateCropRow = (index, key, val) => {
    setInitialCrops((prev) => prev.map((row, idx) => (idx === index ? { ...row, [key]: val } : row)))
  }

  const removeCropRow = (index) => {
    setInitialCrops((prev) => prev.filter((_, idx) => idx !== index))
  }

  const onSubmitRegistration = async (data) => {
    setOtpError('')
    try {
      const totalNum = parseFloat(String(data.farmArea || '').replace(/[^0-9.]/g, ''))
      if (!Number.isFinite(totalNum) || totalNum < 0) {
        setOtpError('Enter a valid non-negative total farm area in acres.')
        return
      }
      const totalDec = roundTwo(totalNum)
      const cultRaw = data.cultivableAcres === '' || data.cultivableAcres == null ? totalDec : Number(data.cultivableAcres)
      const nonCultRaw = data.nonCultivableAcres === '' || data.nonCultivableAcres == null ? roundTwo(totalDec - cultRaw) : Number(data.nonCultivableAcres)
      if (!Number.isFinite(cultRaw) || cultRaw < 0 || !Number.isFinite(nonCultRaw) || nonCultRaw < 0) {
        setOtpError('Cultivable and non-cultivable acreage cannot be negative.')
        return
      }
      const cultDec = roundTwo(cultRaw)
      const nonCultDec = roundTwo(nonCultRaw)
      if (cultDec > totalDec) {
        setOtpError(`Cultivable land (${cultDec} acres) cannot exceed total farm area (${totalDec} acres).`)
        return
      }
      if (roundTwo(cultDec + nonCultDec) !== totalDec) {
        setOtpError(`Cultivable land (${cultDec} acres) + non-cultivable land (${nonCultDec} acres) must equal total farm area (${totalDec} acres).`)
        return
      }

      const cleanedCrops = []
      let sumCrops = 0
      for (let i = 0; i < initialCrops.length; i += 1) {
        const row = initialCrops[i]
        const hasAny = row.cropName.trim() || String(row.allocatedAcres).trim() || row.sowingDate || row.currentGrowthStage || row.expectedHarvestDate
        if (!hasAny) continue
        if (!row.cropName.trim()) {
          setOtpError(`Enter the crop name for crop row #${i + 1} or remove the row.`)
          return
        }
        const aNum = Number(row.allocatedAcres)
        if (!Number.isFinite(aNum) || roundTwo(aNum) <= 0) {
          setOtpError(`Allocated acreage for ${row.cropName.trim()} must be greater than 0 acres.`)
          return
        }
        if (row.sowingDate && row.expectedHarvestDate && row.expectedHarvestDate < row.sowingDate) {
          setOtpError(`Expected harvesting date for ${row.cropName.trim()} cannot be earlier than sowing date.`)
          return
        }
        const matched = cropOptions.find((c) => c.name?.toLowerCase() === row.cropName.trim().toLowerCase())
        const roundedAcres = roundTwo(aNum)
        sumCrops = roundTwo(sumCrops + roundedAcres)
        cleanedCrops.push({
          cropId: matched?.id || undefined,
          cropName: row.cropName.trim(),
          allocatedAcres: roundedAcres,
          sowingDate: row.sowingDate || undefined,
          plantingDate: row.sowingDate || undefined,
          currentGrowthStage: row.currentGrowthStage.trim() || undefined,
          expectedHarvestDate: row.expectedHarvestDate || undefined,
          cropStatus: 'active',
        })
      }

      if (cleanedCrops.length > 0 && sumCrops > cultDec) {
        setOtpError(`Total allocated crop area (${sumCrops} acres) exceeds cultivable land (${cultDec} acres).`)
        return
      }

      const payload = {
        ...data,
        farmArea: `${totalDec} acres`,
        totalFarmAcres: totalDec,
        cultivableAcres: cultDec,
        nonCultivableAcres: nonCultDec,
        currentCrop: cleanedCrops[0]?.cropName || (data.currentCrop || '').trim(),
        initialCrops: cleanedCrops,
        latitude: locationMeta.latitude,
        longitude: locationMeta.longitude,
        locationPermissionStatus: locationMeta.locationPermissionStatus,
        locationSource: locationMeta.locationSource,
      }
      const res = await requestRegistrationOtp(payload)
      setPendingPayload({ ...payload, email: res.email || data.email, mobile: res.mobile || data.mobile })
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

      {step === 'form' && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-3 py-2 text-[11px] font-semibold">
          <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-emerald text-[10px] font-bold text-white">1</span>
          <span className="text-ink">Farmer, Land &amp; Crops</span>
          <span className="mx-1 text-ink-soft">→</span>
          <span className="inline-flex h-5 w-5 items-center justify-center rounded-full border border-[var(--app-border)] text-[10px] font-bold text-ink-soft">2</span>
          <span className="text-ink-soft">Verify OTP</span>
        </div>
      )}

      {step === 'otp' ? (
        <form onSubmit={handleVerifyOtp} className="space-y-4" noValidate>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-3.5 py-3 text-xs text-ink-soft">
            Verification OTP sent via <strong className="uppercase text-ink">{pendingPayload?.verificationChannel}</strong> to{' '}
            <strong className="text-ink">{maskedTarget}</strong>. Valid for <strong>5 minutes</strong>.
          </div>

          <div>
            <label htmlFor="reg-otp-0" className={label}>Enter 6-Digit Verification OTP *</label>
            <OtpDigitInput
              idPrefix="reg-otp"
              value={otpCode}
              onChange={(val) => setOtpCode(val)}
            />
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
          className="max-h-[72vh] space-y-5 overflow-y-auto pr-1 no-scrollbar"
          noValidate
        >
          {/* Section 1: Farmer Details */}
          <div className="space-y-3 rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)]/50 p-3.5">
            <div className="flex items-center gap-2 border-b border-[var(--app-border)] pb-2">
              <User className="h-4 w-4 text-agri" />
              <h3 className="font-display text-xs font-bold uppercase tracking-wider text-ink">1. Farmer Information</h3>
            </div>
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

              <div>
                <label className={label}>Preferred Language</label>
                <select className={field} {...register('language')}>
                  <option>English</option>
                  <option>मराठी (Marathi)</option>
                  <option>हिंदी (Hindi)</option>
                </select>
              </div>

              <div>
                <label className={label}>Farming Experience</label>
                <select className={field} {...register('farmingExperience')}>
                  {EXPERIENCE_OPTIONS.map((exp) => (
                    <option key={exp} value={exp}>{exp}</option>
                  ))}
                </select>
              </div>

              <div className="sm:col-span-2">
                <label className={label}>Farming Type</label>
                <select className={field} {...register('farmingType')}>
                  {FARMING_TYPE_OPTIONS.map((ft) => (
                    <option key={ft} value={ft}>{ft}</option>
                  ))}
                </select>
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
            </div>
          </div>

          {/* Section 2: Farm Land, Location & Soil/Water */}
          <div className="space-y-3 rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)]/50 p-3.5">
            <div className="flex items-center gap-2 border-b border-[var(--app-border)] pb-2">
              <MapPin className="h-4 w-4 text-agri" />
              <h3 className="font-display text-xs font-bold uppercase tracking-wider text-ink">2. Farm Land, Location &amp; Resources</h3>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <LocationPermissionControl
                  compact
                  value={locationMeta}
                  onChange={setLocationMeta}
                  onResolvedAddress={(geo) => {
                    if (geo?.state) {
                      const matchedState = INDIAN_STATES_AND_UTS.find(
                        (s) => s.toLowerCase() === geo.state.trim().toLowerCase()
                      )
                      if (matchedState) setValue('state', matchedState)
                    }
                    if (geo?.district) setValue('district', geo.district)
                    if (geo?.taluka) setValue('taluka', geo.taluka)
                    if (geo?.village || geo?.taluka) setValue('village', geo.village || geo.taluka)
                  }}
                />
              </div>

              <div>
                <label className={label}>State *</label>
                <select className={field} {...register('state', { required: 'Select your state or union territory' })}>
                  {INDIAN_STATES_AND_UTS.map((state) => <option key={state} value={state}>{state}</option>)}
                </select>
              </div>

              <div>
                <label className={label}>District *</label>
                <input className={field} {...register('district', { required: 'District is required' })} />
                {errors.district && <p className={errorText}>{errors.district.message}</p>}
              </div>

              <div>
                <label className={label}>Taluka / Tehsil</label>
                <input className={field} placeholder="e.g. Sinnar" {...register('taluka')} />
              </div>

              <div>
                <label className={label}>Village *</label>
                <input className={field} {...register('village', { required: 'Village is required' })} />
                {errors.village && <p className={errorText}>{errors.village.message}</p>}
              </div>

              <div>
                <label className={label}>Total Farm Area (acres) *</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  className={field}
                  placeholder="e.g. 10"
                  {...register('farmArea', {
                    required: 'Total farm acreage is required',
                    min: { value: 0, message: 'Farm acreage cannot be negative' },
                  })}
                />
                {errors.farmArea && <p className={errorText}>{errors.farmArea.message}</p>}
              </div>

              <div>
                <label className={label}>Cultivable Land (acres) *</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  className={field}
                  placeholder="e.g. 9.5"
                  {...register('cultivableAcres', {
                    min: { value: 0, message: 'Cultivable land cannot be negative' },
                    onChange: (e) => {
                      setCultivableTouched(true)
                      const c = parseFloat(e.target.value)
                      const t = parseFloat(String(watchedTotalRaw || '').replace(/[^0-9.]/g, ''))
                      if (Number.isFinite(c) && Number.isFinite(t) && c >= 0 && c <= t) {
                        setValue('nonCultivableAcres', String(roundTwo(t - c)))
                      }
                    },
                  })}
                />
              </div>

              <div>
                <label className={label}>Non-Cultivable Land (acres)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  className={field}
                  placeholder="e.g. 0.5"
                  {...register('nonCultivableAcres', {
                    min: { value: 0, message: 'Non-cultivable land cannot be negative' },
                    onChange: (e) => {
                      setCultivableTouched(true)
                      const nc = parseFloat(e.target.value)
                      const t = parseFloat(String(watchedTotalRaw || '').replace(/[^0-9.]/g, ''))
                      if (Number.isFinite(nc) && Number.isFinite(t) && nc >= 0 && nc <= t) {
                        setValue('cultivableAcres', String(roundTwo(t - nc)))
                      }
                    },
                  })}
                />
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

              <div className="sm:col-span-2">
                <label className={label}>Soil Test Information (Optional)</label>
                <input
                  className={field}
                  placeholder="e.g. pH 7.2, N: Low, P: Medium, K: High — or leave blank if not tested yet"
                  {...register('soilTestInfo')}
                />
              </div>

              <div>
                <label className={label}>Water Availability</label>
                <select className={field} {...register('water')}>
                  <option>Moderate (borewell + canal)</option>
                  <option>Abundant (canal + borewell)</option>
                  <option>Moderate</option>
                  <option>Limited</option>
                  <option>Rain-fed (Monsoon)</option>
                </select>
              </div>

              <div>
                <label className={label}>Primary Water Source</label>
                <select className={field} {...register('waterSource')}>
                  <option>Borewell + Canal</option>
                  <option>Borewell</option>
                  <option>Canal</option>
                  <option>Open Well</option>
                  <option>Farm Pond</option>
                  <option>River Lift</option>
                  <option>Rain-fed</option>
                </select>
              </div>

              <div className="sm:col-span-2">
                <label className={label}>Irrigation Facilities</label>
                <select className={field} {...register('irrigationFacilities')}>
                  <option>Drip & Sprinkler</option>
                  <option>Drip Irrigation</option>
                  <option>Sprinkler</option>
                  <option>Flood / Furrow</option>
                  <option>Rain-fed Only</option>
                </select>
              </div>
            </div>
          </div>

          {/* Section 3: Existing Crop Allocations (Optional, Dynamic) */}
          <div className="space-y-3 rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)]/50 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] pb-2">
              <div className="flex items-center gap-2">
                <Sprout className="h-4 w-4 text-agri" />
                <h3 className="font-display text-xs font-bold uppercase tracking-wider text-ink">
                  3. Current Growing Crops (Optional)
                </h3>
              </div>
              <button
                type="button"
                onClick={addCropRow}
                className="inline-flex items-center gap-1 rounded-lg border border-emerald/40 bg-emerald/10 px-2.5 py-1 text-[11px] font-semibold text-agri hover:bg-emerald/20"
              >
                <Plus className="h-3.5 w-3.5" /> Add Crop
              </button>
            </div>

            <p className="text-[11px] text-ink-soft">
              Add crops currently growing on your farm, or leave empty to set up crop allocations later.
            </p>

            {/* Live Acreage Calculation Bar */}
            <div className="grid grid-cols-2 gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-2.5 text-[11px] sm:grid-cols-4">
              <div>
                <p className="text-ink-soft">Cultivable</p>
                <p className="font-bold text-ink">{landPreview.cultivable} ac</p>
              </div>
              <div>
                <p className="text-ink-soft">Non-Cultivable</p>
                <p className="font-bold text-ink">{landPreview.nonCultivable} ac</p>
              </div>
              <div>
                <p className="text-ink-soft">Allocated Crops</p>
                <p className="font-bold text-agri">{landPreview.allocated} ac</p>
              </div>
              <div>
                <p className="text-ink-soft">Remaining Land</p>
                <p className={`font-bold ${landPreview.overAllocated ? 'text-danger' : 'text-ink'}`}>
                  {landPreview.remaining} ac
                </p>
              </div>
            </div>

            {(landPreview.overAllocated || landPreview.breakdownMismatch) && (
              <p className="text-[11px] font-semibold text-danger">
                {landPreview.breakdownMismatch
                  ? 'Cultivable + Non-Cultivable acres must equal Total Farm Area.'
                  : `Allocated crop area (${landPreview.allocated} acres) exceeds cultivable land (${landPreview.cultivable} acres).`}
              </p>
            )}

            <datalist id="reg-crop-options">
              {cropOptions.map((c) => (
                <option key={c.id} value={c.name} />
              ))}
            </datalist>
            <datalist id="reg-growth-stages">
              {GROWTH_STAGE_OPTIONS.map((st) => (
                <option key={st} value={st} />
              ))}
            </datalist>

            {initialCrops.map((crop, idx) => (
              <div
                key={idx}
                className="space-y-2.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3"
              >
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-bold text-ink">Crop #{idx + 1}</span>
                  <button
                    type="button"
                    onClick={() => removeCropRow(idx)}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-danger hover:underline"
                  >
                    <Trash2 className="h-3 w-3" /> Remove
                  </button>
                </div>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <div>
                    <label className={label}>Crop Name *</label>
                    <input
                      list="reg-crop-options"
                      className={field}
                      placeholder="e.g. Soybean, Cotton, Turmeric"
                      value={crop.cropName}
                      onChange={(e) => updateCropRow(idx, 'cropName', e.target.value)}
                    />
                  </div>
                  <div>
                    <label className={label}>Allocated Acreage (acres) *</label>
                    <input
                      type="number"
                      step="0.01"
                      min="0.01"
                      className={field}
                      placeholder="e.g. 3"
                      value={crop.allocatedAcres}
                      onChange={(e) => updateCropRow(idx, 'allocatedAcres', e.target.value)}
                    />
                  </div>
                  <div>
                    <label className={label}>Sowing Date</label>
                    <input
                      type="date"
                      className={field}
                      value={crop.sowingDate}
                      onChange={(e) => updateCropRow(idx, 'sowingDate', e.target.value)}
                    />
                  </div>
                  <div>
                    <label className={label}>Current Growth Stage</label>
                    <input
                      list="reg-growth-stages"
                      className={field}
                      placeholder="e.g. Vegetative"
                      value={crop.currentGrowthStage}
                      onChange={(e) => updateCropRow(idx, 'currentGrowthStage', e.target.value)}
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className={label}>Expected Harvesting Date (Optional)</label>
                    <input
                      type="date"
                      className={field}
                      value={crop.expectedHarvestDate}
                      onChange={(e) => updateCropRow(idx, 'expectedHarvestDate', e.target.value)}
                    />
                  </div>
                </div>
              </div>
            ))}
          </div>

          <button
            type="submit"
            disabled={isSubmitting || landPreview.overAllocated || landPreview.breakdownMismatch}
            className="group flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest py-3 text-sm font-semibold text-white shadow-glow transition-colors disabled:opacity-60 btn-primary"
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
