import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import {
  UserCircle2,
  MapPin,
  Sprout,
  Droplets,
  Pencil,
  Check,
  ShieldCheck,
  Calendar,
  Layers,
  Phone,
  Mail,
  RotateCcw
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { getProfile, updateProfile } from '../../services/farmerService.js'
import { INDIAN_STATES_AND_UTS } from '../../data/indianStates.js'

export default function ProfilePage() {
  const [profile, setProfile] = useState(null)
  const [editing, setEditing] = useState(false)
  const { register, handleSubmit, reset } = useForm()
  const { user, updateUserProfile } = useAuth()
  const { showToast } = useToast()

  useEffect(() => {
    getProfile().then((data) => {
      setProfile(data)
      reset(data)
    })
  }, [reset])

  if (!profile) return <PageLoader label="Loading your farmer profile…" />

  const onSubmit = async (data) => {
    const updated = await updateProfile(data)
    setProfile(updated)
    updateUserProfile(updated)
    setEditing(false)
    showToast('Farmer profile updated successfully.', 'success')
  }

  const field =
    'w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-sm text-ink shadow-sm focus:border-emerald focus:outline-none transition-colors'

  const rows = [
    ['name', 'Full Name'],
    ['phone', 'Mobile Number'],
    ['email', 'Email Address'],
    ['village', 'Village / Taluka'],
    ['district', 'District'],
    ['state', 'State'],
    ['farmArea', 'Farm Area'],
    ['soilType', 'Soil Type'],
    ['waterAvailability', 'Water Availability'],
    ['currentCrop', 'Current Crop'],
    ['season', 'Current Season'],
    ['language', 'Preferred Language'],
  ]

  const initials = (profile.name || 'Farmer')
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()

  return (
    <div>
      <SectionHeader
        eyebrow="Farmer Identity & Farm Profile"
        title="Farmer Registration Profile"
        description="Your verified farm profile powers AI crop recommendations, disease scanning, and mandi rate forecasts."
        action={
          !editing && (
            <button
              onClick={() => {
                reset(profile)
                setEditing(true)
              }}
              className="inline-flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-2.5 text-sm font-semibold text-ink shadow-sm hover:border-emerald/40 hover:text-agri transition-colors"
            >
              <Pencil className="h-4 w-4" /> Edit Profile
            </button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Profile Card & ID Badge */}
        <GlassCard className="p-6 lg:col-span-1">
          <div className="flex flex-col items-center text-center">
            <span className="flex h-20 w-20 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest text-2xl font-bold text-white shadow-glow">
              {initials}
            </span>
            <p className="mt-3 font-display text-lg font-bold text-ink">{profile.name}</p>
            <p className="flex items-center gap-1 text-xs text-ink-soft mt-0.5">
              <MapPin className="h-3.5 w-3.5 text-agri" /> {profile.village}, {profile.district}, {profile.state}
            </p>

            <div className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-emerald/10 px-3 py-1 text-xs font-semibold text-agri">
              <ShieldCheck className="h-3.5 w-3.5 text-agri" />
              <span>Farmer ID: {profile.farmerId || 'MH-NSK-2026-8842'}</span>
            </div>

            <div className="mt-6 grid w-full grid-cols-2 gap-3 text-left">
              <div className="rounded-xl bg-[var(--app-surface)] p-3 shadow-sm">
                <div className="flex items-center gap-1.5 text-agri mb-1">
                  <Sprout className="h-4 w-4" />
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Crop</span>
                </div>
                <p className="text-xs font-bold text-ink truncate">{profile.currentCrop || 'Soybean'}</p>
                <p className="text-[10px] text-ink-soft truncate">{profile.season || 'Kharif 2026'}</p>
              </div>

              <div className="rounded-xl bg-[var(--app-surface)] p-3 shadow-sm">
                <div className="flex items-center gap-1.5 text-agri mb-1">
                  <Droplets className="h-4 w-4" />
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Water</span>
                </div>
                <p className="text-xs font-bold text-ink truncate">{profile.waterAvailability || 'Moderate'}</p>
                <p className="text-[10px] text-ink-soft truncate">Irrigation</p>
              </div>

              <div className="rounded-xl bg-[var(--app-surface)] p-3 shadow-sm">
                <div className="flex items-center gap-1.5 text-agri mb-1">
                  <Layers className="h-4 w-4" />
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Land</span>
                </div>
                <p className="text-xs font-bold text-ink truncate">{profile.farmArea || '5 acres'}</p>
                <p className="text-[10px] text-ink-soft truncate">{profile.soilType || 'Black Cotton'}</p>
              </div>

              <div className="rounded-xl bg-[var(--app-surface)] p-3 shadow-sm">
                <div className="flex items-center gap-1.5 text-agri mb-1">
                  <Phone className="h-4 w-4" />
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Contact</span>
                </div>
                <p className="text-xs font-bold text-ink truncate">{profile.phone || profile.mobile || 'Registered'}</p>
                <p className="text-[10px] text-ink-soft truncate">{profile.language || 'English'}</p>
              </div>
            </div>
          </div>
        </GlassCard>

        {/* Profile Details & Form */}
        <GlassCard className="p-6 lg:col-span-2">
          {editing ? (
            <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                {rows.map(([key, labelText]) => (
                  <div key={key}>
                    <label className="mb-1.5 block text-xs font-semibold text-ink-soft">{labelText}</label>
                    {key === 'state' ? (
                      <select className={field} {...register(key)}>{INDIAN_STATES_AND_UTS.map((state) => <option key={state} value={state}>{state}</option>)}</select>
                    ) : (
                      <input className={field} {...register(key)} />
                    )}
                  </div>
                ))}
              </div>
              <div className="flex gap-3 pt-3">
                <button
                  type="submit"
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow btn-primary"
                >
                  <Check className="h-4 w-4" /> Save Farmer Profile
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEditing(false)
                    reset(profile)
                  }}
                  className="rounded-xl border border-[var(--app-border)] px-5 py-2.5 text-sm font-semibold text-ink-soft hover:bg-black/5 transition-colors"
                >
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <div>
              <div className="flex items-center justify-between mb-4 border-b border-[var(--app-border)] pb-3">
                <h3 className="font-display text-sm font-bold text-ink">Personal & Farm Particulars</h3>
                <span className="text-xs font-semibold text-agri bg-emerald/10 px-2.5 py-1 rounded-lg">
                  Active Farm Profile
                </span>
              </div>
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                {rows.map(([key, labelText]) => (
                  <div key={key} className="rounded-xl bg-[var(--app-surface)] px-4 py-3 border border-[var(--app-border)]">
                    <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-soft">{labelText}</p>
                    <p className="mt-0.5 text-sm font-bold text-ink">{profile[key] || '—'}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </GlassCard>
      </div>
    </div>
  )
}
