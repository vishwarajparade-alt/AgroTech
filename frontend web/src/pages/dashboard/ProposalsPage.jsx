import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileClock,
  Lock,
  RefreshCw,
  Send,
  Shield,
  ShieldAlert,
  XCircle,
} from 'lucide-react'
import GlassCard from '../../components/shared/GlassCard.jsx'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import {
  adminApproveProposal,
  adminMarkNeedsReview,
  adminRejectProposal,
  applyProposal,
  cancelProposal,
  getAdminProposalQueue,
  getProposalAuditHistory,
  getProposalDetail,
  listProposals,
  refreshProposal,
  submitProposal,
} from '../../services/proposalService.js'

const STATUS_BADGE = {
  draft: 'border-[var(--app-border)] bg-[var(--app-surface)] text-ink-soft',
  pending: 'border-sky-500/30 bg-sky-500/12 text-sky-700 dark:text-sky-300',
  approved: 'border-emerald/35 bg-emerald/12 text-agri',
  rejected: 'border-danger/35 bg-danger/10 text-danger',
  cancelled: 'border-slate-400/35 bg-slate-500/10 text-ink-soft',
  needs_review: 'border-amber-500/35 bg-amber-500/12 text-amber-800 dark:text-amber-300',
  applied: 'border-forest/35 bg-forest/15 text-agri font-bold',
}

const TYPE_LABEL = {
  crop_change: 'Crop Change',
  budget_revision: 'Budget Revision',
  seasonal_adjustment: 'Seasonal Adjustment',
  harvest_correction: 'Harvest Correction',
}

const STATUS_TABS = ['all', 'draft', 'pending', 'approved', 'needs_review', 'applied', 'rejected', 'cancelled']

function formatError(err, fallback = 'Operation failed.') {
  const detail = err?.response?.data?.detail
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    return detail.message || fallback
  }
  if (Array.isArray(detail)) {
    return detail.map((d) => d.msg).join('. ')
  }
  return detail || err?.message || fallback
}

