import { useState } from 'react'
import { LocateFixed, MapPin, ShieldCheck, AlertTriangle } from 'lucide-react'
import { reverseGeocodeLocation } from '../../services/farmerService.js'

const STATUS_BADGE = {
  granted: 'bg-emerald/10 text-agri border-emerald/30',
  denied: 'bg-amber-500/10 text-amber-700 border-amber-500/30',
  unavailable: 'bg-amber-500/10 text-amber-700 border-amber-500/30',
  unknown: 'bg-black/5 text-ink-soft border-[var(--app-border)]',
}

export default function LocationPermissionControl({
  value = {},
  onChange,
  onResolvedAddress,
  compact = false,
}) {
  const [detecting, setDetecting] = useState(false)
  const [notice, setNotice] = useState('')
  const [errorMsg, setErrorMsg] = useState('')

  const permissionStatus = value.locationPermissionStatus || 'unknown'
  const locationSource = value.locationSource || 'manual'
  const hasCoords = value.latitude != null && value.longitude != null

  const updateFields = (patch) => {
    onChange?.({
      latitude: value.latitude ?? null,
      longitude: value.longitude ?? null,
      locationPermissionStatus: permissionStatus,
      locationSource,
      ...patch,
    })
  }

  const handleRequestGps = () => {
    setErrorMsg('')
    setNotice('')
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      updateFields({
        latitude: null,
        longitude: null,
        locationPermissionStatus: 'unavailable',
        locationSource: 'manual',
      })
      setErrorMsg('GPS location is unavailable in this browser. Please choose your state, district, and village manually.')
      return
    }

    setDetecting(true)
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = Number(pos.coords.latitude.toFixed(6))
        const lon = Number(pos.coords.longitude.toFixed(6))
        updateFields({
          latitude: lat,
          longitude: lon,
          locationPermissionStatus: 'granted',
          locationSource: 'gps',
        })
        try {
          const geo = await reverseGeocodeLocation(lat, lon)
          if (geo?.resolved) {
            onResolvedAddress?.(geo)
            setNotice(
              `GPS verified (${lat.toFixed(4)}, ${lon.toFixed(4)})` +
                (geo.district ? ` · Resolved ${geo.district}${geo.state ? `, ${geo.state}` : ''}.` : '.')
            )
          } else {
            setNotice(`GPS coordinates saved (${lat.toFixed(4)}, ${lon.toFixed(4)}). Confirm your district/village below.`)
          }
        } catch {
          setNotice(`GPS coordinates saved (${lat.toFixed(4)}, ${lon.toFixed(4)}). Confirm your district/village below.`)
        } finally {
          setDetecting(false)
        }
      },
      (err) => {
        setDetecting(false)
        if (err?.code === 1) {
          updateFields({
            latitude: null,
            longitude: null,
            locationPermissionStatus: 'denied',
            locationSource: 'manual',
          })
          setErrorMsg('Location permission was denied. Manual location entry remains enabled below.')
        } else {
          updateFields({
            latitude: null,
            longitude: null,
            locationPermissionStatus: 'unavailable',
            locationSource: 'manual',
          })
          setErrorMsg('Unable to read GPS signal right now. Please enter your state, district, and village manually.')
        }
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 }
    )
  }

  const handleUseManual = () => {
    setErrorMsg('')
    setNotice('Switched to manual location entry. GPS coordinates cleared.')
    updateFields({
      latitude: null,
      longitude: null,
      locationPermissionStatus: permissionStatus === 'granted' ? 'unknown' : permissionStatus,
      locationSource: 'manual',
    })
  }

  return (
    <div className={`rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] ${compact ? 'p-3' : 'p-3.5'} space-y-2.5`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-ink">
          <MapPin className="h-4 w-4 text-agri" />
          <span>Farm Location & GPS Permission</span>
        </div>
        <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${STATUS_BADGE[permissionStatus] || STATUS_BADGE.unknown}`}>
          <ShieldCheck className="h-3 w-3" />
          {locationSource === 'gps' && hasCoords ? `GPS · ${permissionStatus}` : `Manual · ${permissionStatus}`}
        </span>
      </div>

      <p className="text-[11px] leading-relaxed text-ink-soft">
        GPS coordinates are only requested when you click below, to help prefill your district and calculate distances to nearby mandis.
      </p>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={handleRequestGps}
          disabled={detecting}
          className="inline-flex items-center gap-1.5 rounded-lg border border-emerald/40 bg-emerald/10 px-3 py-1.5 text-xs font-semibold text-agri hover:bg-emerald/15 disabled:opacity-60 transition-colors"
        >
          <LocateFixed className={`h-3.5 w-3.5 ${detecting ? 'animate-spin' : ''}`} />
          {detecting ? 'Detecting Location…' : 'Use My Current GPS Location'}
        </button>

        {(locationSource === 'gps' || hasCoords) && (
          <button
            type="button"
            onClick={handleUseManual}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs font-semibold text-ink-soft hover:text-ink transition-colors"
          >
            Enter Manually Only
          </button>
        )}
      </div>

      {hasCoords && locationSource === 'gps' && (
        <p className="text-[11px] font-medium text-agri">
          Saved coordinates: {Number(value.latitude).toFixed(4)}° N, {Number(value.longitude).toFixed(4)}° E
        </p>
      )}
      {notice && (
        <p className="text-[11px] font-medium text-agri">{notice}</p>
      )}
      {errorMsg && (
        <div className="flex items-start gap-1.5 rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-2 text-[11px] text-amber-800 dark:text-amber-200">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}
    </div>
  )
}
