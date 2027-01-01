import { AlertTriangle, CheckCircle2, Info, Layers, Scale, Wallet } from 'lucide-react'
import GlassCard from '../shared/GlassCard.jsx'

const rupees = (val) =>
  val == null || !Number.isFinite(Number(val))
    ? 'Unavailable'
    : `₹${Number(val).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`

const VARIANCE_BADGE = {
  within_budget: 'bg-emerald/15 text-agri border-emerald/30',
  under_budget: 'bg-emerald/15 text-agri border-emerald/30',
  exact: 'bg-sky-500/15 text-sky-700 border-sky-500/30 dark:text-sky-300',
  overspent: 'bg-danger/15 text-danger border-danger/30',
  over_budget: 'bg-danger/15 text-danger border-danger/30',
  unbudgeted_actuals: 'bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300',
  unbudgeted_spend: 'bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300',
  no_actuals: 'bg-black/5 text-ink-soft border-[var(--app-border)]',
  unavailable: 'bg-black/5 text-ink-soft border-[var(--app-border)]',
}

export default function BudgetVarianceDashboard({
  calculated,
  dashboardData,
  ledger = [],
  cropChangeNotices = [],
}) {
  const variance = dashboardData?.variance_summary || calculated?.variance_summary
  const cropBudgets = calculated?.crop_budgets || dashboardData?.calculated?.crop_budgets || []
  if (!variance && !ledger.length && !cropChangeNotices.length) return null

  const catRows = (variance?.category_variance || []).filter(
    (c) => c.estimated !== null || (c.actual != null && c.actual > 0)
  )

  return (
    <div className="space-y-6">
      {/* Crop Change Approval Notices (Session 4 -> Session 5 sync) */}
      {cropChangeNotices.length > 0 && (
        <GlassCard className="border border-amber-500/35 bg-amber-500/5 p-5">
          <div className="flex items-start gap-3">
            <AlertTriangle className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
            <div className="space-y-1.5 text-xs">
              <h3 className="font-display text-sm font-bold text-ink">
                Budget Review Notice — Approved Crop Change(s)
              </h3>
              <p className="text-ink-soft">
                Historical actual expenses for changed crops are preserved untouched and never transferred silently to another crop.
              </p>
              <ul className="space-y-1 pt-1">
                {cropChangeNotices.slice(0, 5).map((n, i) => (
                  <li key={`${n.proposal_id || i}`} className="text-ink">
                    • <strong>{n.from_crop}</strong> → <strong>{n.to_crop}</strong> ({n.proposed_acres} ac) · Approved{' '}
                    {n.approved_at ? new Date(n.approved_at).toLocaleDateString() : 'recently'}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </GlassCard>
      )}

      {variance && (
        <GlassCard className="p-5 sm:p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-3">
            <div>
              <h2 className="flex items-center gap-2 font-display text-base font-bold text-ink">
                <Scale className="h-4 w-4 text-agri" />
                Consolidated Budget vs. Actual Expense Variance
              </h2>
              <p className="mt-0.5 text-xs text-ink-soft">
                Remaining Budget = Estimated Budget − Actual Expenses (Decimal-verified, no fabricated costs).
              </p>
            </div>
            <span className={`rounded-full border px-3 py-1 text-[11px] font-bold uppercase ${VARIANCE_BADGE[variance.status] || VARIANCE_BADGE.no_actuals}`}>
              {variance.is_overspent
                ? `Overspent by ${rupees(variance.overspending_amount)}`
                : variance.status === 'within_budget'
                ? 'Within Budget'
                : variance.status?.replace(/_/g, ' ') || 'Tracked'}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5 text-xs">
            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5">
              <p className="text-[10px] font-bold uppercase text-ink-soft">Estimated Budget</p>
              <p className="mt-1 font-display text-base font-bold text-ink">{rupees(variance.estimated_farm_budget)}</p>
              <p className="mt-0.5 text-ink-soft">
                {variance.per_acre_estimated_cost != null ? `${rupees(variance.per_acre_estimated_cost)} / ac est.` : 'Cost incomplete'}
              </p>
            </div>

            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5">
              <p className="text-[10px] font-bold uppercase text-ink-soft">Actual Expenses Paid</p>
              <p className="mt-1 font-display text-base font-bold text-ink">{rupees(variance.actual_expenses_total)}</p>
              <p className="mt-0.5 text-ink-soft">
                {variance.per_acre_actual_cost != null ? `${rupees(variance.per_acre_actual_cost)} / ac actual` : '—'}
              </p>
            </div>

            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5">
              <p className="text-[10px] font-bold uppercase text-ink-soft">Remaining Budget</p>
              <p className={`mt-1 font-display text-base font-bold ${variance.is_overspent ? 'text-danger' : 'text-agri'}`}>
                {rupees(variance.remaining_budget)}
              </p>
              <p className="mt-0.5 text-ink-soft">
                {variance.utilization_pct != null ? `${variance.utilization_pct}% utilized` : 'Needs budget estimate'}
              </p>
            </div>

            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5">
              <p className="text-[10px] font-bold uppercase text-ink-soft">Surplus / Overspending</p>
              <p className={`mt-1 font-display text-base font-bold ${variance.is_overspent ? 'text-danger' : 'text-agri'}`}>
                {variance.is_overspent
                  ? `−${rupees(variance.overspending_amount)} over`
                  : variance.budget_surplus != null
                  ? `+${rupees(variance.budget_surplus)} surplus`
                  : 'Unavailable'}
              </p>
              <p className="mt-0.5 text-ink-soft">
                {variance.overspent_crops_count || 0} overspent crop(s)
              </p>
            </div>

            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5">
              <p className="text-[10px] font-bold uppercase text-ink-soft">vs. Available Cash</p>
              <p className={`mt-1 font-display text-base font-bold ${variance.planned_budget_shortage > 0 ? 'text-danger' : 'text-ink'}`}>
                {variance.planned_budget_shortage > 0
                  ? `Shortage ${rupees(variance.planned_budget_shortage)}`
                  : variance.planned_budget_surplus != null
                  ? `Surplus ${rupees(variance.planned_budget_surplus)}`
                  : 'Not set'}
              </p>
              <p className="mt-0.5 text-ink-soft">
                {variance.available_budget != null ? `Cap: ${rupees(variance.available_budget)}` : 'Enter cash cap above'}
              </p>
            </div>
          </div>

          {/* Crop-Wise Variance Table */}
          {cropBudgets.length > 0 && (
            <div className="space-y-2">
              <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-ink-soft">
                <Layers className="h-3.5 w-3.5 text-agri" /> Crop-Wise Budget vs. Actual Breakdown
              </h3>
              <div className="overflow-x-auto rounded-xl border border-[var(--app-border)]">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[var(--app-bg)] text-ink-soft">
                    <tr>
                      <th className="px-3 py-2 font-semibold">Crop</th>
                      <th className="px-3 py-2 font-semibold">Estimated</th>
                      <th className="px-3 py-2 font-semibold">Actual Spent</th>
                      <th className="px-3 py-2 font-semibold">Actual / ac</th>
                      <th className="px-3 py-2 font-semibold">Remaining</th>
                      <th className="px-3 py-2 font-semibold">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--app-border)]">
                    {cropBudgets.map((cb, idx) => {
                      const v = cb.variance || {}
                      return (
                        <tr key={`${cb.crop_name}-${idx}`}>
                          <td className="px-3 py-2 font-semibold text-ink">
                            {cb.crop_name} ({cb.acres} ac)
                            {cb.review_required && (
                              <span className="ml-2 rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-bold text-amber-700 dark:text-amber-300">
                                Review required
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2 text-ink-soft">{rupees(v.estimated_budget)}</td>
                          <td className="px-3 py-2 font-semibold text-ink">{rupees(v.actual_expenses)}</td>
                          <td className="px-3 py-2 text-ink-soft">{rupees(v.per_acre_actual_cost)}</td>
                          <td className={`px-3 py-2 font-bold ${v.is_overspent ? 'text-danger' : 'text-agri'}`}>
                            {rupees(v.remaining_budget)}
                          </td>
                          <td className="px-3 py-2">
                            <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${VARIANCE_BADGE[v.status] || VARIANCE_BADGE.no_actuals}`}>
                              {v.is_overspent ? `Over ${rupees(v.overspending_amount)}` : (v.status || 'ok').replace(/_/g, ' ')}
                            </span>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Category-Wise Variance */}
          {catRows.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-ink-soft">
                Category-Wise Variance
              </h3>
              <div className="overflow-x-auto rounded-xl border border-[var(--app-border)]">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[var(--app-bg)] text-ink-soft">
                    <tr>
                      <th className="px-3 py-2 font-semibold">Category</th>
                      <th className="px-3 py-2 font-semibold">Estimated</th>
                      <th className="px-3 py-2 font-semibold">Actual</th>
                      <th className="px-3 py-2 font-semibold">Remaining</th>
                      <th className="px-3 py-2 font-semibold">Variance</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--app-border)]">
                    {catRows.map((row) => (
                      <tr key={row.key}>
                        <td className="px-3 py-2 font-medium text-ink">{row.label}</td>
                        <td className="px-3 py-2 text-ink-soft">{row.estimated != null ? rupees(row.estimated) : 'Unbudgeted'}</td>
                        <td className="px-3 py-2 font-semibold text-ink">{rupees(row.actual)}</td>
                        <td className={`px-3 py-2 font-semibold ${row.is_overspent ? 'text-danger' : 'text-agri'}`}>
                          {row.remaining != null ? rupees(row.remaining) : '—'}
                        </td>
                        <td className="px-3 py-2">
                          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${VARIANCE_BADGE[row.status] || VARIANCE_BADGE.unavailable}`}>
                            {row.variance != null
                              ? `${row.variance > 0 ? '+' : ''}${rupees(row.variance)}`
                              : row.status.replace(/_/g, ' ')}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </GlassCard>
      )}

      {/* Recorded Actual Expense Ledger */}
      <GlassCard className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] pb-3">
          <h3 className="flex items-center gap-2 font-display text-base font-bold text-ink">
            <Wallet className="h-4 w-4 text-agri" />
            Recorded Actual Expense Ledger ({ledger.length})
          </h3>
          <span className="text-[11px] text-ink-soft flex items-center gap-1">
            <CheckCircle2 className="h-3.5 w-3.5 text-agri" />
            Historical expenses are never overwritten
          </span>
        </div>

        {ledger.length === 0 ? (
          <div className="mt-3 flex items-center gap-2 rounded-xl border border-dashed border-[var(--app-border)] p-4 text-xs text-ink-soft">
            <Info className="h-4 w-4 shrink-0" />
            <span>No actual expenses recorded yet. Save a budget plan first, then record actual payments below.</span>
          </div>
        ) : (
          <div className="mt-3 overflow-x-auto rounded-xl border border-[var(--app-border)]">
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--app-bg)] text-ink-soft">
                <tr>
                  <th className="px-3 py-2 font-semibold">Date</th>
                  <th className="px-3 py-2 font-semibold">Crop</th>
                  <th className="px-3 py-2 font-semibold">Category</th>
                  <th className="px-3 py-2 font-semibold">Qty / Unit</th>
                  <th className="px-3 py-2 font-semibold">Vendor</th>
                  <th className="px-3 py-2 font-semibold">Amount</th>
                  <th className="px-3 py-2 font-semibold">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--app-border)]">
                {ledger.map((item) => (
                  <tr key={item.id}>
                    <td className="px-3 py-2 text-ink-soft whitespace-nowrap">{item.paid_at || '—'}</td>
                    <td className="px-3 py-2 font-semibold text-ink">
                      {item.crop_name}
                      {item.archived && (
                        <span className="ml-1.5 rounded bg-black/10 px-1.5 py-0.5 text-[10px] text-ink-soft">
                          Historical
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-ink-soft">{item.category_label || item.category}</td>
                    <td className="px-3 py-2 text-ink-soft">
                      {item.quantity != null ? `${item.quantity}${item.unit ? ` ${item.unit}` : ''}` : '—'}
                    </td>
                    <td className="px-3 py-2 text-ink-soft">{item.vendor || '—'}</td>
                    <td className="px-3 py-2 font-bold text-ink whitespace-nowrap">{rupees(item.amount)}</td>
                    <td className="px-3 py-2 text-ink-soft">{item.notes || item.description || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </GlassCard>
    </div>
  )
}
