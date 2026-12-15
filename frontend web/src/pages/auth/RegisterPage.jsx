import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, Sprout, CheckCircle2 } from 'lucide-react'
import AuthLayout from '../../components/auth/AuthLayout.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { INDIAN_STATES_AND_UTS } from '../../data/indianStates.js'

const field =
  'w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-soft/50 shadow-sm focus:border-emerald focus:outline-none transition-colors'
const label = 'mb-1.5 block text-xs font-semibold text-ink-soft'
const errorText = 'mt-1 text-xs text-danger font-medium'

export default function RegisterPage() {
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
    },
  })
  const { register: registerUser } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()

  const onSubmit = async (data) => {
    try {
      const farmer = await registerUser(data)
      showToast(`Welcome, ${farmer.name}! Your farmer profile is ready.`, 'success')
      navigate('/profile')
    } catch (err) {
      const detail = err.response?.data?.detail
      const message = Array.isArray(detail)
        ? detail.map((item) => item.msg).join('. ')
        : detail || err.message || 'Could not connect to the registration server.'
      showToast(message, 'error')
    }
  }

  return (
    <AuthLayout
      title="Create your farmer profile"
      subtitle="Register your farm to receive personalized AI crop, disease, and market insights."
    >
      <form
        onSubmit={handleSubmit(onSubmit)}
        className="max-h-[72vh] space-y-4 overflow-y-auto pr-1 no-scrollbar"
        noValidate
      >
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2">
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

          <div className="col-span-2">
            <label className={label}>Password *</label>
            <input
              type="password"
              autoComplete="new-password"
              className={field}
              placeholder="5–8 characters, include a symbol"
              {...register('password', {
                required: 'Password is required',
                minLength: { value: 5, message: 'Password must be at least 5 characters' },
                maxLength: { value: 8, message: 'Password cannot be longer than 8 characters' },
                validate: { specialCharacter: (value) => /[^A-Za-z0-9\s]/.test(value) || 'Include at least one special symbol' },
              })}
            />
            {errors.password && <p className={errorText}>{errors.password.message}</p>}
            <p className="mt-1 text-[11px] text-ink-soft">Use 5–8 characters and at least one special symbol.</p>
          </div>

          <div>
            <label className={label}>State</label>
            <select className={field} {...register('state', { required: 'Select your state or union territory' })}>{INDIAN_STATES_AND_UTS.map((state) => <option key={state} value={state}>{state}</option>)}</select>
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
            'Creating your farmer profile…'
          ) : (
            <>
              Register Farmer Profile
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
    </AuthLayout>
  )
}