export default function ProposalsPage() {
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const { showToast } = useToast()

  const [statusFilter, setStatusFilter] = useState('all')
  const [proposals, setProposals] = useState([])
  const [counts, setCounts] = useState({})
  const [auditEvents, setAuditEvents] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [detailData, setDetailData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [detailLoading, setDetailLoading] = useState(false)
  const [busyAction, setBusyAction] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  // Admin governance verification panel (only usable with valid server admin secret)
  const [reviewerOpen, setReviewerOpen] = useState(false)
  const [adminSecret, setAdminSecret] = useState('')
  const [adminReason, setAdminReason] = useState('')
  const [adminQueue, setAdminQueue] = useState([])
  const [adminError, setAdminError] = useState('')

  const loadWorkspace = useCallback(async () => {
    if (isDailyUse) {
      setProposals([])
      setAuditEvents([])
      setDetailData(null)
      setLoading(false)
      return
    }
    setLoading(true)
    setErrorMsg('')
    try {
      const [pRes, aRes] = await Promise.all([
        listProposals({ status: statusFilter === 'all' ? null : statusFilter, mode: appMode }),
        getProposalAuditHistory({ limit: 50, mode: appMode }),
      ])
      const items = Array.isArray(pRes?.proposals) ? pRes.proposals : []
      setProposals(items)
      setCounts(pRes?.counts || {})
      setAuditEvents(Array.isArray(aRes?.events) ? aRes.events : [])
      setSelectedId((prev) => (prev && items.some((x) => x.id === prev) ? prev : items[0]?.id || null))
    } catch (err) {
      setErrorMsg(formatError(err, 'Could not load proposals or audit trail.'))
    } finally {
      setLoading(false)
    }
  }, [appMode, isDailyUse, statusFilter])

  useEffect(() => {
    loadWorkspace()
  }, [loadWorkspace])

  useEffect(() => {
    if (!selectedId || isDailyUse) {
      setDetailData(null)
      return
    }
    let active = true
    setDetailLoading(true)
    getProposalDetail(selectedId, appMode)
      .then((res) => {
        if (active) setDetailData(res)
      })
      .catch(() => {
        if (active) setDetailData(null)
      })
      .finally(() => {
        if (active) setDetailLoading(false)
      })
    return () => {
      active = false
    }
  }, [selectedId, appMode, isDailyUse, proposals])

  const runFarmerAction = async (fn, successMsg) => {
    setBusyAction(true)
    setErrorMsg('')
    try {
      await fn()
      showToast(successMsg, 'success')
      await loadWorkspace()
    } catch (err) {
      const msg = formatError(err, 'Could not complete proposal action.')
      setErrorMsg(msg)
      showToast(msg, 'error')
      await loadWorkspace()
    } finally {
      setBusyAction(false)
    }
  }

  const loadAdminQueue = async () => {
    if (!adminSecret.trim()) {
      setAdminError('Enter the authorized server Admin Secret to load the review queue.')
      return
    }
    setAdminError('')
    setBusyAction(true)
    try {
      const res = await getAdminProposalQueue(adminSecret.trim())
      setAdminQueue(Array.isArray(res?.proposals) ? res.proposals : [])
    } catch (err) {
      setAdminQueue([])
      setAdminError(formatError(err, 'Admin verification failed.'))
    } finally {
      setBusyAction(false)
    }
  }

  const runAdminDecision = async (proposalId, action) => {
    if (!adminSecret.trim()) {
      setAdminError('Authorized Admin Secret is required.')
      return
    }
    setAdminError('')
    setBusyAction(true)
    try {
      if (action === 'approve') {
        await adminApproveProposal(proposalId, adminSecret.trim(), { reason: adminReason || 'Verified and approved by reviewer' })
      } else if (action === 'reject') {
        await adminRejectProposal(proposalId, adminSecret.trim(), { reason: adminReason })
      } else {
        await adminMarkNeedsReview(proposalId, adminSecret.trim(), { reason: adminReason })
      }
      setAdminReason('')
      showToast(`Proposal updated (${action}).`, 'success')
      await Promise.all([loadWorkspace(), loadAdminQueue()])
    } catch (err) {
      const msg = formatError(err, 'Reviewer action was rejected.')
      setAdminError(msg)
      showToast(msg, 'error')
    } finally {
      setBusyAction(false)
    }
  }

  if (isDailyUse) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Governance & Audit"
          title="Change Proposals & Approvals"
          subtitle="Unified lifecycle governance for crop, budget, seasonal, and harvest updates."
        />
        <GlassCard className="p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-amber-500/15 text-amber-700 dark:text-amber-300">
                <Lock className="h-5 w-5" />
              </div>
              <div>
                <h2 className="font-display text-base font-bold text-ink">Private to My Farm Mode</h2>
                <p className="mt-1 text-sm text-ink-soft">
                  Daily Use mode does not expose your private farm proposals, approval statuses, or audit history. Switch to My Farm mode to review or apply proposals.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setAppMode('my_farm')}
              className="rounded-xl bg-gradient-to-r from-forest to-emerald px-4 py-2.5 text-xs font-bold text-white shadow-sm"
            >
              Switch to My Farm
            </button>
          </div>
        </GlassCard>
      </div>
    )
  }

  const activeProp = detailData?.proposal || proposals.find((p) => p.id === selectedId) || null
  const activeTrail = detailData?.audit_events || auditEvents.filter((e) => e.proposal_id === selectedId)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHeader
          eyebrow="My Farm · Governance"
          title="Unified Change Proposals & Audit"
          subtitle="Track draft, pending, approved, stale-conflict review, and safely applied changes with append-only history."
        />
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setReviewerOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-surface px-3 py-2 text-xs font-semibold text-ink hover:border-agri"
          >
            <Shield className="h-3.5 w-3.5 text-agri" />
            {reviewerOpen ? 'Hide Reviewer Console' : 'Authorized Reviewer Console'}
          </button>
          <button
            type="button"
            onClick={loadWorkspace}
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-surface px-3 py-2 text-xs font-semibold text-ink hover:border-agri"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Authorized Reviewer Console (strictly protected by backend Admin Secret) */}
      {reviewerOpen && (
        <GlassCard className="p-4 border-amber-500/30">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h3 className="font-display text-sm font-bold text-ink flex items-center gap-1.5">
                <ShieldAlert className="h-4 w-4 text-amber-600" /> Reviewer / Admin Approval Controls
              </h3>
              <p className="text-xs text-ink-soft">
                Requires valid server Admin Secret. Approving sets status to <code>approved</code> only—farmers must separately verify and apply changes.
              </p>
            </div>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-12">
            <input
              type="password"
              value={adminSecret}
              onChange={(e) => setAdminSecret(e.target.value)}
              placeholder="Server Admin Secret (X-Admin-Secret)"
              className="sm:col-span-4 rounded-xl border border-border bg-surface px-3 py-2 text-xs text-ink"
            />
            <input
              type="text"
              value={adminReason}
              onChange={(e) => setAdminReason(e.target.value)}
              placeholder="Approval / rejection / review reason (min 5 chars for reject/review)"
              className="sm:col-span-6 rounded-xl border border-border bg-surface px-3 py-2 text-xs text-ink"
            />
            <button
              type="button"
              onClick={loadAdminQueue}
              disabled={busyAction}
              className="sm:col-span-2 rounded-xl bg-forest px-3 py-2 text-xs font-bold text-white disabled:opacity-50"
            >
              Load Queue
            </button>
          </div>
          {adminError && <p className="mt-2 text-xs font-semibold text-danger">{adminError}</p>}
          {adminQueue.length > 0 && (
            <div className="mt-3 space-y-2 max-h-60 overflow-y-auto">
              {adminQueue.map((item) => (
                <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface p-2.5 text-xs">
                  <div>
                    <span className="font-bold text-ink">{TYPE_LABEL[item.proposal_type] || item.proposal_type}</span>
                    <span className="mx-1.5 text-ink-soft">·</span>
                    <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${STATUS_BADGE[item.status] || ''}`}>
                      {item.status}
                    </span>
                    <p className="mt-0.5 text-[11px] text-ink-soft">{item.impact_summary?.headline || item.reason || item.id}</p>
                  </div>
                  {(item.status === 'pending' || item.status === 'needs_review') && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => runAdminDecision(item.id, 'approve')}
                        className="rounded-lg bg-emerald/15 px-2.5 py-1 font-bold text-agri hover:bg-emerald/25"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => runAdminDecision(item.id, 'needs_review')}
                        className="rounded-lg bg-amber-500/15 px-2.5 py-1 font-bold text-amber-800 dark:text-amber-300"
                      >
                        Flag Review
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => runAdminDecision(item.id, 'reject')}
                        className="rounded-lg bg-danger/15 px-2.5 py-1 font-bold text-danger"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </GlassCard>
      )}

      {/* Status Filter Bar */}
      <div className="flex flex-wrap items-center gap-1.5">
        {STATUS_TABS.map((tab) => {
          const countVal = tab === 'all' ? counts.total : counts[tab]
          const active = statusFilter === tab
          return (
            <button
              key={tab}
              type="button"
              onClick={() => setStatusFilter(tab)}
              className={`rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors ${
                active
                  ? 'border-agri bg-emerald/15 text-agri'
                  : 'border-border bg-surface text-ink-soft hover:text-ink'
              }`}
            >
              {tab === 'needs_review' ? 'Needs Review' : tab.charAt(0).toUpperCase() + tab.slice(1)}
              {typeof countVal === 'number' ? ` (${countVal})` : ''}
            </button>
          )
        })}
      </div>

      {errorMsg && (
        <div className="flex items-start gap-2 rounded-xl border border-danger/35 bg-danger/10 p-3 text-xs text-danger">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{errorMsg}</span>
        </div>
      )}

      {loading ? (
        <PageLoader label="Loading farm change proposals and audit log..." />
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Proposal List */}
          <div className="lg:col-span-5 space-y-2.5">
            {proposals.length === 0 ? (
              <GlassCard className="p-6 text-center">
                <ClipboardCheck className="mx-auto h-8 w-8 text-ink-soft/60" />
                <p className="mt-2 font-display text-sm font-bold text-ink">No Proposals Found</p>
                <p className="mt-1 text-xs text-ink-soft">
                  When you stage a crop change, budget revision, seasonal shift, or harvest correction for governance review, it appears here.
                </p>
              </GlassCard>
            ) : (
              proposals.map((prop) => {
                const selected = prop.id === selectedId
                return (
                  <button
                    key={prop.id}
                    type="button"
                    onClick={() => setSelectedId(prop.id)}
                    className={`w-full text-left rounded-2xl border p-3.5 transition-colors ${
                      selected
                        ? 'border-agri bg-emerald/8 shadow-xs'
                        : 'border-border bg-surface hover:border-agri/50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-ink">
                        {TYPE_LABEL[prop.proposal_type] || prop.proposal_type} · v{prop.version || 1}
                      </span>
                      <span className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold ${STATUS_BADGE[prop.status] || ''}`}>
                        {prop.status}
                      </span>
                    </div>
                    <p className="mt-1 text-xs font-medium text-ink truncate">
                      {prop.impact_summary?.headline || prop.reason || prop.id}
                    </p>
                    <p className="mt-1 text-[10px] text-ink-soft">
                      Updated: {String(prop.updated_at || prop.created_at || '').replace('T', ' ').slice(0, 19)}
                    </p>
                  </button>
                )
              })
            )}
          </div>

          {/* Detail + Impact Preview + Timeline */}
          <div className="lg:col-span-7 space-y-4">
            {activeProp ? (
              <GlassCard className="p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="font-display text-base font-bold text-ink">
                        {TYPE_LABEL[activeProp.proposal_type] || activeProp.proposal_type}
                      </h3>
                      <span className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${STATUS_BADGE[activeProp.status] || ''}`}>
                        {activeProp.status}
                      </span>
                      <span className="text-xs text-ink-soft">v{activeProp.version || 1}</span>
                    </div>
                    <p className="mt-1 text-xs text-ink-soft">
                      Proposal ID: <code>{activeProp.id}</code> · Ref: <code>{activeProp.reference_id}</code>
                    </p>
                  </div>

                  {/* Owner Action Controls */}
                  <div className="flex flex-wrap items-center gap-2">
                    {(activeProp.status === 'draft' || activeProp.status === 'needs_review') && (
                      <>
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => runFarmerAction(() => refreshProposal(activeProp.id, appMode), 'Proposal baseline refreshed.')}
                          className="inline-flex items-center gap-1 rounded-xl border border-border bg-surface px-3 py-1.5 text-xs font-semibold text-ink hover:border-agri"
                        >
                          <RefreshCw className="h-3.5 w-3.5" /> Refresh Baseline
                        </button>
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => runFarmerAction(() => submitProposal(activeProp.id, 'Submitted for governance review.', appMode), 'Proposal submitted for review.')}
                          className="inline-flex items-center gap-1 rounded-xl bg-sky-600 px-3 py-1.5 text-xs font-bold text-white"
                        >
                          <Send className="h-3.5 w-3.5" /> Submit
                        </button>
                      </>
                    )}
                    {activeProp.status === 'approved' && (
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => runFarmerAction(() => applyProposal(activeProp.id, { confirmed: true, mode: appMode }), 'Approved proposal safely applied to farm records.')}
                        className="inline-flex items-center gap-1 rounded-xl bg-gradient-to-r from-forest to-emerald px-3.5 py-1.5 text-xs font-bold text-white shadow-xs"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Confirm &amp; Apply
                      </button>
                    )}
                    {['draft', 'pending', 'needs_review', 'approved'].includes(activeProp.status) && (
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => runFarmerAction(() => cancelProposal(activeProp.id, 'Cancelled by farmer owner.', appMode), 'Proposal cancelled.')}
                        className="inline-flex items-center gap-1 rounded-xl border border-danger/35 bg-danger/10 px-3 py-1.5 text-xs font-semibold text-danger"
                      >
                        <XCircle className="h-3.5 w-3.5" /> Cancel
                      </button>
                    )}
                  </div>
                </div>

                {activeProp.decision_reason && (
                  <div className="rounded-xl border border-border bg-surface p-3 text-xs">
                    <p className="font-bold text-ink">
                      Reviewer Decision ({activeProp.reviewer_id || 'admin'})
                    </p>
                    <p className="mt-0.5 text-ink-soft">{activeProp.decision_reason}</p>
                  </div>
                )}

                {activeProp.failure_reason && (
                  <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3 text-xs text-amber-800 dark:text-amber-300">
                    <p className="font-bold">Revalidation Notice</p>
                    <p className="mt-0.5">{activeProp.failure_reason}</p>
                  </div>
                )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="rounded-xl border border-border bg-surface p-3">
                    <p className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">Original Baseline</p>
                    <pre className="mt-1.5 max-h-40 overflow-auto text-[11px] text-ink whitespace-pre-wrap">
                      {JSON.stringify(activeProp.original_state, null, 2)}
                    </pre>
                  </div>
                  <div className="rounded-xl border border-border bg-surface p-3">
                    <p className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">Proposed Changes &amp; Impact</p>
                    <p className="mt-1 text-xs font-semibold text-agri">{activeProp.impact_summary?.headline}</p>
                    <pre className="mt-1 max-h-36 overflow-auto text-[11px] text-ink whitespace-pre-wrap">
                      {JSON.stringify(activeProp.proposed_changes, null, 2)}
                    </pre>
                  </div>
                </div>

                {/* Version & Audit History Timeline */}
                <div>
                  <p className="text-xs font-bold uppercase tracking-wider text-ink-soft flex items-center gap-1.5 mb-2">
                    <FileClock className="h-3.5 w-3.5 text-agri" />
                    Version &amp; Append-Only Audit Timeline {detailLoading ? '(loading...)' : ''}
                  </p>
                  {activeTrail.length === 0 ? (
                    <p className="text-xs text-ink-soft">No audit events recorded for this proposal yet.</p>
                  ) : (
                    <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                      {activeTrail.map((evt) => (
                        <div key={evt.id} className="flex items-start justify-between gap-2 rounded-xl border border-border bg-surface p-2.5 text-xs">
                          <div>
                            <p className="font-semibold text-ink">
                              {evt.action} <span className="text-ink-soft">· v{evt.version}</span>
                            </p>
                            <p className="text-[11px] text-ink-soft">{evt.summary}</p>
                            <p className="mt-0.5 text-[10px] text-ink-soft">Actor: {evt.actor}</p>
                          </div>
                          <span className="shrink-0 inline-flex items-center gap-1 text-[10px] text-ink-soft">
                            <Clock className="h-3 w-3" /> {String(evt.timestamp || '').replace('T', ' ').slice(0, 19)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </GlassCard>
            ) : (
              <GlassCard className="p-6 text-center text-xs text-ink-soft">
                Select a proposal from the list to inspect baseline state, impact preview, and audit events.
              </GlassCard>
            )}

            {/* Global Recent Farm Audit Feed */}
            <GlassCard className="p-4">
              <h3 className="font-display text-sm font-bold text-ink mb-2">
                Recent Farm Proposal Audit Log (Append-Only · {auditEvents.length})
              </h3>
              {auditEvents.length === 0 ? (
                <p className="text-xs text-ink-soft">No proposal audit activity recorded yet.</p>
              ) : (
                <div className="space-y-1.5 max-h-48 overflow-y-auto">
                  {auditEvents.slice(0, 12).map((evt) => (
                    <div key={evt.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-2.5 py-1.5 text-[11px]">
                      <span className="font-semibold text-ink">
                        [{evt.proposal_type}] {evt.action} — <span className="font-normal text-ink-soft">{evt.summary}</span>
                      </span>
                      <span className="text-[10px] text-ink-soft">{evt.actor} · {String(evt.timestamp || '').slice(0, 10)}</span>
                    </div>
                  ))}
                </div>
              )}
            </GlassCard>
          </div>
        </div>
      )}
    </div>
  )
}
