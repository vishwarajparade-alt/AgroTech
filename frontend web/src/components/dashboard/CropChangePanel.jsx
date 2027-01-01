import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Check,
  Layers,
  Lock,
  Pencil,
  RefreshCw,
  ShieldCheck,
  Sprout,
  X,
} from 'lucide-react'
import GlassCard from '../shared/GlassCard.jsx'
import {
  approveCropChangeProposal,
  previewCropChange,
  rejectCropChangeProposal,
  updateCropChangeProposal,
} from '../../services/farmerService.js'

const PROPOSAL_STATUS_META = {
  draft: { label: 'Draft', cls: 'bg-slate-500/15 text-ink-soft border-[var(--app-border)]' },
  preview_ready: { label: 'Preview ready', cls: 'bg-sky-500/15 text-sky-700 border-sky-500/30 dark:text-sky-300' },
  approved: { label: 'Approved', cls: 'bg-emerald/15 text-agri border-emerald/30' },
  rejected: { label: 'Rejected', cls: 'bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300' },
  failed: { label: 'Failed', cls: 'bg-danger/15 text-danger border-danger/30' },
}

const EMPTY_FORM = {
  allocation_id: '',
  new_crop: '',
  proposed_acres: '',
  proposed_sowing_date: '',
  proposed_expected_harvest_date: '',
  plot_id: '',
  season: '',
  reason: '',
}

function getDetailMessage(err, fallback) {
  const detail = err?.response?.data?.detail
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    return detail.message || fallback
  }
  if (Array.isArray(detail)) {
    return detail.map((item) => item.msg).join('. ')
  }
  return detail || err?.message || fallback
}

