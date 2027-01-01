import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Download,
  FileText,
  IndianRupee,
  Layers,
  Lock,
  Pencil,
  PlusCircle,
  Printer,
  RefreshCw,
  Scale,
  Trash2,
  TrendingUp,
  Wallet,
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import StatsCard from '../../components/shared/StatsCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { useToast } from '../../components/shared/Toast.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useAppMode } from '../../context/AppModeContext.jsx'
import { getFarmDashboardSummary } from '../../services/farmerService.js'
import { getHarvestRecords } from '../../services/harvestService.js'
import {
  deleteCropSale,
  downloadFinancialExport,
  downloadLifecycleExport,
  generateFarmReport,
  getBudgetVsActual,
  getCompleteLifecycleReport,
  getFinancialDashboard,
  getReports,
  getStructuredFinancialReport,
  recordCropSale,
  updateCropSale,
} from '../../services/reportService.js'

function fmtINR(val) {
  if (val == null || !Number.isFinite(Number(val))) return 'Incomplete'
  const num = Number(val)
  const formatted = Math.abs(num).toLocaleString('en-IN', { maximumFractionDigits: 2 })
  return num < 0 ? `-₹${formatted}` : `₹${formatted}`
}

const REPORT_TYPES = [
  { id: 'farm_financial', label: 'A. Farm Financial Report (Income, Expenses & Net P/L)' },
  { id: 'crop_performance', label: 'B. Crop Performance Report (Acreage, Yield, Sales & Profit)' },
  { id: 'harvest_and_sales', label: 'C. Harvest & Sales Report (Lots, Sold & Unsold Stock)' },
  { id: 'budget_vs_actual', label: 'D. Budget vs Actual Report (Original, Revised & Variance)' },
  { id: 'market_selling', label: 'E. Market Selling Report (Actual Rates & Historical Reference)' },
]

