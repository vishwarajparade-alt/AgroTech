import { useCallback, useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router-dom'
import {
  MapPin,
  Sprout,
  Droplets,
  Pencil,
  Check,
  ShieldCheck,
  Layers,
  Phone,
  Plus,
  Trash2,
  AlertTriangle,
  Lock,
  RefreshCw,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import CropChangePanel from '../../components/dashboard/CropChangePanel.jsx'
import LocationPermissionControl from '../../components/shared/LocationPermissionControl.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import {
  createFarmAllocation,
  createFarmPlot,
  deleteFarmAllocation,
  deleteFarmPlot,
  getCropChangeProposals,
  getFarmAllocations,
  getFarmPlots,
  getProfile,
  updateFarmAllocation,
  updateFarmPlot,
  updateProfile,
} from '../../services/farmerService.js'
import { getCropNames } from '../../services/knowledgeService.js'
import { INDIAN_STATES_AND_UTS } from '../../data/indianStates.js'

function extractDetailMessage(err, fallback) {
  const detail = err?.response?.data?.detail
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    return detail.message || fallback
  }
  if (Array.isArray(detail)) {
    return detail.map((item) => item.msg).join('. ')
  }
  return detail || err?.message || fallback
}

const EMPTY_PLOT_FORM = {
  plotName: '',
  acres: '',
  soilType: '',
  waterAvailability: '',
  waterSource: '',
  irrigationFacility: '',
  notes: '',
}

const EMPTY_ALLOC_FORM = {
  plotId: '',
  cropId: '',
  cropName: '',
  variety: '',
  allocatedAcres: '',
  season: 'Kharif 2026',
  plantingDate: '',
  expectedHarvestDate: '',
  currentGrowthStage: '',
  cropStatus: 'planned',
  irrigationInfo: '',
  soilNotes: '',
}

const GROWTH_STAGE_OPTIONS = [
  'Land Preparation',
  'Sowing',
  'Germination',
  'Vegetative',
  'Flowering',
  'Fruiting / Grain Filling',
  'Maturity / Ready for Harvest',
]

const STATUS_PILL = {
  active: 'bg-emerald/15 text-agri border-emerald/30',
  planned: 'bg-sky-500/15 text-sky-700 border-sky-500/30 dark:text-sky-300',
  harvested: 'bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300',
  archived: 'bg-black/10 text-ink-soft border-[var(--app-border)]',
}