export default function CropChangePanel({
  allocations = [],
  plots = [],
  cropCatalog = [],
  proposals = [],
  selectedAllocation = null,
  isDailyUse = false,
  appMode = 'my_farm',
  onSwitchToMyFarm,
  onClearSelectedAllocation,
  onProposalUpdated,
  onApprovedRefresh,
  showToast,
}) {
  const [form, setForm] = useState(EMPTY_FORM)
  const [activeProposal, setActiveProposal] = useState(null)
  const [editingProposalId, setEditingProposalId] = useState(null)
  const [confirmApproveId, setConfirmApproveId] = useState(null)
  const [rejectReason, setRejectReason] = useState('')
  const [confirmRejectId, setConfirmRejectId] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (!selectedAllocation) return
    setEditingProposalId(null)
    setConfirmApproveId(null)
    setConfirmRejectId(null)
    setForm({
      allocation_id: selectedAllocation.id,
      new_crop: '',
      proposed_acres: String(selectedAllocation.allocatedAcres ?? ''),
      proposed_sowing_date: selectedAllocation.sowingDate || selectedAllocation.plantingDate || '',
      proposed_expected_harvest_date: selectedAllocation.expectedHarvestDate || '',
      plot_id: selectedAllocation.plotId || '',
      season: selectedAllocation.season || '',
      reason: '',
    })
  }, [selectedAllocation])

  const loadProposalIntoForm = (proposal) => {
    setActiveProposal(proposal)
    setEditingProposalId(proposal.id)
    setConfirmApproveId(null)
    setConfirmRejectId(null)
    setForm({
      allocation_id: proposal.allocation_id || '',
      new_crop: proposal.new_crop || '',
      proposed_acres: proposal.proposed_acres != null ? String(proposal.proposed_acres) : '',
      proposed_sowing_date: proposal.proposed_sowing_date || '',
      proposed_expected_harvest_date: proposal.proposed_expected_harvest_date || '',
      plot_id: proposal.plot_id || '',
      season: proposal.season || '',
      reason: proposal.reason || '',
    })
  }

  const handleSubmitPreview = async (status = 'preview_ready') => {
    if (isDailyUse) {
      showToast('Switch to My Farm mode to preview or manage farmer crop changes.', 'error')
      return
    }
    if (!form.allocation_id) {
      showToast('Select an existing crop allocation first.', 'error')
      return
    }
    if (!form.new_crop.trim()) {
      showToast('Enter a proposed new crop.', 'error')
      return
    }
    const parsedAcres = form.proposed_acres.trim() ? Number(form.proposed_acres) : undefined
    if (parsedAcres !== undefined && (!Number.isFinite(parsedAcres) || parsedAcres <= 0)) {
      showToast('Proposed acreage must be greater than 0 acres.', 'error')
      return
    }

    const payload = {
      allocation_id: form.allocation_id,
      new_crop: form.new_crop.trim(),
      proposed_acres: parsedAcres,
      proposed_sowing_date: form.proposed_sowing_date || undefined,
      proposed_expected_harvest_date: form.proposed_expected_harvest_date || undefined,
      plot_id: form.plot_id || '',
      season: form.season.trim() || undefined,
      reason: form.reason.trim() || undefined,
      status,
      mode: appMode,
    }

    setSubmitting(true)
    try {
      const saved = editingProposalId
        ? await updateCropChangeProposal(editingProposalId, payload, appMode)
        : await previewCropChange(payload, appMode)
      setActiveProposal(saved)
      setEditingProposalId(saved.id)
      setConfirmApproveId(null)
      if (onProposalUpdated) await onProposalUpdated()
      showToast(
        status === 'draft'
          ? 'Draft proposal saved without modifying official farm records.'
          : 'Impact preview updated. Review details below before approving.',
        'success'
      )
    } catch (err) {
      showToast(getDetailMessage(err, 'Could not generate crop change impact preview.'), 'error')
    } finally {
      setSubmitting(false)
    }
  }

  const handleApprove = async (proposal) => {
    if (!proposal?.id || isDailyUse) return
    setSubmitting(true)
    try {
      const result = await approveCropChangeProposal(proposal.id, {
        confirmed: true,
        mode: appMode,
      })
      setActiveProposal(result.proposal)
      setEditingProposalId(null)
      setConfirmApproveId(null)
      if (onClearSelectedAllocation) onClearSelectedAllocation()
      if (onApprovedRefresh) await onApprovedRefresh(result.summary)
      if (onProposalUpdated) await onProposalUpdated()
      showToast(
        `Approved crop change to ${result.allocation?.cropName || proposal.new_crop}. Official records updated cleanly.`,
        'success'
      )
    } catch (err) {
      const failedProposal = err?.response?.data?.detail?.proposal
      if (failedProposal) {
        setActiveProposal(failedProposal)
      }
      if (onProposalUpdated) await onProposalUpdated()
      showToast(getDetailMessage(err, 'Crop change approval failed; official farm records were kept unchanged.'), 'error')
    } finally {
      setSubmitting(false)
    }
  }

  const handleReject = async (proposal) => {
    if (!proposal?.id || isDailyUse) return
    setSubmitting(true)
    try {
      const rejected = await rejectCropChangeProposal(proposal.id, {
        reason: rejectReason.trim() || undefined,
        mode: appMode,
      })
      setActiveProposal(rejected)
      setConfirmRejectId(null)
      setConfirmApproveId(null)
      setRejectReason('')
      setEditingProposalId(null)
      if (onProposalUpdated) await onProposalUpdated()
      showToast('Proposal rejected. Official crop allocations and plans remain unchanged.', 'success')
    } catch (err) {
      showToast(getDetailMessage(err, 'Could not reject crop change proposal.'), 'error')
    } finally {
      setSubmitting(false)
    }
  }

  const preview = activeProposal?.preview || null
  const statusInfo = PROPOSAL_STATUS_META[activeProposal?.status] || PROPOSAL_STATUS_META.preview_ready
  const canEditProposal = activeProposal && activeProposal.status !== 'approved' && activeProposal.status !== 'rejected'
  const canApproveOrReject =
    activeProposal &&
    activeProposal.status !== 'approved' &&
    activeProposal.status !== 'rejected' &&
    preview?.can_approve

  return (
    <GlassCard className="p-6" hover={false}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 font-display text-lg font-bold text-ink">
            <RefreshCw className="h-5 w-5 text-agri" />
            Crop Change Impact Preview &amp; Approval
          </h3>
          <p className="mt-1 text-xs text-ink-soft">
            Preview land, budget, seasonal, harvest, and market impact safely before approving any change to an existing crop allocation.
          </p>
        </div>
        {activeProposal && (
          <span className={`rounded-full border px-3 py-1 text-xs font-bold uppercase ${statusInfo.cls}`}>
            Status: {statusInfo.label}
          </span>
        )}
      </div>

      {isDailyUse && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-ink">
          <div className="flex items-center gap-2">
            <Lock className="h-4 w-4 text-amber-600 shrink-0" />
            <span>
              <strong>Daily Use mode active:</strong> Farmer-specific crop change previews and approvals are disabled so general advice never modifies your official farm records.
            </span>
          </div>
          {onSwitchToMyFarm && (
            <button
              type="button"
              onClick={onSwitchToMyFarm}
              className="rounded-xl bg-gradient-to-r from-emerald to-forest px-3.5 py-2 text-xs font-semibold text-white"
            >
              Switch to My Farm
            </button>
          )}
        </div>
      )}

      {!isDailyUse && (
        <div className="mt-5 grid gap-4 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-4 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-ink-soft">Existing Crop Allocation *</label>
            <select
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
              value={form.allocation_id}
              onChange={(e) => {
                const chosen = allocations.find((a) => a.id === e.target.value)
                setEditingProposalId(null)
                setActiveProposal(null)
                setForm((prev) => ({
                  ...prev,
                  allocation_id: e.target.value,
                  proposed_acres: chosen ? String(chosen.allocatedAcres ?? '') : prev.proposed_acres,
                  proposed_sowing_date: chosen ? (chosen.sowingDate || chosen.plantingDate || '') : prev.proposed_sowing_date,
                  proposed_expected_harvest_date: chosen ? (chosen.expectedHarvestDate || '') : prev.proposed_expected_harvest_date,
                  plot_id: chosen ? (chosen.plotId || '') : prev.plot_id,
                  season: chosen ? (chosen.season || '') : prev.season,
                }))
              }}
            >
              <option value="">Select allocation…</option>
              {allocations.map((alloc) => (
                <option key={alloc.id} value={alloc.id}>
                  {alloc.cropName} ({alloc.allocatedAcres} ac{alloc.plotName ? ` · ${alloc.plotName}` : ''})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-ink-soft">Proposed New Crop *</label>
            <input
              list="crop-change-catalog-list"
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
              placeholder="e.g. Gram (Chickpea)"
              value={form.new_crop}
              onChange={(e) => setForm((prev) => ({ ...prev, new_crop: e.target.value }))}
            />
            <datalist id="crop-change-catalog-list">
              {cropCatalog.map((c) => (
                <option key={c.id || c.name} value={c.name} />
              ))}
            </datalist>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-ink-soft">Proposed Acreage</label>
            <input
              type="number"
              step="0.01"
              min="0.01"
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
              placeholder="Defaults to existing"
              value={form.proposed_acres}
              onChange={(e) => setForm((prev) => ({ ...prev, proposed_acres: e.target.value }))}
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-ink-soft">Proposed Sowing Date</label>
            <input
              type="date"
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
              value={form.proposed_sowing_date}
              onChange={(e) => setForm((prev) => ({ ...prev, proposed_sowing_date: e.target.value }))}
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-ink-soft">Expected Harvest (optional)</label>
            <input
              type="date"
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
              value={form.proposed_expected_harvest_date}
              onChange={(e) => setForm((prev) => ({ ...prev, proposed_expected_harvest_date: e.target.value }))}
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-ink-soft">Target Plot</label>
            <select
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
              value={form.plot_id}
              onChange={(e) => setForm((prev) => ({ ...prev, plot_id: e.target.value }))}
            >
              <option value="">Whole-farm / No specific plot</option>
              {plots.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.plotName} ({p.acres} ac)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-ink-soft">Season</label>
            <input
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
              placeholder="e.g. Rabi 2026-27"
              value={form.season}
              onChange={(e) => setForm((prev) => ({ ...prev, season: e.target.value }))}
            />
          </div>

          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-semibold text-ink-soft">Reason for Crop Change (optional)</label>
            <input
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-sm text-ink focus:border-emerald focus:outline-none"
              placeholder="e.g. Switching to short-duration pulse due to lower water storage"
              value={form.reason}
              onChange={(e) => setForm((prev) => ({ ...prev, reason: e.target.value }))}
            />
          </div>

          <div className="sm:col-span-2 lg:col-span-3 flex flex-wrap items-center gap-2 pt-1">
            <button
              type="button"
              disabled={submitting || allocations.length === 0}
              onClick={() => handleSubmitPreview('preview_ready')}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              {submitting ? 'Calculating…' : editingProposalId ? 'Update Impact Preview' : 'Preview Impact'}
            </button>
            <button
              type="button"
              disabled={submitting || allocations.length === 0}
              onClick={() => handleSubmitPreview('draft')}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] px-4 py-2 text-xs font-semibold text-ink hover:border-emerald/40 disabled:opacity-50"
            >
              Save Draft
            </button>
            {editingProposalId && (
              <button
                type="button"
                onClick={() => {
                  setEditingProposalId(null)
                  setActiveProposal(null)
                  setForm(EMPTY_FORM)
                  if (onClearSelectedAllocation) onClearSelectedAllocation()
                }}
                className="rounded-xl border border-[var(--app-border)] px-3.5 py-2 text-xs font-semibold text-ink-soft"
              >
                Reset
              </button>
            )}
          </div>
        </div>
      )}

      {/* Active Preview Breakdown */}
      {preview && activeProposal && (
        <div className="mt-5 space-y-4 rounded-xl border border-emerald/25 bg-[var(--app-surface)] p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h4 className="font-display text-sm font-bold text-ink">
                Impact Preview: {preview.existing_crop} → {preview.new_crop}
              </h4>
              {activeProposal.failure_reason && (
                <p className="mt-1 text-xs font-semibold text-danger">
                  Last attempt failed: {activeProposal.failure_reason}
                </p>
              )}
            </div>
            <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${statusInfo.cls}`}>
              {statusInfo.label}
            </span>
          </div>

          {!preview.land_impact?.is_valid && (
            <div className="rounded-xl border border-danger/30 bg-danger/10 p-3 text-xs text-danger">
              <div className="flex items-center gap-1.5 font-bold">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                Cannot approve until land limits are resolved:
              </div>
              <ul className="mt-1 list-disc pl-5 space-y-0.5">
                {(preview.land_impact?.validation_errors || []).map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Before vs After Table */}
          <div className="overflow-x-auto rounded-xl border border-[var(--app-border)]">
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--app-bg)] text-ink-soft">
                <tr>
                  <th className="px-3 py-2 font-semibold">Dimension</th>
                  <th className="px-3 py-2 font-semibold">Existing Crop Plan</th>
                  <th className="px-3 py-2 font-semibold">Proposed Change</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--app-border)]">
                {(preview.comparison_rows || []).map((row) => (
                  <tr key={row.field}>
                    <td className="px-3 py-2 font-semibold text-ink">{row.field}</td>
                    <td className="px-3 py-2 text-ink-soft">{row.existing}</td>
                    <td className="px-3 py-2 font-medium text-ink">{row.proposed}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Downstream Impact Cards */}
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 text-xs space-y-1">
              <div className="flex items-center gap-1.5 font-bold text-ink">
                <Layers className="h-4 w-4 text-agri" /> Land Allocation
              </div>
              <p className="text-ink-soft">
                Existing: {preview.land_impact?.existing_allocated_acres} ac → Proposed: {preview.land_impact?.proposed_acres} ac
              </p>
              <p className="text-ink-soft">
                Remaining cultivable: {preview.land_impact?.remaining_cultivable_before ?? 'Insufficient data'} ac →{' '}
                {preview.land_impact?.remaining_cultivable_after ?? 'Insufficient data'} ac
              </p>
            </div>

            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 text-xs space-y-1">
              <div className="flex items-center gap-1.5 font-bold text-ink">
                <Sprout className="h-4 w-4 text-agri" /> Budget Optimizer
              </div>
              <p className="text-ink-soft">{preview.budget_impact?.proposed_budget_label}</p>
              <p className="text-ink-soft">{preview.budget_impact?.impact_note}</p>
            </div>

            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 text-xs space-y-1">
              <div className="flex items-center gap-1.5 font-bold text-ink">
                <ShieldCheck className="h-4 w-4 text-agri" /> Seasonal Planner
              </div>
              <p className="text-ink-soft">{preview.seasonal_impact?.schedule_note}</p>
              <p className="text-[11px] text-ink-soft">
                Completed tasks preserved: {preview.seasonal_impact?.completed_tasks_preserved_count ?? 0}
              </p>
            </div>

            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 text-xs space-y-1">
              <div className="font-bold text-ink">Harvest Planner</div>
              <p className="text-ink-soft">
                Expected harvest: {preview.harvest_impact?.existing_expected_harvest_date} →{' '}
                {preview.harvest_impact?.proposed_expected_harvest_date}
              </p>
              <p className="text-ink-soft">
                {preview.harvest_impact?.readiness_impact_note} (Harvest records preserved: {preview.harvest_impact?.existing_harvest_records_count ?? 0})
              </p>
            </div>

            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 text-xs space-y-1 md:col-span-2">
              <div className="font-bold text-ink">Market Analysis &amp; Watchlist</div>
              <p className="text-ink-soft">{preview.market_impact?.selling_schedule_note}</p>
              <p className="text-[11px] text-ink-soft">
                Existing crop watchlist entries: {preview.market_impact?.existing_crop_watchlist_count ?? 0} · New crop tracked:{' '}
                {preview.market_impact?.new_crop_in_watchlist ? 'Yes' : 'No'}. {preview.market_impact?.watchlist_action_hint}
              </p>
            </div>
          </div>

          {/* Workflow Actions */}
          {!isDailyUse && (canEditProposal || canApproveOrReject) && (
            <div className="space-y-3 border-t border-[var(--app-border)] pt-3">
              <div className="flex flex-wrap items-center gap-2">
                {canEditProposal && (
                  <button
                    type="button"
                    onClick={() => loadProposalIntoForm(activeProposal)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] px-3.5 py-2 text-xs font-semibold text-ink hover:border-emerald/40"
                  >
                    <Pencil className="h-3.5 w-3.5" /> Edit proposal
                  </button>
                )}
                {canApproveOrReject && confirmApproveId !== activeProposal.id && (
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => {
                      setConfirmApproveId(activeProposal.id)
                      setConfirmRejectId(null)
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white shadow-glow disabled:opacity-50"
                  >
                    <Check className="h-3.5 w-3.5" /> Approve change
                  </button>
                )}
                {canEditProposal && confirmRejectId !== activeProposal.id && (
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => {
                      setConfirmRejectId(activeProposal.id)
                      setConfirmApproveId(null)
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-danger/30 px-3.5 py-2 text-xs font-semibold text-danger hover:bg-danger/10 disabled:opacity-50"
                  >
                    <X className="h-3.5 w-3.5" /> Reject change
                  </button>
                )}
              </div>

              {confirmApproveId === activeProposal.id && (
                <div className="rounded-xl border border-emerald/40 bg-emerald/10 p-4 text-xs">
                  <p className="font-semibold text-ink">
                    Confirm applying this crop change ({preview.existing_crop} → {preview.new_crop}, {preview.proposed_acres} acres)?
                  </p>
                  <p className="mt-1 text-ink-soft">
                    Remaining land limits will be re-validated at commit time. Historical expenses, completed tasks, and harvest records remain preserved, and pending tasks will be flagged for review.
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => handleApprove(activeProposal)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
                    >
                      <Check className="h-3.5 w-3.5" /> {submitting ? 'Applying…' : 'Confirm Approve Change'}
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmApproveId(null)}
                      className="rounded-xl border border-[var(--app-border)] px-3.5 py-2 text-xs font-semibold text-ink-soft"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              {confirmRejectId === activeProposal.id && (
                <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs space-y-2">
                  <p className="font-semibold text-ink">Reject this crop change proposal?</p>
                  <input
                    className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                    placeholder="Optional rejection reason…"
                    value={rejectReason}
                    onChange={(e) => setRejectReason(e.target.value)}
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => handleReject(activeProposal)}
                      className="rounded-xl bg-danger px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
                    >
                      Confirm Reject
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmRejectId(null)}
                      className="rounded-xl border border-[var(--app-border)] px-3.5 py-2 text-xs font-semibold text-ink-soft"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Saved Proposals History */}
      {proposals.length > 0 && (
        <div className="mt-5 space-y-2">
          <h4 className="text-xs font-bold uppercase tracking-wider text-ink-soft">
            Crop Change Proposals ({proposals.length})
          </h4>
          <div className="space-y-2">
            {proposals.map((prop) => {
              const meta = PROPOSAL_STATUS_META[prop.status] || PROPOSAL_STATUS_META.draft
              return (
                <div
                  key={prop.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2.5 text-xs"
                >
                  <div>
                    <span className="font-semibold text-ink">
                      {prop.existing_crop} → {prop.new_crop}
                    </span>
                    <span className="ml-2 text-ink-soft">({prop.proposed_acres} acres)</span>
                    {prop.failure_reason && (
                      <p className="mt-0.5 text-[11px] text-danger">{prop.failure_reason}</p>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${meta.cls}`}>
                      {meta.label}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setActiveProposal(prop)
                        if (prop.status !== 'approved' && prop.status !== 'rejected') {
                          loadProposalIntoForm(prop)
                        }
                      }}
                      className="rounded-lg border border-[var(--app-border)] px-2.5 py-1 text-[11px] font-semibold text-ink hover:border-emerald/40"
                    >
                      Inspect
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </GlassCard>
  )
}