export default function ReportsPage() {
  const { user } = useAuth()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const { showToast } = useToast()

  const [activeTab, setActiveTab] = useState('overview')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  // Filters
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [cropFilter, setCropFilter] = useState('')

  // Data
  const [dashboard, setDashboard] = useState(null)
  const [budgetVsActual, setBudgetVsActual] = useState(null)
  const [allocations, setAllocations] = useState([])
  const [harvestRecords, setHarvestRecords] = useState([])
  const [snapshots, setSnapshots] = useState([])
  const [reportType, setReportType] = useState('farm_financial')
  const [structuredReport, setStructuredReport] = useState(null)
  const [lifecycleReport, setLifecycleReport] = useState(null)
  const [exporting, setExporting] = useState(false)

  // Sale Form State
  const [editingSaleId, setEditingSaleId] = useState(null)
  const [saleAllocId, setSaleAllocId] = useState('')
  const [saleHarvestId, setSaleHarvestId] = useState('')
  const [saleDate, setSaleDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [qtySold, setQtySold] = useState('')
  const [qtyUnit, setQtyUnit] = useState('quintal')
  const [sellingPrice, setSellingPrice] = useState('')
  const [priceUnit, setPriceUnit] = useState('quintal')
  const [buyerName, setBuyerName] = useState('')
  const [mandiName, setMandiName] = useState('')
  const [transportCost, setTransportCost] = useState('0')
  const [commissionCost, setCommissionCost] = useState('0')
  const [marketFeeCost, setMarketFeeCost] = useState('0')
  const [otherSellCost, setOtherSellCost] = useState('0')
  const [saleNotes, setSaleNotes] = useState('')
  const [saleConfirmed, setSaleConfirmed] = useState(false)
  const [savingSale, setSavingSale] = useState(false)

  const loadAll = useCallback(async (isInitial = false) => {
    if (isDailyUse) {
      setLoading(false)
      setRefreshing(false)
      return
    }
    if (isInitial) setLoading(true)
    else setRefreshing(true)
    setErrorMsg('')
    try {
      const filters = {
        startDate: startDate || null,
        endDate: endDate || null,
        crop: cropFilter || null,
      }
      const [dashRes, bvaRes, farmSumRes, harvRes, snapRes, repRes, lifeRes] = await Promise.allSettled([
        getFinancialDashboard(filters),
        getBudgetVsActual(filters),
        getFarmDashboardSummary(),
        getHarvestRecords(),
        getReports(),
        getStructuredFinancialReport({ reportType, ...filters }),
        getCompleteLifecycleReport({ mode: appMode, ...filters }),
      ])
      if (dashRes.status === 'fulfilled') setDashboard(dashRes.value)
      else setErrorMsg(dashRes.reason?.response?.data?.detail || 'Could not load farm financial ledger.')
      if (bvaRes.status === 'fulfilled') setBudgetVsActual(bvaRes.value)
      if (farmSumRes.status === 'fulfilled') {
        const allocs = farmSumRes.value?.allocations || []
        setAllocations(allocs)
        setSaleAllocId((prev) => prev || allocs[0]?.id || '')
      }
      if (harvRes.status === 'fulfilled') setHarvestRecords(harvRes.value?.records || [])
      if (snapRes.status === 'fulfilled') setSnapshots(snapRes.value || [])
      if (repRes.status === 'fulfilled') setStructuredReport(repRes.value)
      if (lifeRes.status === 'fulfilled') setLifecycleReport(lifeRes.value)
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [appMode, cropFilter, endDate, isDailyUse, reportType, startDate])

  useEffect(() => {
    if (user) {
      loadAll(true)
    } else {
      setLoading(false)
    }
  }, [user, loadAll])

  const matchingHarvests = useMemo(
    () => harvestRecords.filter((h) => !saleAllocId || h.allocation_id === saleAllocId),
    [harvestRecords, saleAllocId]
  )

  const resetSaleForm = () => {
    setEditingSaleId(null)
    setSaleHarvestId('')
    setQtySold('')
    setSellingPrice('')
    setBuyerName('')
    setMandiName('')
    setTransportCost('0')
    setCommissionCost('0')
    setMarketFeeCost('0')
    setOtherSellCost('0')
    setSaleNotes('')
    setSaleConfirmed(false)
  }

  const handleSaveSale = async (e) => {
    e.preventDefault()
    if (!saleAllocId) {
      showToast('Select a crop allocation before recording a sale.', 'error')
      return
    }
    if (!saleConfirmed) {
      showToast('Please tick confirmation before saving an actual crop sale.', 'error')
      return
    }
    setSavingSale(true)
    try {
      const payload = {
        allocation_id: saleAllocId,
        harvest_record_id: saleHarvestId || null,
        sale_date: saleDate,
        quantity_sold: Number(qtySold),
        quantity_unit: qtyUnit,
        actual_selling_price: Number(sellingPrice),
        selling_price_unit: priceUnit,
        buyer_or_market_name: buyerName,
        mandi_name: mandiName || buyerName,
        transport_expenses: Number(transportCost || 0),
        commission: Number(commissionCost || 0),
        market_fees: Number(marketFeeCost || 0),
        other_selling_expenses: Number(otherSellCost || 0),
        notes: saleNotes,
        confirmed: true,
      }
      if (editingSaleId) {
        await updateCropSale(editingSaleId, payload)
        showToast('Crop sale record updated.', 'success')
      } else {
        await recordCropSale(payload)
        showToast('Actual crop sale recorded.', 'success')
      }
      resetSaleForm()
      await loadAll(false)
    } catch (err) {
      const detail = err?.response?.data?.detail
      showToast((typeof detail === 'object' ? detail?.message : detail) || 'Could not save crop sale.', 'error')
    } finally {
      setSavingSale(false)
    }
  }

  const handleDeleteSale = async (saleId) => {
    try {
      await deleteCropSale(saleId, true)
      showToast('Sale record removed.', 'success')
      await loadAll(false)
    } catch (err) {
      const detail = err?.response?.data?.detail
      showToast((typeof detail === 'object' ? detail?.message : detail) || 'Could not delete sale.', 'error')
    }
  }

  const handleExport = async (format) => {
    setExporting(true)
    try {
      await downloadFinancialExport({
        reportType,
        format,
        startDate: startDate || null,
        endDate: endDate || null,
        crop: cropFilter || null,
      })
      showToast(`Exported ${format.toUpperCase()} financial report.`, 'success')
    } catch {
      showToast(`Could not export ${format.toUpperCase()} report.`, 'error')
    } finally {
      setExporting(false)
    }
  }

  const handleSaveSnapshot = async () => {
    try {
      await generateFarmReport(`${cropFilter || 'Farm'} Financial Snapshot`)
      showToast('Saved snapshot to your farm report archive.', 'success')
      loadAll(false)
    } catch {
      showToast('Could not save report snapshot.', 'error')
    }
  }

  const handleLifecycleExport = async (format) => {
    setExporting(true)
    try {
      await downloadLifecycleExport({
        format,
        mode: appMode,
        startDate: startDate || null,
        endDate: endDate || null,
        crop: cropFilter || null,
      })
      showToast(`Downloaded Complete Farm Lifecycle ${format.toUpperCase()} report.`, 'success')
    } catch {
      showToast(`Could not export lifecycle ${format.toUpperCase()} report.`, 'error')
    } finally {
      setExporting(false)
    }
  }

  if (loading) return <PageLoader label="Loading Farm Financial & Sales Ledger…" />

  if (isDailyUse) {
    return (
      <div className="space-y-6 pb-16">
        <SectionHeader
          eyebrow="My Farm · Private Financial & Lifecycle Reports"
          title="Farm Reports, Sales & Lifecycle Analysis"
          description="Complete financial ledgers, crop-wise performance, and downloadable reports."
        />
        <GlassCard className="p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-amber-500/15 text-amber-700 dark:text-amber-300">
                <Lock className="h-5 w-5" />
              </div>
              <div>
                <h2 className="font-display text-base font-bold text-ink">Restricted in Daily Use Mode</h2>
                <p className="mt-1 text-sm text-ink-soft">
                  Daily Use mode never exposes your private farm financial ledgers, actual sales, harvest quantities, or downloadable PDF reports. Switch to My Farm mode to access your farm report.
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

  if (!user) {
    return (
      <GlassCard className="p-8 text-center text-sm text-ink-soft">
        Please log in to view your farm sales records, profit/loss analysis, and downloadable reports.
      </GlassCard>
    )
  }

  const ov = dashboard?.overview || {}
  const cropRows = dashboard?.crop_performance || []
  const salesRows = dashboard?.sales || []

  return (
    <div className="space-y-6 pb-16">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <SectionHeader
          eyebrow="Session 10 · Actual Cashflows & P/L"
          title="Farm Reports, Sales & Profit/Loss Analysis"
          description="Record actual crop sales, separate cultivation and selling expenses cleanly, track unsold harvest stock, and export verified PDF/CSV reports."
        />
        <button
          type="button"
          onClick={() => loadAll(false)}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 self-start rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3.5 py-2 text-xs font-semibold text-ink hover:border-emerald/40 hover:text-agri"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
          Refresh Ledger
        </button>
      </div>

      {/* Filters */}
      <GlassCard className="p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <div>
            <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">From Date</label>
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs text-ink"
            />
          </div>
          <div>
            <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">To Date</label>
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs text-ink"
            />
          </div>
          <div>
            <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">Filter by Crop</label>
            <input
              type="text"
              value={cropFilter}
              onChange={(e) => setCropFilter(e.target.value)}
              placeholder="e.g. Soybean"
              className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1.5 text-xs text-ink"
            />
          </div>
          <div className="flex items-end gap-2">
            <button
              type="button"
              onClick={() => { setStartDate(''); setEndDate(''); setCropFilter('') }}
              className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-3 py-1.5 text-xs font-semibold text-ink-soft hover:text-ink"
            >
              Clear Filters
            </button>
          </div>
        </div>
        {errorMsg && <p className="mt-2 text-xs text-danger">{errorMsg}</p>}
      </GlassCard>

      {/* Top Financial KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatsCard
          title="Actual Gross Sales"
          value={ov.total_gross_revenue != null ? fmtINR(ov.total_gross_revenue) : '₹0 (No sales)'}
          subtitle={`${ov.total_actual_sales_count || 0} recorded sale(s)`}
          icon={IndianRupee}
        />
        <StatsCard
          title="Farming + Selling Expenses"
          value={
            ov.total_farming_expenses != null
              ? fmtINR((ov.total_farming_expenses || 0) + (ov.total_selling_expenses || 0))
              : 'Incomplete'
          }
          subtitle={`Cultivation: ${fmtINR(ov.total_farming_expenses)} · Selling: ${fmtINR(ov.total_selling_expenses || 0)}`}
          icon={Wallet}
        />
        <StatsCard
          title="Actual Net Profit / Loss"
          value={ov.net_profit_loss != null ? fmtINR(ov.net_profit_loss) : 'Incomplete financial data'}
          subtitle={ov.profit_loss_label || 'Requires sales & logged expenses'}
          icon={TrendingUp}
        />
        <StatsCard
          title="Harvested / Sold / Unsold"
          value={`${ov.total_harvested_quintals ?? 0} / ${ov.total_sold_quintals ?? 0} qtl`}
          subtitle={`Unsold stock: ${ov.total_unsold_quintals != null ? `${ov.total_unsold_quintals} qtl` : 'No harvests'}`}
          icon={Layers}
        />
      </div>

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: 'overview', label: 'A. Overview & Completeness', icon: BarChart3 },
          { id: 'sales', label: 'B. Record Crop Sale', icon: PlusCircle },
          { id: 'profitability', label: 'C. Crop Profitability', icon: Scale },
          { id: 'budget', label: 'D. Budget vs Actual', icon: Wallet },
          { id: 'reports', label: 'E. Reports & Exports', icon: FileText },
          { id: 'lifecycle', label: 'F. Complete Farm Lifecycle', icon: Layers },
        ].map((tab) => {
          const Icon = tab.icon
          const active = activeTab === tab.id
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold transition ${
                active
                  ? 'bg-gradient-to-r from-forest to-emerald text-white shadow-sm'
                  : 'border border-[var(--app-border)] bg-[var(--app-surface)] text-ink-soft hover:text-ink'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
            </button>
          )
        })}
      </div>

      {/* Tab A: Overview & Missing Disclosures */}
      {activeTab === 'overview' && (
        <GlassCard className="space-y-4 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-base font-bold text-ink">Financial Completeness &amp; Distinction</h2>
              <p className="text-xs text-ink-soft">{ov.estimates_disclaimer}</p>
            </div>
            <span
              className={`rounded-full px-3 py-1 text-xs font-bold ${
                ov.profit_loss_status === 'final'
                  ? 'bg-emerald/15 text-agri'
                  : ov.profit_loss_status === 'provisional'
                    ? 'bg-amber-100 text-amber-800'
                    : 'bg-slate-100 text-slate-700'
              }`}
            >
              {ov.profit_loss_label}
            </span>
          </div>

          {dashboard?.missing_financial_items?.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950">
              <p className="flex items-center gap-1.5 font-bold">
                <AlertTriangle className="h-4 w-4 text-amber-700" />
                Unrecorded / Incomplete Financial Records ({dashboard.missing_financial_items.length})
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {dashboard.missing_financial_items.map((m, idx) => (
                  <li key={idx}>{m}</li>
                ))}
              </ul>
            </div>
          )}

          {ov.expected_production_estimate_quintals != null && (
            <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]/60 p-3 text-xs text-ink-soft">
              Expected Seasonal Harvest Estimate (Session 7):{' '}
              <strong className="text-ink">{ov.expected_production_estimate_quintals} qtl</strong> ·{' '}
              Actual Harvested Quantity: <strong className="text-agri">{ov.total_harvested_quintals ?? 0} qtl</strong>
            </div>
          )}
        </GlassCard>
      )}

      {/* Tab B: Record & Manage Actual Crop Sales */}
      {activeTab === 'sales' && (
        <div className="space-y-4">
          <GlassCard className="p-5">
            <h2 className="font-display text-base font-bold text-ink">
              {editingSaleId ? 'Correct Crop Sale Record' : 'Record Actual Crop Sale'}
            </h2>
            <p className="mt-1 text-xs text-ink-soft">
              Actual quantities cannot exceed unsold harvested stock. Selling expenses remain separate from cultivation costs.
            </p>

            <form onSubmit={handleSaveSale} className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Crop Allocation</label>
                <select
                  value={saleAllocId}
                  onChange={(e) => { setSaleAllocId(e.target.value); setSaleHarvestId('') }}
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                >
                  <option value="">Select crop allocation…</option>
                  {allocations.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.cropName}{a.plotName ? ` · ${a.plotName}` : ''} ({a.allocatedAcres} ac)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Linked Harvest Lot (Recommended)</label>
                <select
                  value={saleHarvestId}
                  onChange={(e) => setSaleHarvestId(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                >
                  <option value="">Allocation-wide / Manual</option>
                  {matchingHarvests.map((h) => (
                    <option key={h.id} value={h.id}>
                      Round #{h.round_number} ({h.harvest_date}) · {h.actual_quantity} {h.quantity_unit}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Sale Date</label>
                <input
                  type="date"
                  required
                  value={saleDate}
                  onChange={(e) => setSaleDate(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Quantity Sold</label>
                <div className="mt-1 flex gap-2">
                  <input
                    type="number"
                    required
                    min="0.01"
                    step="0.01"
                    value={qtySold}
                    onChange={(e) => setQtySold(e.target.value)}
                    placeholder="e.g. 15"
                    className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                  />
                  <select
                    value={qtyUnit}
                    onChange={(e) => setQtyUnit(e.target.value)}
                    className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-2 text-xs text-ink"
                  >
                    <option value="quintal">Quintals</option>
                    <option value="kg">kg</option>
                    <option value="tonne">Tonnes</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Actual Selling Price (₹)</label>
                <div className="mt-1 flex gap-2">
                  <input
                    type="number"
                    required
                    min="0.01"
                    step="0.01"
                    value={sellingPrice}
                    onChange={(e) => setSellingPrice(e.target.value)}
                    placeholder="e.g. 5100"
                    className="w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                  />
                  <select
                    value={priceUnit}
                    onChange={(e) => setPriceUnit(e.target.value)}
                    className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-2 text-xs text-ink"
                  >
                    <option value="quintal">/ Quintal</option>
                    <option value="kg">/ kg</option>
                    <option value="tonne">/ Tonne</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Buyer / Mandi Name</label>
                <input
                  type="text"
                  required
                  value={buyerName}
                  onChange={(e) => setBuyerName(e.target.value)}
                  placeholder="e.g. Lasalgaon APMC Trader"
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Transport Expense (₹)</label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={transportCost}
                  onChange={(e) => setTransportCost(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Commission (₹)</label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={commissionCost}
                  onChange={(e) => setCommissionCost(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
              </div>

              <div>
                <label className="text-[11px] font-bold uppercase text-ink-soft">Market Fees &amp; Other (₹)</label>
                <div className="mt-1 grid grid-cols-2 gap-2">
                  <input
                    type="number"
                    min="0"
                    step="1"
                    value={marketFeeCost}
                    onChange={(e) => setMarketFeeCost(e.target.value)}
                    placeholder="Fees ₹"
                    className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-2 text-xs text-ink"
                  />
                  <input
                    type="number"
                    min="0"
                    step="1"
                    value={otherSellCost}
                    onChange={(e) => setOtherSellCost(e.target.value)}
                    placeholder="Other ₹"
                    className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-2 text-xs text-ink"
                  />
                </div>
              </div>

              <div className="sm:col-span-2 lg:col-span-3 flex flex-col gap-3 pt-2">
                <input
                  type="text"
                  value={saleNotes}
                  onChange={(e) => setSaleNotes(e.target.value)}
                  placeholder="Optional transaction notes (lot moisture, buyer receipt #)"
                  className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink"
                />
                <label className="flex items-center gap-2 text-xs text-ink">
                  <input
                    type="checkbox"
                    checked={saleConfirmed}
                    onChange={(e) => setSaleConfirmed(e.target.checked)}
                    className="h-4 w-4 rounded accent-emerald-600"
                  />
                  <span>I confirm this is a real crop sale transaction with verified quantity, rate, and selling costs.</span>
                </label>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="submit"
                    disabled={savingSale}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-forest to-emerald px-5 py-2 text-xs font-bold text-white shadow-sm disabled:opacity-60"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    {savingSale ? 'Saving…' : editingSaleId ? 'Confirm Sale Correction' : 'Confirm & Record Sale'}
                  </button>
                  {editingSaleId && (
                    <button
                      type="button"
                      onClick={resetSaleForm}
                      className="rounded-xl border border-[var(--app-border)] px-4 py-2 text-xs font-semibold text-ink-soft"
                    >
                      Cancel Edit
                    </button>
                  )}
                </div>
              </div>
            </form>
          </GlassCard>

          <GlassCard className="p-5">
            <h3 className="font-display text-sm font-bold text-ink">Recorded Crop Sales ({salesRows.length})</h3>
            {salesRows.length === 0 ? (
              <p className="mt-3 text-xs text-ink-soft">No actual crop sales recorded yet.</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[760px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--app-border)] text-[11px] uppercase text-ink-soft">
                      <th className="py-2 pr-3">Date</th>
                      <th className="py-2 pr-3">Crop / Plot</th>
                      <th className="py-2 pr-3">Buyer / Mandi</th>
                      <th className="py-2 pr-3 text-right">Sold</th>
                      <th className="py-2 pr-3 text-right">Rate</th>
                      <th className="py-2 pr-3 text-right">Gross</th>
                      <th className="py-2 pr-3 text-right">Sell Exp</th>
                      <th className="py-2 pr-3 text-right">Net Realized</th>
                      <th className="py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--app-border)]">
                    {salesRows.map((s) => (
                      <tr key={s.id}>
                        <td className="py-2.5 pr-3 font-medium text-ink">{s.sale_date}</td>
                        <td className="py-2.5 pr-3">
                          <p className="font-bold text-ink">{s.crop_name}</p>
                          <p className="text-[11px] text-ink-soft">{s.plot_name || 'Plot'}</p>
                        </td>
                        <td className="py-2.5 pr-3 text-ink-soft">{s.mandi_name || s.buyer_or_market_name}</td>
                        <td className="py-2.5 pr-3 text-right">{s.quantity_sold} {s.quantity_unit}</td>
                        <td className="py-2.5 pr-3 text-right">{fmtINR(s.actual_selling_price)}/{s.selling_price_unit}</td>
                        <td className="py-2.5 pr-3 text-right font-semibold text-ink">{fmtINR(s.total_sale_amount)}</td>
                        <td className="py-2.5 pr-3 text-right text-ink-soft">{fmtINR(s.total_selling_expenses)}</td>
                        <td className="py-2.5 pr-3 text-right font-bold text-agri">{fmtINR(s.net_sale_realization)}</td>
                        <td className="py-2.5 text-right">
                          <div className="inline-flex gap-1">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingSaleId(s.id)
                                setSaleAllocId(s.allocation_id)
                                setSaleHarvestId(s.harvest_record_id || '')
                                setSaleDate(s.sale_date)
                                setQtySold(String(s.quantity_sold))
                                setQtyUnit(s.quantity_unit)
                                setSellingPrice(String(s.actual_selling_price))
                                setPriceUnit(s.selling_price_unit)
                                setBuyerName(s.buyer_or_market_name)
                                setMandiName(s.mandi_name || '')
                                setTransportCost(String(s.transport_expenses || 0))
                                setCommissionCost(String(s.commission || 0))
                                setMarketFeeCost(String(s.market_fees || 0))
                                setOtherSellCost(String(s.other_selling_expenses || 0))
                                setSaleNotes(s.notes || '')
                                setSaleConfirmed(false)
                              }}
                              aria-label="Edit sale"
                              className="rounded p-1 text-ink-soft hover:text-agri"
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteSale(s.id)}
                              aria-label="Delete sale"
                              className="rounded p-1 text-ink-soft hover:text-danger"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </GlassCard>
        </div>
      )}

      {/* Tab C: Crop-Wise & Plot-Wise Profitability */}
      {activeTab === 'profitability' && (
        <GlassCard className="p-5">
          <h2 className="font-display text-base font-bold text-ink">Crop-Wise &amp; Plot-Wise Profitability</h2>
          <p className="mt-1 text-xs text-ink-soft">
            Actual Net P/L is calculated only when actual sales AND actual farming expenses exist. Budget estimates are shown separately.
          </p>
          {cropRows.length === 0 ? (
            <p className="mt-4 text-xs text-ink-soft">No crop allocations match your filter.</p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[840px] text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--app-border)] text-[11px] uppercase text-ink-soft">
                    <th className="py-2 pr-3">Crop / Plot</th>
                    <th className="py-2 pr-3 text-right">Acres</th>
                    <th className="py-2 pr-3 text-right">Harvest / Sold / Unsold</th>
                    <th className="py-2 pr-3 text-right">Gross Sales</th>
                    <th className="py-2 pr-3 text-right">Farm Exp</th>
                    <th className="py-2 pr-3 text-right">Sell Exp</th>
                    <th className="py-2 pr-3 text-right">Actual Net P/L</th>
                    <th className="py-2 pr-3 text-right">Profit / Acre</th>
                    <th className="py-2">Est. Profit Ref</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--app-border)]">
                  {cropRows.map((cp) => (
                    <tr key={cp.allocation_id}>
                      <td className="py-2.5 pr-3">
                        <p className="font-bold text-ink">{cp.crop_name}</p>
                        <p className="text-[11px] text-ink-soft">{cp.plot_name || 'Unassigned plot'}</p>
                      </td>
                      <td className="py-2.5 pr-3 text-right">{cp.cultivated_acres}</td>
                      <td className="py-2.5 pr-3 text-right">
                        {cp.actual_harvested_quintals ?? '—'} / {cp.quantity_sold_quintals} / {cp.remaining_unsold_quintals ?? '—'} qtl
                      </td>
                      <td className="py-2.5 pr-3 text-right">{fmtINR(cp.gross_sales)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmtINR(cp.farming_expenses)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmtINR(cp.selling_expenses)}</td>
                      <td className={`py-2.5 pr-3 text-right font-bold ${(cp.net_profit_loss || 0) < 0 ? 'text-danger' : 'text-agri'}`}>
                        {cp.net_profit_loss != null ? fmtINR(cp.net_profit_loss) : 'Incomplete'}
                      </td>
                      <td className="py-2.5 pr-3 text-right">
                        {cp.profit_per_acre != null ? fmtINR(cp.profit_per_acre) : '—'}
                      </td>
                      <td className="py-2.5 text-[11px] text-ink-soft">
                        {cp.estimated_reference?.available ? `${fmtINR(cp.estimated_reference.estimated_profit)} (est.)` : 'Unavailable'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </GlassCard>
      )}

      {/* Tab D: Budget vs Actual */}
      {activeTab === 'budget' && (
        <GlassCard className="p-5">
          <h2 className="font-display text-base font-bold text-ink">Budget vs Actual Cultivation Spend</h2>
          {!budgetVsActual?.available ? (
            <p className="mt-3 text-xs text-ink-soft">{budgetVsActual?.message || 'No saved budget plan available yet.'}</p>
          ) : (
            <div className="mt-4 space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 text-xs">
                <div className="rounded-xl border border-[var(--app-border)] p-3">
                  <p className="text-ink-soft">Original Budget (v{budgetVsActual.original_budget?.version})</p>
                  <p className="mt-1 text-base font-bold text-ink">{fmtINR(budgetVsActual.original_budget?.total_planned_investment)}</p>
                </div>
                <div className="rounded-xl border border-[var(--app-border)] p-3">
                  <p className="text-ink-soft">Latest Revised Budget (v{budgetVsActual.latest_revised_budget?.version})</p>
                  <p className="mt-1 text-base font-bold text-ink">{fmtINR(budgetVsActual.latest_revised_budget?.total_planned_investment)}</p>
                </div>
                <div className="rounded-xl border border-[var(--app-border)] p-3">
                  <p className="text-ink-soft">Actual Cultivation Spend</p>
                  <p className="mt-1 text-base font-bold text-agri">{fmtINR(budgetVsActual.totals?.actual_farming_expenses)}</p>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--app-border)] text-[11px] uppercase text-ink-soft">
                      <th className="py-2 pr-3">Crop</th>
                      <th className="py-2 pr-3 text-right">Original Plan</th>
                      <th className="py-2 pr-3 text-right">Current Plan</th>
                      <th className="py-2 pr-3 text-right">Actual Logged</th>
                      <th className="py-2 pr-3 text-right">Variance</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--app-border)]">
                    {(budgetVsActual.crop_comparisons || []).map((row, i) => (
                      <tr key={`${row.crop_name}-${i}`}>
                        <td className="py-2.5 pr-3 font-bold text-ink">{row.crop_name}</td>
                        <td className="py-2.5 pr-3 text-right">{fmtINR(row.original_planned_budget)}</td>
                        <td className="py-2.5 pr-3 text-right">{fmtINR(row.current_planned_budget)}</td>
                        <td className="py-2.5 pr-3 text-right font-semibold text-agri">{fmtINR(row.actual_recorded_expenses)}</td>
                        <td className="py-2.5 pr-3 text-right">{row.variance_amount != null ? fmtINR(row.variance_amount) : 'Incomplete'}</td>
                        <td className="py-2.5 text-[11px] text-ink-soft">{row.variance_status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </GlassCard>
      )}

      {/* Tab E: Structured Reports & PDF/CSV Export */}
      {activeTab === 'reports' && (
        <div className="space-y-4">
          <GlassCard className="p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div className="flex-1">
                <label className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">Report Type</label>
                <select
                  value={reportType}
                  onChange={(e) => setReportType(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs font-semibold text-ink"
                >
                  {REPORT_TYPES.map((rt) => (
                    <option key={rt.id} value={rt.id}>{rt.label}</option>
                  ))}
                </select>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={exporting}
                  onClick={() => handleExport('pdf')}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-forest to-emerald px-4 py-2 text-xs font-bold text-white shadow-sm disabled:opacity-60"
                >
                  <Download className="h-3.5 w-3.5" /> Export PDF
                </button>
                <button
                  type="button"
                  disabled={exporting}
                  onClick={() => handleExport('csv')}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-emerald/35 bg-emerald/10 px-4 py-2 text-xs font-bold text-agri"
                >
                  <Download className="h-3.5 w-3.5" /> Export CSV
                </button>
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] px-3.5 py-2 text-xs font-semibold text-ink"
                >
                  <Printer className="h-3.5 w-3.5" /> Print
                </button>
                <button
                  type="button"
                  onClick={handleSaveSnapshot}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] px-3.5 py-2 text-xs font-semibold text-ink"
                >
                  Save Snapshot
                </button>
              </div>
            </div>

            {structuredReport && (
              <div className="mt-5 space-y-3 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]/50 p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] pb-2">
                  <p className="font-bold text-ink">{structuredReport.title}</p>
                  <span className="text-[11px] text-ink-soft">
                    Period: {structuredReport.reporting_period?.start_date} to {structuredReport.reporting_period?.end_date} · Currency: INR
                  </span>
                </div>
                {structuredReport.provenance_notes?.map((n, i) => (
                  <p key={i} className="text-[11px] text-ink-soft">• {n}</p>
                ))}
                {snapshots.length > 0 && (
                  <p className="pt-1 text-[11px] font-semibold text-agri">
                    Saved archive snapshots on file: {snapshots.length}
                  </p>
                )}
              </div>
            )}
          </GlassCard>
        </div>
      )}
      {/* Tab F: Session 14 Complete Farm Lifecycle Report */}
      {activeTab === 'lifecycle' && (
        <div className="space-y-4">
          <GlassCard className="p-5 space-y-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="font-display text-base font-bold text-ink">
                  Complete Farm Lifecycle Operational &amp; Financial Report
                </h2>
                <p className="text-xs text-ink-soft">
                  Strict cashflow separation: estimated budgets &amp; potential unsold harvest benchmarks are never counted as realized profit.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={exporting}
                  onClick={() => handleLifecycleExport('pdf')}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-forest to-emerald px-4 py-2 text-xs font-bold text-white shadow-sm disabled:opacity-60"
                >
                  <Download className="h-3.5 w-3.5" /> Download Lifecycle PDF
                </button>
                <button
                  type="button"
                  disabled={exporting}
                  onClick={() => handleLifecycleExport('csv')}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-emerald/35 bg-emerald/10 px-4 py-2 text-xs font-bold text-agri disabled:opacity-60"
                >
                  <Download className="h-3.5 w-3.5" /> Download Lifecycle CSV
                </button>
              </div>
            </div>

            {lifecycleReport ? (
              <div className="space-y-5">
                {/* Completeness Bar */}
                <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)]/50 p-3.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-ink">
                      Lifecycle Data Completeness: {lifecycleReport.data_completeness?.sections_populated ?? 0} / {lifecycleReport.data_completeness?.total_sections ?? 24} sections ({lifecycleReport.data_completeness?.completeness_pct ?? 0}%)
                    </span>
                    <span className="text-ink-soft">
                      Planners: {lifecycleReport.seasonal_plans_summary?.planners_count ?? 0} · Disease Scans: {lifecycleReport.disease_history?.total_records ?? 0} · Governance Audits: {lifecycleReport.governance_and_audit?.audit_events_count ?? 0}
                    </span>
                  </div>
                  <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[var(--app-surface)]">
                    <div
                      className="h-full bg-gradient-to-r from-forest to-emerald"
                      style={{ width: `${Math.min(100, lifecycleReport.data_completeness?.completeness_pct || 0)}%` }}
                    />
                  </div>
                  {lifecycleReport.data_completeness?.unavailable_sections?.length > 0 && (
                    <p className="mt-2 text-[11px] text-ink-soft">
                      Unavailable sections: {lifecycleReport.data_completeness.unavailable_sections.slice(0, 8).join(', ')}
                    </p>
                  )}
                </div>

                {/* Whole-Farm Estimate vs Realized Separation */}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                  <div className="rounded-xl border border-[var(--app-border)] p-3">
                    <p className="text-ink-soft">Estimated Budget (Plan)</p>
                    <p className="mt-1 text-base font-bold text-ink">
                      {fmtINR(lifecycleReport.whole_farm_financial_summary?.estimated_budget)}
                    </p>
                    <p className="text-[10px] text-ink-soft">Non-realized plan estimate</p>
                  </div>
                  <div className="rounded-xl border border-amber-400/40 bg-amber-500/8 p-3">
                    <p className="text-amber-800 dark:text-amber-300 font-semibold">Potential Unsold Benchmark Value</p>
                    <p className="mt-1 text-base font-bold text-ink">
                      {lifecycleReport.whole_farm_financial_summary?.potential_value_of_unsold_harvest != null
                        ? fmtINR(lifecycleReport.whole_farm_financial_summary.potential_value_of_unsold_harvest)
                        : 'N/A'}
                    </p>
                    <p className="text-[10px] text-ink-soft">Not realized sales revenue</p>
                  </div>
                  <div className="rounded-xl border border-[var(--app-border)] p-3">
                    <p className="text-ink-soft">Actual Realized Revenue / Expenses</p>
                    <p className="mt-1 text-base font-bold text-agri">
                      {fmtINR(lifecycleReport.whole_farm_financial_summary?.actual_realized_revenue)}
                    </p>
                    <p className="text-[10px] text-ink-soft">
                      Realized Outflow: {fmtINR(lifecycleReport.whole_farm_financial_summary?.realized_expenses)}
                    </p>
                  </div>
                  <div className="rounded-xl border border-emerald/35 bg-emerald/8 p-3">
                    <p className="font-semibold text-agri">Realized Net Cash Position</p>
                    <p className="mt-1 text-base font-bold text-ink">
                      {lifecycleReport.whole_farm_financial_summary?.realized_net_cash_position != null
                        ? fmtINR(lifecycleReport.whole_farm_financial_summary.realized_net_cash_position)
                        : 'Incomplete financial data'}
                    </p>
                    <p className="text-[10px] text-ink-soft">
                      {lifecycleReport.whole_farm_financial_summary?.realized_net_cash_label}
                    </p>
                  </div>
                </div>

                {/* Independent Crop-Wise Lifecycles */}
                <div className="space-y-2.5">
                  <h3 className="font-display text-sm font-bold text-ink">
                    Crop-Wise Independent Lifecycle Breakdown ({lifecycleReport.crop_lifecycles?.length ?? 0})
                  </h3>
                  {(lifecycleReport.crop_lifecycles || []).length === 0 ? (
                    <p className="text-xs text-ink-soft">No crop allocations recorded for the selected filters.</p>
                  ) : (
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      {lifecycleReport.crop_lifecycles.map((cp) => (
                        <div key={cp.allocation_id} className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3.5 text-xs space-y-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-bold text-ink">
                              {cp.crop_name}{cp.variety ? ` (${cp.variety})` : ''} · {cp.allocated_acres} ac
                            </span>
                            <span className="rounded-md border border-[var(--app-border)] px-2 py-0.5 text-[10px] font-semibold">
                              {cp.plot_name} · {cp.crop_status}
                            </span>
                          </div>
                          <p className="text-[11px] text-ink-soft">
                            Planted: {cp.planting_date || 'N/A'} · Expected Harvest: {cp.expected_harvest_date || 'N/A'} ({cp.expected_harvest_provenance})
                          </p>
                          <p className="text-[11px] text-ink-soft">
                            Tasks (Done/Pend/Skip/Rev): {cp.tasks_summary?.completed}/{cp.tasks_summary?.pending}/{cp.tasks_summary?.skipped}/{cp.tasks_summary?.needs_review} · Disease scans: {cp.disease_records_count}
                          </p>
                          <p className="text-[11px] text-ink">
                            Harvested: {cp.harvest_summary?.actual_harvested_quintals ?? 'N/A'} q · Sold: {cp.harvest_summary?.sold_quintals} q · Unsold: {cp.harvest_summary?.remaining_unsold_quintals ?? 'N/A'} q
                          </p>
                          <p className="text-[11px] font-semibold text-agri">
                            Actual Exp: {fmtINR(cp.financial_summary?.actual_farming_expenses)} · Sales: {fmtINR(cp.financial_summary?.actual_realized_revenue)} · Net Cash: {fmtINR(cp.financial_summary?.realized_net_cash_position)}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <p className="text-xs text-ink-soft">Lifecycle report unavailable right now. Click Refresh Ledger to retry.</p>
            )}
          </GlassCard>
        </div>
      )}
    </div>
  )
}