export default function ProfilePage() {
  const [profile, setProfile] = useState(null)
  const [authRequired, setAuthRequired] = useState(false)
  const [editing, setEditing] = useState(false)
  const [savingProfile, setSavingProfile] = useState(false)
  const [locationMeta, setLocationMeta] = useState({
    latitude: null,
    longitude: null,
    locationPermissionStatus: 'unknown',
    locationSource: 'manual',
  })

  const [landSummary, setLandSummary] = useState({
    totalAcres: null,
    cultivableAcres: null,
    nonCultivableAcres: null,
    allocatedAcres: 0,
    occupiedAcres: 0,
    remainingAcres: null,
    plotCount: 0,
    totalPlotAcres: 0,
    allocations: [],
  })
  const [plots, setPlots] = useState([])
  const [showPlotForm, setShowPlotForm] = useState(false)
  const [editingPlotId, setEditingPlotId] = useState(null)
  const [plotForm, setPlotForm] = useState(EMPTY_PLOT_FORM)
  const [savingPlot, setSavingPlot] = useState(false)
  const [pendingPlotConfirm, setPendingPlotConfirm] = useState(null)

  const [cropCatalog, setCropCatalog] = useState([])
  const [showAllocForm, setShowAllocForm] = useState(false)
  const [editingAllocId, setEditingAllocId] = useState(null)
  const [allocForm, setAllocForm] = useState(EMPTY_ALLOC_FORM)
  const [savingAlloc, setSavingAlloc] = useState(false)
  const [pendingConfirm, setPendingConfirm] = useState(null)
  const [cropProposals, setCropProposals] = useState([])
  const [selectedChangeAlloc, setSelectedChangeAlloc] = useState(null)

  const { register, handleSubmit, reset, setValue } = useForm()
  const { updateUserProfile } = useAuth()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const { showToast } = useToast()

  const syncSummaryFromProfile = useCallback((data) => {
    setLandSummary({
      totalAcres: data.totalFarmAcres ?? null,
      cultivableAcres: data.cultivableAcres ?? data.totalFarmAcres ?? null,
      nonCultivableAcres: data.nonCultivableAcres ?? (data.totalFarmAcres != null ? 0 : null),
      allocatedAcres: data.allocatedAcres ?? 0,
      occupiedAcres: data.occupiedAcres ?? data.allocatedAcres ?? 0,
      remainingAcres: data.remainingAcres ?? null,
      plotCount: data.plotCount ?? (Array.isArray(data.plots) ? data.plots.length : 0),
      totalPlotAcres: data.totalPlotAcres ?? 0,
      allocations: Array.isArray(data.allocations) ? data.allocations : [],
    })
    if (Array.isArray(data.plots)) {
      setPlots(data.plots)
    }
  }, [])

  useEffect(() => {
    let active = true
    Promise.all([
      getProfile(),
      getFarmAllocations().catch(() => null),
      getFarmPlots().catch(() => null),
    ])
      .then(([prof, allocData, plotData]) => {
        if (!active) return
        setProfile(prof)
        setLocationMeta({
          latitude: prof.latitude ?? null,
          longitude: prof.longitude ?? null,
          locationPermissionStatus: prof.locationPermissionStatus || 'unknown',
          locationSource: prof.locationSource || 'manual',
        })
        reset({
          ...prof,
          country: prof.country || 'India',
          totalFarmAcres: prof.totalFarmAcres ?? '',
          cultivableAcres: prof.cultivableAcres ?? prof.totalFarmAcres ?? '',
          nonCultivableAcres: prof.nonCultivableAcres ?? (prof.totalFarmAcres != null ? 0 : ''),
        })
        if (plotData && Array.isArray(plotData.plots)) {
          setPlots(plotData.plots)
        } else if (Array.isArray(prof.plots)) {
          setPlots(prof.plots)
        }
        if (allocData) {
          setLandSummary(allocData)
        } else {
          syncSummaryFromProfile(prof)
        }
      })
      .catch(() => {
        if (active) setAuthRequired(true)
      })

    getCropNames()
      .then((items) => {
        if (active && Array.isArray(items)) setCropCatalog(items)
      })
      .catch(() => {})

    if (!isDailyUse) {
      getCropChangeProposals(appMode)
        .then((items) => {
          if (active && Array.isArray(items)) setCropProposals(items)
        })
        .catch(() => {})
    }

    return () => {
      active = false
    }
  }, [appMode, isDailyUse, reset, syncSummaryFromProfile])

  if (authRequired) {
    return (
      <div className="mx-auto max-w-xl py-10">
        <GlassCard className="p-8 text-center">
          <span className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald/10 text-agri">
            <Lock className="h-7 w-7" />
          </span>
          <h2 className="font-display text-xl font-bold text-ink">Sign in to view your Farm Profile</h2>
          <p className="mt-2 text-sm text-ink-soft">
            Farmer profiles, land acreage, and crop allocations are protected and private to your account.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link
              to="/login"
              className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow"
            >
              Log In
            </Link>
            <Link
              to="/register"
              className="rounded-xl border border-[var(--app-border)] px-5 py-2.5 text-sm font-semibold text-ink hover:border-emerald/40"
            >
              Create Account
            </Link>
          </div>
        </GlassCard>
      </div>
    )
  }

  if (!profile) return <PageLoader label="Loading your farmer profile…" />

  const onSubmitProfile = async (data) => {
    setSavingProfile(true)
    try {
      const acresNum = data.totalFarmAcres === '' || data.totalFarmAcres == null
        ? undefined
        : Number(data.totalFarmAcres)
      if (acresNum !== undefined && (!Number.isFinite(acresNum) || acresNum < 0)) {
        showToast('Total farm acreage must be a valid non-negative number.', 'error')
        setSavingProfile(false)
        return
      }
      const cultNum = data.cultivableAcres === '' || data.cultivableAcres == null
        ? undefined
        : Number(data.cultivableAcres)
      const nonCultNum = data.nonCultivableAcres === '' || data.nonCultivableAcres == null
        ? undefined
        : Number(data.nonCultivableAcres)
      if ((cultNum !== undefined && (!Number.isFinite(cultNum) || cultNum < 0)) ||
          (nonCultNum !== undefined && (!Number.isFinite(nonCultNum) || nonCultNum < 0))) {
        showToast('Cultivable and non-cultivable acreage must be non-negative numbers.', 'error')
        setSavingProfile(false)
        return
      }
      const payload = {
        name: data.name,
        phone: data.phone,
        country: data.country || 'India',
        state: data.state,
        district: data.district,
        taluka: data.taluka,
        village: data.village,
        farmingExperience: data.farmingExperience ?? '',
        farmingType: data.farmingType ?? '',
        soilType: data.soilType,
        soilTestInfo: data.soilTestInfo ?? '',
        waterAvailability: data.waterAvailability,
        waterSource: data.waterSource,
        irrigationFacilities: data.irrigationFacilities,
        currentCrop: data.currentCrop,
        season: data.season,
        language: data.language,
        totalFarmAcres: acresNum,
        ...(cultNum !== undefined ? { cultivableAcres: cultNum } : {}),
        ...(nonCultNum !== undefined ? { nonCultivableAcres: nonCultNum } : {}),
        farmArea: acresNum !== undefined ? `${acresNum} acres` : data.farmArea,
        latitude: locationMeta.latitude,
        longitude: locationMeta.longitude,
        locationPermissionStatus: locationMeta.locationPermissionStatus,
        locationSource: locationMeta.locationSource,
      }
      const updated = await updateProfile(payload)
      setProfile(updated)
      updateUserProfile(updated)
      syncSummaryFromProfile(updated)
      setEditing(false)
      showToast('Farmer profile updated successfully.', 'success')
    } catch (err) {
      showToast(extractDetailMessage(err, 'Could not update farmer profile.'), 'error')
    } finally {
      setSavingProfile(false)
    }
  }

  const refreshProfileAndSummary = async (summaryData, nextPlots) => {
    if (summaryData) setLandSummary(summaryData)
    if (Array.isArray(nextPlots)) setPlots(nextPlots)
    try {
      const latest = await getProfile()
      setProfile(latest)
      updateUserProfile(latest)
      if (!nextPlots && Array.isArray(latest.plots)) {
        setPlots(latest.plots)
      }
      if (!summaryData) {
        syncSummaryFromProfile(latest)
      }
    } catch {
      // Keep summary updated locally
    }
  }

  const refreshCropProposals = async () => {
    if (isDailyUse) return
    try {
      const items = await getCropChangeProposals(appMode)
      setCropProposals(items)
    } catch {
      // ignore background refresh error
    }
  }

  const handleSavePlot = async (e) => {
    if (e?.preventDefault) e.preventDefault()
    const acresVal = Number(plotForm.acres)
    if (!plotForm.plotName.trim()) {
      showToast('Enter a plot name (e.g. Plot A - North Block).', 'error')
      return
    }
    if (!Number.isFinite(acresVal) || acresVal <= 0) {
      showToast('Plot acreage must be greater than 0 acres.', 'error')
      return
    }
    const body = {
      plotName: plotForm.plotName.trim(),
      acres: acresVal,
      soilType: plotForm.soilType.trim() || undefined,
      waterAvailability: plotForm.waterAvailability.trim() || undefined,
      waterSource: plotForm.waterSource.trim() || undefined,
      irrigationFacility: plotForm.irrigationFacility.trim() || undefined,
      notes: plotForm.notes.trim() || undefined,
    }
    setSavingPlot(true)
    try {
      const res = editingPlotId
        ? await updateFarmPlot(editingPlotId, body)
        : await createFarmPlot(body)
      await refreshProfileAndSummary(res.summary, res.plots)
      setShowPlotForm(false)
      setEditingPlotId(null)
      setPlotForm(EMPTY_PLOT_FORM)
      showToast(editingPlotId ? 'Farm plot updated.' : 'Farm plot added.', 'success')
    } catch (err) {
      showToast(extractDetailMessage(err, 'Could not save farm plot.'), 'error')
    } finally {
      setSavingPlot(false)
    }
  }

  const handleDeletePlot = async (plot, forceConfirm = false) => {
    setSavingPlot(true)
    try {
      const res = await deleteFarmPlot(plot.id, forceConfirm)
      await refreshProfileAndSummary(res.summary, res.plots)
      setPendingPlotConfirm(null)
      showToast(`Removed plot "${plot.plotName}". Existing crop allocations remain intact.`, 'success')
    } catch (err) {
      const detail = err?.response?.data?.detail
      if (err?.response?.status === 409 && detail?.code === 'CONFIRMATION_REQUIRED') {
        setPendingPlotConfirm({
          plot,
          message: detail.message,
          affectedPlans: detail.affected_plans || [],
        })
      } else {
        showToast(extractDetailMessage(err, 'Could not remove farm plot.'), 'error')
      }
    } finally {
      setSavingPlot(false)
    }
  }

  const startEditPlot = (plot) => {
    setEditingPlotId(plot.id)
    setPlotForm({
      plotName: plot.plotName || '',
      acres: String(plot.acres ?? ''),
      soilType: plot.soilType || '',
      waterAvailability: plot.waterAvailability || '',
      waterSource: plot.waterSource || '',
      irrigationFacility: plot.irrigationFacility || '',
      notes: plot.notes || '',
    })
    setShowPlotForm(true)
  }

  const handleSaveAllocation = async (e, forceConfirm = false) => {
    if (e?.preventDefault) e.preventDefault()
    const acresVal = Number(allocForm.allocatedAcres)
    if (!allocForm.cropName.trim()) {
      showToast('Enter a crop name for this land allocation.', 'error')
      return
    }
    if (!Number.isFinite(acresVal) || acresVal <= 0) {
      showToast('Allocated acreage must be greater than 0 acres.', 'error')
      return
    }
    if (allocForm.plantingDate && allocForm.expectedHarvestDate && allocForm.expectedHarvestDate < allocForm.plantingDate) {
      showToast('Expected harvesting date cannot be earlier than sowing date.', 'error')
      return
    }
    const matchedCatalog = cropCatalog.find(
      (c) => c.name?.toLowerCase() === allocForm.cropName.trim().toLowerCase()
    )
    const body = {
      plotId: allocForm.plotId || null,
      cropId: allocForm.cropId || matchedCatalog?.id || undefined,
      cropName: allocForm.cropName.trim(),
      variety: allocForm.variety.trim() || undefined,
      allocatedAcres: acresVal,
      season: allocForm.season.trim() || undefined,
      plantingDate: allocForm.plantingDate || undefined,
      sowingDate: allocForm.plantingDate || undefined,
      expectedHarvestDate: allocForm.expectedHarvestDate || undefined,
      currentGrowthStage: allocForm.currentGrowthStage.trim() || undefined,
      cropStatus: allocForm.cropStatus,
      irrigationInfo: allocForm.irrigationInfo.trim() || undefined,
      irrigationMethod: allocForm.irrigationInfo.trim() || undefined,
      soilNotes: allocForm.soilNotes.trim() || undefined,
      ...(editingAllocId ? { confirm: forceConfirm } : {}),
    }

    setSavingAlloc(true)
    try {
      const res = editingAllocId
        ? await updateFarmAllocation(editingAllocId, body)
        : await createFarmAllocation(body)
      await refreshProfileAndSummary(res.summary)
      setPendingConfirm(null)
      setShowAllocForm(false)
      setEditingAllocId(null)
      setAllocForm(EMPTY_ALLOC_FORM)
      showToast(
        editingAllocId ? 'Crop allocation updated.' : 'Crop allocation added.',
        'success'
      )
    } catch (err) {
      const detail = err?.response?.data?.detail
      if (err?.response?.status === 409 && detail?.code === 'CONFIRMATION_REQUIRED') {
        setPendingConfirm({
          action: 'update',
          allocationId: editingAllocId,
          body,
          message: detail.message,
          affectedPlans: detail.affected_plans || [],
        })
      } else {
        showToast(extractDetailMessage(err, 'Could not save crop allocation.'), 'error')
      }
    } finally {
      setSavingAlloc(false)
    }
  }

  const handleDeleteAllocation = async (alloc, forceConfirm = false) => {
    if (!forceConfirm) {
      setPendingConfirm({
        action: 'delete',
        alloc,
        message: `Remove "${alloc.cropName}" (${alloc.allocatedAcres} acres) from your crop allocations? This will recalculate your remaining cultivable land.`,
        affectedPlans: [],
      })
      return
    }
    setSavingAlloc(true)
    try {
      const res = await deleteFarmAllocation(alloc.id, forceConfirm)
      await refreshProfileAndSummary(res.summary)
      setPendingConfirm(null)
      showToast(`Removed ${alloc.cropName} allocation.`, 'success')
    } catch (err) {
      const detail = err?.response?.data?.detail
      if (err?.response?.status === 409 && detail?.code === 'CONFIRMATION_REQUIRED') {
        setPendingConfirm({
          action: 'delete',
          alloc,
          message: detail.message,
          affectedPlans: detail.affected_plans || [],
        })
      } else {
        showToast(extractDetailMessage(err, 'Could not delete crop allocation.'), 'error')
      }
    } finally {
      setSavingAlloc(false)
    }
  }

  const startEditAllocation = (alloc) => {
    setEditingAllocId(alloc.id)
    setAllocForm({
      plotId: alloc.plotId || '',
      cropId: alloc.cropId || '',
      cropName: alloc.cropName || '',
      variety: alloc.variety || '',
      allocatedAcres: String(alloc.allocatedAcres ?? ''),
      season: alloc.season || 'Kharif 2026',
      plantingDate: alloc.plantingDate || alloc.sowingDate || '',
      expectedHarvestDate: alloc.expectedHarvestDate || '',
      currentGrowthStage: alloc.currentGrowthStage || '',
      cropStatus: alloc.cropStatus || 'planned',
      irrigationInfo: alloc.irrigationInfo || alloc.irrigationMethod || '',
      soilNotes: alloc.soilNotes || '',
    })
    setShowAllocForm(true)
  }

  const field =
    'w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-sm text-ink shadow-sm focus:border-emerald focus:outline-none transition-colors'

  const editableRows = [
    ['name', 'Full Name'],
    ['phone', 'Mobile Number'],
    ['country', 'Country'],
    ['state', 'State'],
    ['district', 'District'],
    ['taluka', 'Taluka / Tehsil'],
    ['village', 'Village'],
    ['farmingExperience', 'Farming Experience'],
    ['farmingType', 'Farming Type'],
    ['totalFarmAcres', 'Total Farm Area (acres)'],
    ['cultivableAcres', 'Cultivable Land (acres)'],
    ['nonCultivableAcres', 'Non-Cultivable Land (acres)'],
    ['soilType', 'Soil Type'],
    ['soilTestInfo', 'Soil Test Information'],
    ['waterAvailability', 'Water Availability'],
    ['waterSource', 'Primary Water Source'],
    ['irrigationFacilities', 'Irrigation Facilities'],
    ['currentCrop', 'Primary Crop'],
    ['season', 'Current Season'],
    ['language', 'Preferred Language'],
  ]

  const viewRows = [
    ['name', 'Full Name'],
    ['phone', 'Mobile Number'],
    ['email', 'Verified Email'],
    ['farmingExperience', 'Farming Experience'],
    ['farmingType', 'Farming Type'],
    ['village', 'Village'],
    ['taluka', 'Taluka / Tehsil'],
    ['district', 'District'],
    ['state', 'State'],
    ['country', 'Country'],
    ['farmArea', 'Total Farm Area'],
    ['cultivableAcresDisplay', 'Cultivable Land'],
    ['nonCultivableAcresDisplay', 'Non-Cultivable Land'],
    ['soilType', 'Soil Type'],
    ['soilTestInfo', 'Soil Test Information'],
    ['waterAvailability', 'Water Availability'],
    ['waterSource', 'Primary Water Source'],
    ['irrigationFacilities', 'Irrigation Facilities'],
    ['currentCrop', 'Primary Crop'],
    ['season', 'Current Season'],
    ['language', 'Preferred Language'],
  ]

  const initials = (profile.name || 'Farmer')
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()

  const totalNum = landSummary.totalAcres ?? 0
  const cultivableNum = landSummary.cultivableAcres ?? totalNum
  const nonCultivableNum = landSummary.nonCultivableAcres ?? 0
  const allocatedNum = landSummary.allocatedAcres ?? 0
  const remainingNum = landSummary.remainingAcres
  const usagePct = cultivableNum > 0 ? Math.min(100, Math.round((allocatedNum / cultivableNum) * 100)) : 0
  const displayProfile = {
    ...profile,
    cultivableAcresDisplay: profile.cultivableAcres != null ? `${profile.cultivableAcres} acres` : (totalNum > 0 ? `${totalNum} acres` : '—'),
    nonCultivableAcresDisplay: profile.nonCultivableAcres != null ? `${profile.nonCultivableAcres} acres` : (totalNum > 0 ? '0 acres' : '—'),
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Farmer Identity & Farm Profile"
        title="Farmer Registration Profile"
        description="Manage your verified farm location, total landholding, and crop-wise acreage allocations."
        action={
          !editing && (
            <button
              onClick={() => {
                reset({
                  ...profile,
                  totalFarmAcres: profile.totalFarmAcres ?? '',
                  cultivableAcres: profile.cultivableAcres ?? profile.totalFarmAcres ?? '',
                  nonCultivableAcres: profile.nonCultivableAcres ?? (profile.totalFarmAcres != null ? 0 : ''),
                })
                setLocationMeta({
                  latitude: profile.latitude ?? null,
                  longitude: profile.longitude ?? null,
                  locationPermissionStatus: profile.locationPermissionStatus || 'unknown',
                  locationSource: profile.locationSource || 'manual',
                })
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
            <p className="mt-0.5 flex items-center gap-1 text-xs text-ink-soft">
              <MapPin className="h-3.5 w-3.5 text-agri" /> {profile.village}, {profile.district}, {profile.state}
            </p>
            {profile.locationSource === 'gps' && profile.latitude != null && profile.longitude != null && (
              <p className="mt-1 text-[11px] font-medium text-agri">
                GPS Verified ({Number(profile.latitude).toFixed(4)}, {Number(profile.longitude).toFixed(4)})
              </p>
            )}

            <div className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-emerald/10 px-3 py-1 text-xs font-semibold text-agri">
              <ShieldCheck className="h-3.5 w-3.5 text-agri" />
              <span>Farmer ID: {profile.farmerId || profile.id}</span>
            </div>

            <div className="mt-6 grid w-full grid-cols-2 gap-3 text-left">
              <div className="rounded-xl bg-[var(--app-surface)] p-3 shadow-sm">
                <div className="mb-1 flex items-center gap-1.5 text-agri">
                  <Sprout className="h-4 w-4" />
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Crops</span>
                </div>
                <p className="truncate text-xs font-bold text-ink">
                  {landSummary.allocations.length > 0
                    ? `${landSummary.allocations.length} allocated`
                    : profile.currentCrop || 'Unassigned'}
                </p>
                <p className="truncate text-[10px] text-ink-soft">{profile.season || 'Current season'}</p>
              </div>

              <div className="rounded-xl bg-[var(--app-surface)] p-3 shadow-sm">
                <div className="mb-1 flex items-center gap-1.5 text-agri">
                  <Droplets className="h-4 w-4" />
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Water</span>
                </div>
                <p className="truncate text-xs font-bold text-ink">{profile.waterAvailability || 'Moderate'}</p>
                <p className="truncate text-[10px] text-ink-soft">Irrigation</p>
              </div>

              <div className="rounded-xl bg-[var(--app-surface)] p-3 shadow-sm">
                <div className="mb-1 flex items-center gap-1.5 text-agri">
                  <Layers className="h-4 w-4" />
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Land</span>
                </div>
                <p className="truncate text-xs font-bold text-ink">
                  {totalNum > 0 ? `${totalNum} acres` : profile.farmArea || 'Unset'}
                </p>
                <p className="truncate text-[10px] text-ink-soft">
                  {remainingNum != null ? `${remainingNum} acres free` : profile.soilType || 'Farm area'}
                </p>
              </div>

              <div className="rounded-xl bg-[var(--app-surface)] p-3 shadow-sm">
                <div className="mb-1 flex items-center gap-1.5 text-agri">
                  <Phone className="h-4 w-4" />
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Contact</span>
                </div>
                <p className="truncate text-xs font-bold text-ink">{profile.phone || profile.mobile || 'Registered'}</p>
                <p className="truncate text-[10px] text-ink-soft">{profile.language || 'English'}</p>
              </div>
            </div>
          </div>
        </GlassCard>

        {/* Profile Details & Form */}
        <GlassCard className="p-6 lg:col-span-2">
          {editing ? (
            <form onSubmit={handleSubmit(onSubmitProfile)} className="space-y-4">
              <LocationPermissionControl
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

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                {editableRows.map(([key, labelText]) => (
                  <div key={key}>
                    <label className="mb-1.5 block text-xs font-semibold text-ink-soft">{labelText}</label>
                    {key === 'state' ? (
                      <select className={field} {...register(key)}>
                        {INDIAN_STATES_AND_UTS.map((state) => (
                          <option key={state} value={state}>{state}</option>
                        ))}
                      </select>
                    ) : key === 'totalFarmAcres' || key === 'cultivableAcres' || key === 'nonCultivableAcres' ? (
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        className={field}
                        {...register(key)}
                      />
                    ) : (
                      <input className={field} {...register(key)} />
                    )}
                  </div>
                ))}
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink-soft">Verified Email (Read-only)</label>
                  <input className={`${field} opacity-70 cursor-not-allowed`} value={profile.email || ''} disabled />
                </div>
              </div>

              <div className="flex gap-3 pt-3">
                <button
                  type="submit"
                  disabled={savingProfile}
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow disabled:opacity-60 btn-primary"
                >
                  <Check className="h-4 w-4" /> {savingProfile ? 'Saving…' : 'Save Farmer Profile'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEditing(false)
                    reset({
                      ...profile,
                      totalFarmAcres: profile.totalFarmAcres ?? '',
                      cultivableAcres: profile.cultivableAcres ?? profile.totalFarmAcres ?? '',
                      nonCultivableAcres: profile.nonCultivableAcres ?? (profile.totalFarmAcres != null ? 0 : ''),
                    })
                  }}
                  className="rounded-xl border border-[var(--app-border)] px-5 py-2.5 text-sm font-semibold text-ink-soft hover:bg-black/5 transition-colors"
                >
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <div>
              <div className="mb-4 flex items-center justify-between border-b border-[var(--app-border)] pb-3">
                <h3 className="font-display text-sm font-bold text-ink">Personal & Farm Particulars</h3>
                <span className="rounded-lg bg-emerald/10 px-2.5 py-1 text-xs font-semibold text-agri">
                  Active Farm Profile
                </span>
              </div>
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                {viewRows.map(([key, labelText]) => (
                  <div key={key} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-3">
                    <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-soft">{labelText}</p>
                    <p className="mt-0.5 text-sm font-bold text-ink">{displayProfile[key] || '—'}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </GlassCard>
      </div>

      {/* Farm Plots Management */}
      <GlassCard className="p-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--app-border)] pb-4">
          <div>
            <h3 className="font-display text-base font-bold text-ink">Farm Plots & Land Blocks</h3>
            <p className="text-xs text-ink-soft">
              Divide your {totalNum > 0 ? `${totalNum}-acre ` : ''}farm into named plots with soil, water source, and irrigation details.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              setEditingPlotId(null)
              setPlotForm({
                ...EMPTY_PLOT_FORM,
                soilType: profile.soilType || '',
                waterAvailability: profile.waterAvailability || '',
                waterSource: profile.waterSource || '',
                irrigationFacility: profile.irrigationFacilities || '',
              })
              setShowPlotForm((s) => !s)
            }}
            className="inline-flex items-center gap-2 rounded-xl border border-emerald/40 bg-emerald/10 px-4 py-2 text-xs font-semibold text-agri hover:bg-emerald/15"
          >
            <Plus className="h-4 w-4" /> {showPlotForm && !editingPlotId ? 'Close Plot Form' : 'Add Farm Plot'}
          </button>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Total Plots</p>
            <p className="mt-1 font-display text-xl font-bold text-ink">{plots.length}</p>
          </div>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Mapped Plot Acreage</p>
            <p className="mt-1 font-display text-xl font-bold text-agri">
              {Number(landSummary.totalPlotAcres ?? plots.reduce((acc, p) => acc + Number(p.acres || 0), 0)).toFixed(2)} acres
            </p>
          </div>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Unmapped Farm Land</p>
            <p className="mt-1 font-display text-xl font-bold text-ink">
              {totalNum > 0
                ? `${Math.max(0, totalNum - Number(landSummary.totalPlotAcres ?? plots.reduce((acc, p) => acc + Number(p.acres || 0), 0))).toFixed(2)} acres`
                : 'Set total acres first'}
            </p>
          </div>
        </div>

        {pendingPlotConfirm && (
          <div className="mt-4 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 space-y-3">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
              <div className="text-xs text-ink">
                <p className="font-bold">Confirm Plot Removal</p>
                <p className="mt-1 text-ink-soft">{pendingPlotConfirm.message}</p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={savingPlot}
                onClick={() => handleDeletePlot(pendingPlotConfirm.plot, true)}
                className="rounded-lg bg-amber-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-60"
              >
                Confirm & Keep Crops
              </button>
              <button
                type="button"
                onClick={() => setPendingPlotConfirm(null)}
                className="rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-1.5 text-xs font-semibold text-ink-soft"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {showPlotForm && (
          <form onSubmit={handleSavePlot} className="mt-5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4 space-y-4">
            <p className="font-display text-sm font-bold text-ink">
              {editingPlotId ? 'Update Farm Plot' : 'Create New Farm Plot'}
            </p>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Plot Name *</label>
                <input
                  className={field}
                  placeholder="e.g. North Canal Block A"
                  value={plotForm.plotName}
                  onChange={(e) => setPlotForm((prev) => ({ ...prev, plotName: e.target.value }))}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Plot Acreage (acres) *</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  className={field}
                  placeholder="e.g. 2.50"
                  value={plotForm.acres}
                  onChange={(e) => setPlotForm((prev) => ({ ...prev, acres: e.target.value }))}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Soil Type</label>
                <input
                  className={field}
                  placeholder="e.g. Black Cotton Soil"
                  value={plotForm.soilType}
                  onChange={(e) => setPlotForm((prev) => ({ ...prev, soilType: e.target.value }))}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Water Availability</label>
                <input
                  className={field}
                  placeholder="e.g. Moderate / Abundant"
                  value={plotForm.waterAvailability}
                  onChange={(e) => setPlotForm((prev) => ({ ...prev, waterAvailability: e.target.value }))}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Water Source</label>
                <input
                  className={field}
                  placeholder="e.g. Borewell / Canal"
                  value={plotForm.waterSource}
                  onChange={(e) => setPlotForm((prev) => ({ ...prev, waterSource: e.target.value }))}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Irrigation Facility</label>
                <input
                  className={field}
                  placeholder="e.g. Drip Irrigation"
                  value={plotForm.irrigationFacility}
                  onChange={(e) => setPlotForm((prev) => ({ ...prev, irrigationFacility: e.target.value }))}
                />
              </div>
              <div className="sm:col-span-2 lg:col-span-3">
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Plot Notes</label>
                <input
                  className={field}
                  placeholder="e.g. Gentle slope, fertile topsoil, near solar pump"
                  value={plotForm.notes}
                  onChange={(e) => setPlotForm((prev) => ({ ...prev, notes: e.target.value }))}
                />
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={savingPlot}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow disabled:opacity-60"
              >
                <Check className="h-3.5 w-3.5" /> {savingPlot ? 'Saving…' : editingPlotId ? 'Save Plot Changes' : 'Save Plot'}
              </button>
              <button
                type="button"
                onClick={() => {
                  setShowPlotForm(false)
                  setEditingPlotId(null)
                  setPlotForm(EMPTY_PLOT_FORM)
                }}
                className="rounded-xl border border-[var(--app-border)] px-4 py-2 text-xs font-semibold text-ink-soft"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        <div className="mt-5 grid grid-cols-1 gap-3 md:grid-cols-2">
          {plots.length === 0 ? (
            <div className="md:col-span-2 rounded-xl border border-dashed border-[var(--app-border)] p-5 text-center text-xs text-ink-soft">
              No farm plots defined yet. Add named plots to track individual soil, water, and crop capacity.
            </div>
          ) : (
            plots.map((plot) => {
              const usedOnPlot = landSummary.allocations
                .filter((a) => a.plotId === plot.id && ['active', 'planned'].includes(a.cropStatus))
                .reduce((acc, a) => acc + Number(a.allocatedAcres || 0), 0)
              const freeOnPlot = Math.max(0, Number(plot.acres || 0) - usedOnPlot)
              return (
                <div
                  key={plot.id}
                  className="flex flex-col justify-between gap-3 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-display text-sm font-bold text-ink">{plot.plotName}</span>
                      <span className="rounded-full bg-emerald/10 px-2.5 py-0.5 text-xs font-bold text-agri">
                        {plot.acres} acres
                      </span>
                      <span className="rounded-full border border-[var(--app-border)] px-2 py-0.5 text-[10px] font-semibold text-ink-soft">
                        {freeOnPlot.toFixed(2)} ac free
                      </span>
                    </div>
                    <p className="text-xs text-ink-soft">
                      {[
                        plot.soilType && `Soil: ${plot.soilType}`,
                        plot.waterSource && `Source: ${plot.waterSource}`,
                        plot.irrigationFacility && `Irrigation: ${plot.irrigationFacility}`,
                        plot.waterAvailability && `Water: ${plot.waterAvailability}`,
                      ]
                        .filter(Boolean)
                        .join(' · ') || 'General agricultural plot'}
                    </p>
                    {plot.notes && <p className="text-[11px] text-ink-soft">{plot.notes}</p>}
                  </div>
                  <div className="flex items-center gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => startEditPlot(plot)}
                      className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-2.5 py-1.5 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
                    >
                      <Pencil className="h-3.5 w-3.5" /> Edit
                    </button>
                    <button
                      type="button"
                      disabled={savingPlot}
                      onClick={() => handleDeletePlot(plot, false)}
                      className="inline-flex items-center gap-1 rounded-lg border border-danger/30 px-2.5 py-1.5 text-xs font-semibold text-danger hover:bg-danger/10 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" /> Remove
                    </button>
                  </div>
                </div>
              )
            })
          )}
        </div>
      </GlassCard>

      {/* Multi-Crop Acreage Allocation & Remaining Land */}
      <GlassCard className="p-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--app-border)] pb-4">
          <div>
            <h3 className="font-display text-base font-bold text-ink">Crop-Wise Acreage Allocations</h3>
            <p className="text-xs text-ink-soft">
              Allocate land across multiple crops. Remaining unallocated acreage updates automatically and prevents over-allocation.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              setEditingAllocId(null)
              setAllocForm({
                ...EMPTY_ALLOC_FORM,
                season: profile.season || 'Kharif 2026',
                irrigationInfo: profile.waterAvailability || '',
              })
              setShowAllocForm((s) => !s)
            }}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow"
          >
            <Plus className="h-4 w-4" /> {showAllocForm && !editingAllocId ? 'Close Form' : 'Add Crop Allocation'}
          </button>
        </div>

        {/* Land Accounting Summary Bar */}
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Total Farm Land</p>
            <p className="mt-1 font-display text-xl font-bold text-ink">
              {landSummary.totalAcres != null ? `${landSummary.totalAcres} acres` : 'Not set'}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Cultivable Land</p>
            <p className="mt-1 font-display text-xl font-bold text-ink">
              {landSummary.totalAcres != null ? `${cultivableNum} acres` : 'Not set'}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Non-Cultivable</p>
            <p className="mt-1 font-display text-xl font-bold text-ink-soft">
              {landSummary.totalAcres != null ? `${nonCultivableNum} acres` : '—'}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Allocated Crops</p>
            <p className="mt-1 font-display text-xl font-bold text-agri">
              {landSummary.occupiedAcres ?? allocatedNum} acres
            </p>
          </div>
          <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">Remaining Land</p>
            <p className="mt-1 font-display text-xl font-bold text-ink">
              {remainingNum != null ? `${remainingNum} acres` : 'Set total acres first'}
            </p>
          </div>
        </div>

        {cultivableNum > 0 && (
          <div className="mt-3">
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-black/10 dark:bg-white/10">
              <div
                className="h-full rounded-full bg-gradient-to-r from-emerald to-forest transition-all duration-300"
                style={{ width: `${usagePct}%` }}
              />
            </div>
            <p className="mt-1 text-[11px] text-ink-soft">
              {usagePct}% of cultivable land ({cultivableNum} acres) currently allocated across active and planned crops ({landSummary.allocations.length} crops · {plots.length} plots).
            </p>
          </div>
        )}

        {/* Confirmation Banner when changing/deleting impacts dependent plans */}
        {pendingConfirm && (
          <div className="mt-4 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 space-y-3">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
              <div className="text-xs text-ink">
                <p className="font-bold">Confirm Plan Change</p>
                <p className="mt-1 text-ink-soft">{pendingConfirm.message}</p>
                {pendingConfirm.affectedPlans?.length > 0 && (
                  <p className="mt-1 font-semibold">Affected plans: {pendingConfirm.affectedPlans.join(', ')}</p>
                )}
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={savingAlloc}
                onClick={() =>
                  pendingConfirm.action === 'delete'
                    ? handleDeleteAllocation(pendingConfirm.alloc, true)
                    : handleSaveAllocation(null, true)
                }
                className="rounded-lg bg-amber-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-60"
              >
                Confirm & Apply Change
              </button>
              <button
                type="button"
                onClick={() => setPendingConfirm(null)}
                className="rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-1.5 text-xs font-semibold text-ink-soft"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {/* Add / Edit Allocation Form */}
        {showAllocForm && (
          <form onSubmit={(e) => handleSaveAllocation(e, false)} className="mt-5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4 space-y-4">
            <p className="font-display text-sm font-bold text-ink">
              {editingAllocId ? 'Update Crop Allocation' : 'Allocate New Crop'}
            </p>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Crop Name *</label>
                <input
                  list="agrotech-crop-options"
                  className={field}
                  placeholder="e.g. Mango, Onion, Soybean"
                  value={allocForm.cropName}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, cropName: e.target.value, cropId: '' }))}
                  required
                />
                <datalist id="agrotech-crop-options">
                  {cropCatalog.map((c) => (
                    <option key={c.id} value={c.name} />
                  ))}
                </datalist>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Variety (Optional)</label>
                <input
                  className={field}
                  placeholder="e.g. JS-335, Kesar, Bhima Kiran"
                  value={allocForm.variety}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, variety: e.target.value }))}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Farm Plot (Optional)</label>
                <select
                  className={field}
                  value={allocForm.plotId}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, plotId: e.target.value }))}
                >
                  <option value="">Farm-level (unassigned plot)</option>
                  {plots.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.plotName} ({p.acres} acres)
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Allocated Acreage (acres) *</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  className={field}
                  placeholder={remainingNum != null ? `Max ${remainingNum}` : 'e.g. 2.5'}
                  value={allocForm.allocatedAcres}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, allocatedAcres: e.target.value }))}
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Crop Status</label>
                <select
                  className={field}
                  value={allocForm.cropStatus}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, cropStatus: e.target.value }))}
                >
                  <option value="planned">Planned (counts toward occupied)</option>
                  <option value="active">Active (counts toward occupied)</option>
                  <option value="harvested">Harvested (frees land)</option>
                  <option value="archived">Archived (frees land)</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Season</label>
                <input
                  className={field}
                  placeholder="e.g. Kharif 2026"
                  value={allocForm.season}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, season: e.target.value }))}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Sowing / Planting Date</label>
                <input
                  type="date"
                  className={field}
                  value={allocForm.plantingDate}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, plantingDate: e.target.value }))}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Expected Harvesting Date (Optional)</label>
                <input
                  type="date"
                  className={field}
                  value={allocForm.expectedHarvestDate}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, expectedHarvestDate: e.target.value }))}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Current Growth Stage</label>
                <input
                  list="agrotech-growth-stages"
                  className={field}
                  placeholder="e.g. Vegetative, Flowering"
                  value={allocForm.currentGrowthStage}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, currentGrowthStage: e.target.value }))}
                />
                <datalist id="agrotech-growth-stages">
                  {GROWTH_STAGE_OPTIONS.map((stage) => (
                    <option key={stage} value={stage} />
                  ))}
                </datalist>
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Irrigation Method</label>
                <input
                  className={field}
                  placeholder="e.g. Drip / Sprinkler / Borewell"
                  value={allocForm.irrigationInfo}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, irrigationInfo: e.target.value }))}
                />
              </div>
              <div className="sm:col-span-2 lg:col-span-3">
                <label className="mb-1 block text-xs font-semibold text-ink-soft">Soil Notes</label>
                <input
                  className={field}
                  placeholder="e.g. Well-drained plot, organic compost applied"
                  value={allocForm.soilNotes}
                  onChange={(e) => setAllocForm((prev) => ({ ...prev, soilNotes: e.target.value }))}
                />
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={savingAlloc}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow disabled:opacity-60"
              >
                <Check className="h-3.5 w-3.5" /> {savingAlloc ? 'Saving…' : editingAllocId ? 'Save Changes' : 'Save Allocation'}
              </button>
              <button
                type="button"
                onClick={() => {
                  setShowAllocForm(false)
                  setEditingAllocId(null)
                  setAllocForm(EMPTY_ALLOC_FORM)
                }}
                className="rounded-xl border border-[var(--app-border)] px-4 py-2 text-xs font-semibold text-ink-soft"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        {/* Allocation List */}
        <div className="mt-5 space-y-3">
          {landSummary.allocations.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-xs text-ink-soft">
              No crop allocations recorded yet. Click <strong>Add Crop Allocation</strong> above to divide your farm land across crops.
            </div>
          ) : (
            landSummary.allocations.map((alloc) => (
              <div
                key={alloc.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-display text-sm font-bold text-ink">
                      {alloc.cropName}
                      {alloc.variety ? ` (${alloc.variety})` : ''}
                    </span>
                    <span className="rounded-full bg-emerald/10 px-2.5 py-0.5 text-xs font-bold text-agri">
                      {alloc.allocatedAcres} acres
                    </span>
                    <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${STATUS_PILL[alloc.cropStatus] || STATUS_PILL.planned}`}>
                      {alloc.cropStatus}
                    </span>
                    {alloc.plotName && (
                      <span className="rounded-full border border-[var(--app-border)] px-2 py-0.5 text-[10px] font-semibold text-ink-soft">
                        Plot: {alloc.plotName}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-ink-soft">
                    {[
                      alloc.season && `Season: ${alloc.season}`,
                      (alloc.sowingDate || alloc.plantingDate) && `Sowing: ${alloc.sowingDate || alloc.plantingDate}`,
                      alloc.expectedHarvestDate && `Expected Harvest: ${alloc.expectedHarvestDate}`,
                      alloc.currentGrowthStage && `Stage: ${alloc.currentGrowthStage}`,
                      (alloc.irrigationMethod || alloc.irrigationInfo) && `Irrigation: ${alloc.irrigationMethod || alloc.irrigationInfo}`,
                    ]
                      .filter(Boolean)
                      .join(' · ') || 'No extra schedule notes'}
                  </p>
                  {alloc.soilNotes && <p className="text-[11px] text-ink-soft">Soil notes: {alloc.soilNotes}</p>}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedChangeAlloc(alloc)}
                    className="inline-flex items-center gap-1 rounded-lg border border-sky-500/30 px-2.5 py-1.5 text-xs font-semibold text-sky-700 hover:bg-sky-500/10 dark:text-sky-300"
                  >
                    <RefreshCw className="h-3.5 w-3.5" /> Change Crop
                  </button>
                  <button
                    type="button"
                    onClick={() => startEditAllocation(alloc)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--app-border)] px-2.5 py-1.5 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
                  >
                    <Pencil className="h-3.5 w-3.5" /> Edit
                  </button>
                  <button
                    type="button"
                    disabled={savingAlloc}
                    onClick={() => handleDeleteAllocation(alloc, false)}
                    className="inline-flex items-center gap-1 rounded-lg border border-danger/30 px-2.5 py-1.5 text-xs font-semibold text-danger hover:bg-danger/10 disabled:opacity-50"
                  >
                    <Trash2 className="h-3.5 w-3.5" /> Remove
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </GlassCard>

      <CropChangePanel
        allocations={landSummary.allocations}
        plots={plots}
        cropCatalog={cropCatalog}
        proposals={cropProposals}
        selectedAllocation={selectedChangeAlloc}
        isDailyUse={isDailyUse}
        appMode={appMode}
        onSwitchToMyFarm={() => setAppMode(APP_MODES.MY_FARM)}
        onClearSelectedAllocation={() => setSelectedChangeAlloc(null)}
        onProposalUpdated={refreshCropProposals}
        onApprovedRefresh={refreshProfileAndSummary}
        showToast={showToast}
      />
    </div>
  )
}
