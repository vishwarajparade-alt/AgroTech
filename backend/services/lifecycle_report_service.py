"""AgroTech AI — Session 14 Complete Farm Lifecycle Financial & Operational Report Service.

Assembles an honest, audit-ready 24-section report across the farmer's entire lifecycle:
profile, land & plots, allocations, crop selection, growth stage, tasks, weather, diseases,
harvest planning & disposition, actual sales, budget revisions & actual expenses, mandi
intelligence, proposal governance & audit, independent crop-wise financial P/L, whole-farm
cashflow vs non-realized estimates, and explicit data-completeness disclosures.

Strict invariants:
- Uses Decimal arithmetic for all financial, acreage, and quantity sums.
- Never reports potential value of unsold harvest or estimated crop value as realized revenue.
- Never claims profit if actual sales or actual farming expenses are missing/incomplete.
- Keeps historical/replaced crop allocations separate from replacement crops.
- Excludes secrets, tokens, emails, mobile numbers, passwords, and raw GPS coordinates.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from services.disease_health_service import list_farmer_diagnosis_history
from services.farm_financial_report_service import (
    INCOMPLETE_FINANCIAL_MESSAGE,
    _collect_actual_farming_expenses,
    _escape_pdf_text,
    _filter_by_date_and_crop,
    _match_crop_farming_expenses,
    _reference_benchmark_price_quintal,
    _wrap_lines,
    build_budget_vs_actual_report,
    build_farm_financial_overview,
    extract_crop_sales,
)
from services.farmer_db import compute_land_summary, parse_acreage_decimal
from services.harvest_planner_service import build_harvest_dashboard_summary
from services.seasonal_planner_service import build_tasks_dashboard_summary

_TWO_DP = Decimal("0.01")


def _dec(val: Any, default: Optional[Decimal] = None) -> Optional[Decimal]:
    if val is None or isinstance(val, bool):
        return default
    try:
        d = Decimal(str(val))
        if not d.is_finite():
            return default
        return d
    except (InvalidOperation, ValueError, TypeError):
        return default


def _q2(val: Any) -> Decimal:
    d = val if isinstance(val, Decimal) else (_dec(val, Decimal("0.00")) or Decimal("0.00"))
    return d.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _to_float_q2(val: Optional[Decimal]) -> Optional[float]:
    return float(_q2(val)) if val is not None else None


def _indian_comma_format(amount: Decimal) -> str:
    q = _q2(abs(amount))
    int_part, dec_part = f"{q:.2f}".split(".")
    if len(int_part) <= 3:
        grouped = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last3
    sign = "-" if amount < 0 else ""
    return f"{sign}{grouped}.{dec_part}"


def format_indian_inr(val: Any, *, ascii_safe: bool = False, unavailable: str = "Incomplete") -> str:
    d = _dec(val)
    if d is None:
        return unavailable
    prefix = "Rs. " if ascii_safe else "₹"
    formatted = _indian_comma_format(abs(d))
    return f"-{prefix}{formatted}" if d < 0 else f"{prefix}{formatted}"


def _safe_str(val: Any, max_len: int = 240) -> str:
    return " ".join(str(val or "").split()).strip()[:max_len]


def _sum_budget_estimate_for_crop(farmer: Dict[str, Any], crop_name: str, allocation_id: str) -> Tuple[Optional[Decimal], Optional[Decimal]]:
    """Return `(estimated_budget_cost, estimated_crop_value)` strictly as planned non-realized numbers."""
    bp = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else {}
    calc = bp.get("calculated") if isinstance(bp.get("calculated"), dict) else {}
    crop_budgets = calc.get("crop_budgets") if isinstance(calc.get("crop_budgets"), list) else []
    target_cf = crop_name.strip().casefold()

    matched = next(
        (
            cb for cb in crop_budgets
            if isinstance(cb, dict) and (
                (allocation_id and str(cb.get("allocation_id") or "") == allocation_id)
                or str(cb.get("crop_name") or "").strip().casefold() == target_cf
            )
        ),
        None,
    )
    if not matched:
        return None, None
    est_cost = _dec(matched.get("total_investment"))
    exp_rev_obj = matched.get("expected_revenue")
    est_val = _dec(exp_rev_obj.get("total")) if isinstance(exp_rev_obj, dict) else None
    return est_cost, est_val


def build_complete_lifecycle_report(
    farmer: Dict[str, Any],
    *,
    user_email: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    allocation_id: Optional[str] = None,
    crop: Optional[str] = None,
    disease_history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Assemble the complete 24-section farm lifecycle operational & Decimal financial report."""
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # 1. Farmer & Farm Profile (strictly non-PII: no email, phone, password, raw coords)
    farmer_profile = {
        "farmer_name": _safe_str(farmer.get("name") or "Farmer", 120),
        "district": _safe_str(farmer.get("district"), 80),
        "state": _safe_str(farmer.get("state"), 80),
        "country": _safe_str(farmer.get("country") or "India", 60),
        "soil_type": _safe_str(farmer.get("soilType"), 80) or "Not recorded",
        "water_availability": _safe_str(farmer.get("waterAvailability") or farmer.get("waterSource"), 120) or "Not recorded",
        "irrigation_facilities": _safe_str(farmer.get("irrigationFacilities"), 120) or "Not recorded",
        "farming_experience": _safe_str(farmer.get("farmingExperience"), 80) or "Not recorded",
        "farming_type": _safe_str(farmer.get("farmingType"), 80) or "Not recorded",
        "season": _safe_str(farmer.get("season"), 60) or "Not recorded",
        "preferred_language": _safe_str(farmer.get("language") or "English", 40),
    }

    # 2. Land Ownership & Cultivable Acreage (Decimal)
    plots = [p for p in (farmer.get("plots") or []) if isinstance(p, dict)]
    allocations = [a for a in (farmer.get("allocations") or []) if isinstance(a, dict)]
    total_dec = parse_acreage_decimal(
        farmer.get("totalFarmAcres") if farmer.get("totalFarmAcres") is not None else farmer.get("farmArea"),
        allow_zero=True,
    )
    cult_dec = parse_acreage_decimal(farmer.get("cultivableAcres"), allow_zero=True)
    non_cult_dec = parse_acreage_decimal(farmer.get("nonCultivableAcres"), allow_zero=True)
    land_summary = compute_land_summary(
        total_dec,
        allocations,
        plots,
        cultivable_acres=cult_dec,
        non_cultivable_acres=non_cult_dec,
    )

    # 3. Plot-wise land details
    plot_details = [
        {
            "plot_id": p.get("id"),
            "plot_name": p.get("plotName") or p.get("name") or "Plot",
            "acres": _to_float_q2(_dec(p.get("acres"), Decimal("0.00"))),
            "soil_type": p.get("soilType") or farmer_profile["soil_type"],
            "water_source": p.get("waterSource") or p.get("waterAvailability") or farmer_profile["water_availability"],
        }
        for p in plots
    ]

    # Upstream summaries
    financial_overview = build_farm_financial_overview(
        farmer, start_date=start_date, end_date=end_date, allocation_id=allocation_id, crop=crop
    )
    bva_report = build_budget_vs_actual_report(farmer, start_date=start_date, end_date=end_date, crop=crop)
    d_hist = (
        disease_history
        if disease_history is not None
        else (
            list_farmer_diagnosis_history(
                user_id=str(farmer.get("id") or "") or None,
                user_email=user_email,
                limit=50,
            )
            if (user_email or farmer.get("id"))
            else []
        )
    )
    harvest_dash = build_harvest_dashboard_summary(farmer, disease_history=d_hist)

    sp_raw = farmer.get("seasonalPlan") if isinstance(farmer.get("seasonalPlan"), dict) else {}
    sp_planners = sp_raw.get("planners") if isinstance(sp_raw.get("planners"), dict) else {}
    sp_tasks = [t for t in (sp_raw.get("tasks") or []) if isinstance(t, dict)]
    tasks_summary = build_tasks_dashboard_summary(sp_planners, sp_tasks)

    all_sales = extract_crop_sales(farmer)
    h_raw = farmer.get("harvestData") if isinstance(farmer.get("harvestData"), dict) else {}
    all_harvest_recs = [h for h in (h_raw.get("records") or []) if isinstance(h, dict)]
    h_planners = h_raw.get("planners") if isinstance(h_raw.get("planners"), dict) else {}
    exp_index = _collect_actual_farming_expenses(farmer)

    # Filter allocations cleanly
    scoped_allocs = [
        a for a in allocations
        if (not allocation_id or a.get("id") == allocation_id)
        and (not crop or str(a.get("cropName") or "").strip().casefold() == crop.strip().casefold())
    ]

    # 4 & 22. Independent Crop-Wise Lifecycle & Decimal Financial Summaries
    crop_lifecycles: List[Dict[str, Any]] = []
    wf_est_budget = Decimal("0.00")
    wf_est_budget_any = False
    wf_est_value = Decimal("0.00")
    wf_est_value_any = False
    wf_potential_unsold = Decimal("0.00")
    wf_potential_unsold_any = False
    wf_realized_revenue = Decimal("0.00")
    wf_farming_exp = Decimal("0.00")
    wf_farming_exp_any = False
    wf_selling_exp = Decimal("0.00")
    wf_total_harvest_qtl = Decimal("0.00")
    wf_harvest_any = False
    wf_total_sold_qtl = Decimal("0.00")
    wf_total_storage_qtl = Decimal("0.00")
    wf_total_damaged_qtl = Decimal("0.00")
    wf_total_wastage_qtl = Decimal("0.00")
    wf_missing_financial_items: List[str] = []

    h_crop_cards = {
        str(hc.get("allocation_id") or ""): hc
        for hc in (harvest_dash.get("crop_planners") or [])
        if isinstance(hc, dict)
    }
    ov_crop_map = {
        str(cp.get("allocation_id") or ""): cp
        for cp in (financial_overview.get("crop_performance") or [])
        if isinstance(cp, dict)
    }

    for alloc in scoped_allocs:
        aid = str(alloc.get("id") or "")
        cname = str(alloc.get("cropName") or "Crop").strip()
        variety = str(alloc.get("variety") or "").strip() or None
        acres_d = _dec(alloc.get("allocatedAcres"), Decimal("0.00")) or Decimal("0.00")
        c_status = str(alloc.get("cropStatus") or "planned").lower()
        sow_date = alloc.get("plantingDate") or alloc.get("sowingDate") or None
        hc = h_crop_cards.get(aid, {})
        hp_meta = h_planners.get(aid, {}) if isinstance(h_planners.get(aid), dict) else {}
        ov_cp = ov_crop_map.get(aid, {})

        # Tasks scoped strictly to this allocation
        a_tasks = [t for t in sp_tasks if str(t.get("allocation_id") or "") == aid]
        t_counts = {
            "completed": sum(1 for t in a_tasks if t.get("status") == "completed"),
            "pending": sum(1 for t in a_tasks if t.get("status") in ("pending", "in_progress")),
            "skipped": sum(1 for t in a_tasks if t.get("status") == "skipped"),
            "needs_review": sum(1 for t in a_tasks if t.get("status") == "needs_review"),
        }

        # Diseases scoped to this allocation or crop
        a_diseases = [
            d for d in d_hist
            if isinstance(d, dict) and (
                str(d.get("allocation_id") or "") == aid
                or (not d.get("allocation_id") and str(d.get("crop") or "").strip().casefold() == cname.casefold())
            )
        ]

        # Harvests strictly matching this allocation_id (never mix replacement vs historical crops!)
        a_harvests = [
            h for h in all_harvest_recs
            if str(h.get("allocation_id") or "") == aid
            and _filter_by_date_and_crop(h.get("harvest_date"), h.get("crop_name"), aid, start_date=start_date, end_date=end_date, allocation_id=aid, crop=crop)
        ]
        a_harv_qtl = sum(((_dec(h.get("actual_quantity_quintals"), Decimal("0.00")) or Decimal("0.00")) for h in a_harvests), Decimal("0.00"))
        a_storage_qtl = sum(((_dec(h.get("storage_quantity"), Decimal("0.00")) or Decimal("0.00")) for h in a_harvests), Decimal("0.00"))
        a_dmg_qtl = sum(((_dec(h.get("damaged_quantity"), Decimal("0.00")) or Decimal("0.00")) for h in a_harvests), Decimal("0.00"))
        a_wst_qtl = sum(((_dec(h.get("wastage_quantity"), Decimal("0.00")) or Decimal("0.00")) for h in a_harvests), Decimal("0.00"))

        if a_harvests:
            wf_harvest_any = True
            wf_total_harvest_qtl += a_harv_qtl
            wf_total_storage_qtl += a_storage_qtl
            wf_total_damaged_qtl += a_dmg_qtl
            wf_total_wastage_qtl += a_wst_qtl

        # Sales strictly matching this allocation_id
        a_sales = [
            s for s in all_sales
            if str(s.get("allocation_id") or "") == aid
            and _filter_by_date_and_crop(s.get("sale_date"), s.get("crop_name"), aid, start_date=start_date, end_date=end_date, allocation_id=aid, crop=crop)
        ]
        a_sold_qtl = sum(((_dec(s.get("quantity_sold_quintals"), Decimal("0.00")) or Decimal("0.00")) for s in a_sales), Decimal("0.00"))
        a_gross_rev = sum(((_dec(s.get("total_sale_amount"), Decimal("0.00")) or Decimal("0.00")) for s in a_sales), Decimal("0.00"))
        a_sell_exp = sum(((_dec(s.get("total_selling_expenses"), Decimal("0.00")) or Decimal("0.00")) for s in a_sales), Decimal("0.00"))

        wf_total_sold_qtl += a_sold_qtl
        wf_realized_revenue += a_gross_rev
        wf_selling_exp += a_sell_exp

        unsold_qtl: Optional[Decimal] = max(Decimal("0.00"), a_harv_qtl - a_sold_qtl) if a_harvests else None

        # Farming expenses (only for active/matching allocations, never leak prior archived crop expenses)
        matched_exp_float, matched_exp_items = _match_crop_farming_expenses(alloc, exp_index)
        a_farm_exp: Optional[Decimal] = _dec(matched_exp_float) if matched_exp_float is not None else None
        if a_farm_exp is not None:
            wf_farming_exp += a_farm_exp
            wf_farming_exp_any = True

        # Estimated budget & estimated value (strictly estimates)
        est_budget_d, est_val_d = _sum_budget_estimate_for_crop(farmer, cname, aid)
        if est_budget_d is not None:
            wf_est_budget += est_budget_d
            wf_est_budget_any = True
        if est_val_d is not None:
            wf_est_value += est_val_d
            wf_est_value_any = True

        # Potential benchmark value of unsold harvest (NEVER reported as realized revenue)
        bench = _reference_benchmark_price_quintal(cname)
        bench_price_d = _dec(bench.get("price")) if bench else None
        pot_unsold_d: Optional[Decimal] = (
            _q2(unsold_qtl * bench_price_d)
            if (unsold_qtl is not None and unsold_qtl > Decimal("0.00") and bench_price_d is not None)
            else None
        )
        if pot_unsold_d is not None:
            wf_potential_unsold += pot_unsold_d
            wf_potential_unsold_any = True

        # Realized net cash position ONLY if genuine sales & genuine farming expenses exist
        realized_total_exp: Optional[Decimal] = (
            (a_farm_exp + a_sell_exp) if a_farm_exp is not None else (a_sell_exp if a_sales else None)
        )
        realized_net: Optional[Decimal] = None
        fin_completeness = "incomplete"
        if a_sales and a_farm_exp is not None:
            realized_net = _q2(a_gross_rev - (a_farm_exp + a_sell_exp))
            fin_completeness = "complete"
        elif a_sales:
            fin_completeness = "missing_farming_expenses"
            wf_missing_financial_items.append(f"{cname} ({aid}): actual sales recorded, but cultivation expenses are missing.")
        elif a_farm_exp is not None:
            fin_completeness = "no_sales_recorded"
            wf_missing_financial_items.append(f"{cname} ({aid}): cultivation expenses recorded, no actual crop sales recorded yet.")
        else:
            wf_missing_financial_items.append(f"{cname} ({aid}): neither actual farming expenses nor actual sales are recorded.")

        crop_lifecycles.append({
            "allocation_id": aid,
            "crop_name": cname,
            "variety": variety,
            "plot_id": alloc.get("plotId"),
            "plot_name": alloc.get("plotName") or ov_cp.get("plot_name") or "Unassigned",
            "allocated_acres": _to_float_q2(acres_d),
            "season": alloc.get("season") or farmer_profile["season"],
            "crop_status": c_status,
            "is_historical_allocation": c_status in ("completed", "harvested", "replaced", "archived"),
            "planting_date": sow_date,
            "expected_harvest_date": hc.get("expected_harvest_date") or hp_meta.get("expected_harvest_date") or alloc.get("expectedHarvestDate"),
            "expected_harvest_provenance": hc.get("expected_harvest_provenance") or ("farmer_entered" if alloc.get("expectedHarvestDate") else "unavailable"),
            "growth_stage": alloc.get("currentGrowthStage") or hc.get("readiness_status") or "Not recorded",
            "tasks_summary": t_counts,
            "disease_records_count": len(a_diseases),
            "disease_records": [
                {
                    "id": d.get("id"),
                    "disease": d.get("disease") or d.get("detected_disease"),
                    "severity": d.get("severity"),
                    "status": d.get("follow_up_status") or d.get("status") or "recorded",
                    "created_at": d.get("created_at"),
                }
                for d in a_diseases[:10]
            ],
            "harvest_summary": {
                "rounds_recorded": len(a_harvests),
                "actual_harvested_quintals": _to_float_q2(a_harv_qtl) if a_harvests else None,
                "storage_quintals": _to_float_q2(a_storage_qtl) if a_harvests else None,
                "damaged_quintals": _to_float_q2(a_dmg_qtl) if a_harvests else None,
                "wastage_quintals": _to_float_q2(a_wst_qtl) if a_harvests else None,
                "sold_quintals": _to_float_q2(a_sold_qtl),
                "remaining_unsold_quintals": _to_float_q2(unsold_qtl) if unsold_qtl is not None else None,
            },
            "financial_summary": {
                "estimated_budget": _to_float_q2(est_budget_d),
                "estimated_crop_value": _to_float_q2(est_val_d),
                "potential_unsold_value": _to_float_q2(pot_unsold_d),
                "potential_unsold_note": (
                    f"Non-realized benchmark estimate at Rs.{bench['price']}/qtl ({bench['mandi']})"
                    if pot_unsold_d is not None and bench else None
                ),
                "actual_farming_expenses": _to_float_q2(a_farm_exp),
                "actual_selling_expenses": _to_float_q2(a_sell_exp),
                "realized_expenses": _to_float_q2(realized_total_exp),
                "actual_realized_revenue": _to_float_q2(a_gross_rev) if a_sales else 0.0,
                "realized_net_cash_position": _to_float_q2(realized_net),
                "profit_claim_supported": fin_completeness == "complete",
                "completeness_status": fin_completeness,
                "expense_entries_count": len(matched_exp_items),
                "sales_count": len(a_sales),
            },
            "market_observations": {
                "historical_benchmark_per_quintal": float(bench["price"]) if bench else None,
                "historical_benchmark_mandi": bench["mandi"] if bench else None,
                "realized_sales": [
                    {
                        "sale_date": s.get("sale_date"),
                        "mandi_or_buyer": s.get("mandi_name") or s.get("buyer_or_market_name"),
                        "quantity_quintals": s.get("quantity_sold_quintals"),
                        "price_per_quintal": s.get("selling_price_per_quintal"),
                        "net_realization": s.get("net_sale_realization"),
                    }
                    for s in a_sales[:10]
                ],
            },
        })

    # Weather provenance from planners (never invented)
    weather_refs: List[Dict[str, Any]] = []
    for aid_key, p_obj in sp_planners.items():
        if not isinstance(p_obj, dict):
            continue
        wc = p_obj.get("weather_context") if isinstance(p_obj.get("weather_context"), dict) else {}
        if wc.get("status") == "available" and wc.get("source"):
            weather_refs.append({
                "allocation_id": aid_key,
                "crop_name": p_obj.get("crop_name"),
                "source": wc.get("source"),
                "fetched_at": wc.get("fetched_at"),
                "summary": wc.get("observed_current") or wc.get("forecast_advisory") or "Synced at planner schedule generation",
            })
        elif p_obj.get("weather_source"):
            weather_refs.append({
                "allocation_id": aid_key,
                "crop_name": p_obj.get("crop_name"),
                "source": p_obj.get("weather_source"),
                "fetched_at": p_obj.get("weather_fetched_at"),
                "summary": p_obj.get("weather_summary") or "Synced at planner schedule generation",
            })

    # Market watchlist & timing decisions
    watchlist = [w for w in (farmer.get("marketWatchlist") or []) if isinstance(w, dict)]
    market_decisions = [d for d in (farmer.get("marketDecisions") or []) if isinstance(d, dict)]

    # Budget revisions & categories
    bp = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else {}
    bp_calc = bp.get("calculated") if isinstance(bp.get("calculated"), dict) else {}
    var_sum = bp_calc.get("variance_summary") if isinstance(bp_calc.get("variance_summary"), dict) else {}
    cat_variance = var_sum.get("category_variance") if isinstance(var_sum.get("category_variance"), list) else []
    b_revs = [r for r in (farmer.get("budgetRevisions") or []) if isinstance(r, dict)]

    # Governance proposals & audit log (Session 4 + Session 13)
    u_props = [p for p in (farmer.get("unifiedProposals") or []) if isinstance(p, dict)]
    s4_props = [p for p in (farmer.get("cropChangeProposals") or []) if isinstance(p, dict)]
    p_audit = [e for e in (farmer.get("proposalAuditLog") or []) if isinstance(e, dict)]

    # Whole-farm Decimal Net Cash Position
    # Strict rule: Do not claim profit if actual sales are missing OR actual cultivation expenses are missing
    all_sales_count = len([s for s in all_sales if _filter_by_date_and_crop(s.get("sale_date"), s.get("crop_name"), s.get("allocation_id"), start_date=start_date, end_date=end_date, allocation_id=allocation_id, crop=crop)])
    wf_realized_expenses: Optional[Decimal] = (
        _q2(wf_farming_exp + wf_selling_exp) if wf_farming_exp_any else (_q2(wf_selling_exp) if all_sales_count > 0 else None)
    )
    profit_claim_allowed = bool(all_sales_count > 0 and wf_farming_exp_any)
    wf_realized_net: Optional[Decimal] = (
        _q2(wf_realized_revenue - (wf_farming_exp + wf_selling_exp))
        if profit_claim_allowed
        else None
    )
    net_cash_label = (
        ("Realized Net Surplus" if wf_realized_net >= Decimal("0.00") else "Realized Net Deficit")
        if wf_realized_net is not None
        else INCOMPLETE_FINANCIAL_MESSAGE
    )

    whole_farm_financial_summary = {
        "currency": "INR",
        "estimated_budget": _to_float_q2(wf_est_budget) if wf_est_budget_any else None,
        "estimated_crop_value": _to_float_q2(wf_est_value) if wf_est_value_any else None,
        "potential_value_of_unsold_harvest": _to_float_q2(wf_potential_unsold) if wf_potential_unsold_any else None,
        "actual_farming_expenses": _to_float_q2(wf_farming_exp) if wf_farming_exp_any else None,
        "actual_selling_expenses": _to_float_q2(wf_selling_exp) if all_sales_count > 0 else 0.0,
        "realized_expenses": _to_float_q2(wf_realized_expenses),
        "actual_realized_revenue": _to_float_q2(wf_realized_revenue) if all_sales_count > 0 else 0.0,
        "realized_net_cash_position": _to_float_q2(wf_realized_net),
        "realized_net_cash_label": net_cash_label,
        "profit_claim_allowed": profit_claim_allowed,
        "accounting_basis": "strict_cashflow_separation_decimal",
        "separation_note": (
            "Estimated budget, estimated crop value, and potential value of unsold harvest are non-realized projections and NEVER added into realized revenue or net cash position."
        ),
    }

    # 24. Data Completeness & Unavailable Tracking across all 24 sections
    rec_sel = farmer.get("activeCropRecommendation") if isinstance(farmer.get("activeCropRecommendation"), dict) else None
    section_status = {
        "1_farmer_profile": bool(farmer_profile["farmer_name"]),
        "2_land_ownership": land_summary.get("total_farm_acres") is not None,
        "3_plot_details": len(plot_details) > 0,
        "4_crop_allocations": len(scoped_allocs) > 0,
        "5_crop_selection_history": rec_sel is not None,
        "6_crop_lifecycle_stages": any(bool(c.get("growth_stage") and c["growth_stage"] != "Not recorded") for c in crop_lifecycles),
        "7_seasonal_plans": len(sp_planners) > 0,
        "8_farming_tasks": len(sp_tasks) > 0,
        "9_weather_observations": len(weather_refs) > 0,
        "10_disease_history": len(d_hist) > 0,
        "11_harvest_planning": len(h_planners) > 0 or any(bool(c.get("expected_harvest_date")) for c in crop_lifecycles),
        "12_actual_harvests": wf_harvest_any,
        "13_harvest_disposition": wf_harvest_any,
        "14_actual_crop_sales": all_sales_count > 0,
        "15_budget_estimates_and_revisions": bool(bp) or len(b_revs) > 0,
        "16_actual_expenses": wf_farming_exp_any,
        "17_estimated_vs_actual_cost": bool(bva_report.get("available")),
        "18_mandi_prices_and_observations": len(watchlist) > 0 or all_sales_count > 0,
        "19_historical_vs_current_market": len(watchlist) > 0 or any(c["market_observations"]["historical_benchmark_per_quintal"] is not None for c in crop_lifecycles),
        "20_market_timing_decisions": len(market_decisions) > 0,
        "21_proposal_and_audit_governance": len(u_props) > 0 or len(s4_props) > 0 or len(p_audit) > 0,
        "22_crop_wise_financial_summaries": len(crop_lifecycles) > 0,
        "23_whole_farm_financial_summary": profit_claim_allowed or wf_farming_exp_any or all_sales_count > 0,
        "24_data_completeness": True,
    }
    populated_count = sum(1 for v in section_status.values() if v)
    unavailable_sections = [k for k, present in section_status.items() if not present]

    # Combine missing items safely
    missing_items = list(dict.fromkeys([
        *wf_missing_financial_items,
        *(financial_overview.get("missing_financial_items") or []),
    ]))

    return {
        "report_type": "complete_farm_lifecycle",
        "title": "AgroTech AI — Complete Farm Lifecycle Financial & Operational Report",
        "generated_at": generated_at,
        "reporting_period": {"start_date": start_date or "All recorded dates", "end_date": end_date or "Latest"},
        "currency": "INR",
        "farmer_profile": farmer_profile,
        "land_ownership": land_summary,
        "plots": plot_details,
        "crop_allocations_count": len(scoped_allocs),
        "crop_lifecycles": crop_lifecycles,
        "crop_selection_history": rec_sel if rec_sel else {"available": False, "note": "No persisted crop selection snapshot recorded."},
        "seasonal_plans_summary": {
            "planners_count": len(sp_planners),
            "tasks_counts": tasks_summary.get("counts") or {},
            "schedule_history_count": len(sp_raw.get("scheduleHistory") or []) if isinstance(sp_raw.get("scheduleHistory"), list) else 0,
        },
        "weather_observations": {
            "available": len(weather_refs) > 0,
            "records": weather_refs,
            "note": None if weather_refs else "Unavailable — no weather snapshot persisted on seasonal planners.",
        },
        "disease_history": {
            "total_records": len(d_hist),
            "records": d_hist[:20],
        },
        "harvest_disposition_totals": {
            "actual_harvested_quintals": _to_float_q2(wf_total_harvest_qtl) if wf_harvest_any else None,
            "sold_quintals": _to_float_q2(wf_total_sold_qtl),
            "storage_quintals": _to_float_q2(wf_total_storage_qtl) if wf_harvest_any else None,
            "damaged_quintals": _to_float_q2(wf_total_damaged_qtl) if wf_harvest_any else None,
            "wastage_quintals": _to_float_q2(wf_total_wastage_qtl) if wf_harvest_any else None,
            "remaining_unsold_quintals": _to_float_q2(max(Decimal("0.00"), wf_total_harvest_qtl - wf_total_sold_qtl)) if wf_harvest_any else None,
        },
        "actual_crop_sales": financial_overview.get("sales") or [],
        "budget_and_revisions": {
            "active_version": bp.get("version"),
            "revisions_count": len(b_revs),
            "revisions": [
                {
                    "id": r.get("id"),
                    "version": r.get("version"),
                    "savedAt": r.get("savedAt"),
                    "note": r.get("note"),
                    "total_farm_investment": r.get("total_farm_investment"),
                }
                for r in b_revs[:15]
            ],
            "category_variance": cat_variance,
            "budget_vs_actual": bva_report,
        },
        "market_intelligence": {
            "watchlist": watchlist,
            "watchlist_count": len(watchlist),
            "timing_decisions_count": len(market_decisions),
            "timing_decisions": market_decisions[:10],
            "live_feed_note": "Watchlist targets and historical reference prices are separated from realized sale rates.",
        },
        "governance_and_audit": {
            "unified_proposals_count": len(u_props),
            "session4_crop_changes_count": len(s4_props),
            "audit_events_count": len(p_audit),
            "recent_proposals": [
                {
                    "id": p.get("id"),
                    "proposal_type": p.get("proposal_type"),
                    "status": p.get("status"),
                    "version": p.get("version"),
                    "updated_at": p.get("updated_at"),
                }
                for p in u_props[:12]
            ],
            "recent_audit_events": p_audit[:15],
        },
        "whole_farm_financial_summary": whole_farm_financial_summary,
        "data_completeness": {
            "sections_populated": populated_count,
            "total_sections": 24,
            "completeness_pct": round((populated_count / 24) * 100, 1),
            "section_flags": section_status,
            "unavailable_sections": unavailable_sections,
            "missing_financial_records": missing_items,
        },
    }


def build_lifecycle_report_csv(report: Dict[str, Any]) -> str:
    """Serialize Complete Farm Lifecycle Report into UTF-8 CSV."""
    import csv
    import io
    from services.farm_financial_report_service import _csv_safe_cell

    buf = io.StringIO()
    writer = csv.writer(buf)

    def _w(cells: List[Any]) -> None:
        writer.writerow([_csv_safe_cell(c) for c in cells])

    fp = report["farmer_profile"]
    wf = report["whole_farm_financial_summary"]
    dc = report["data_completeness"]

    _w([report["title"]])
    _w(["Generated At", report["generated_at"], "Farmer", fp["farmer_name"], "District/State", f"{fp['district']} {fp['state']}".strip()])
    _w(["Sections Populated", f"{dc['sections_populated']}/{dc['total_sections']} ({dc['completeness_pct']}%)"])
    _w([])

    _w(["WHOLE-FARM FINANCIAL SEPARATION SUMMARY (INR)"])
    _w(["Metric", "Amount (INR)", "Classification"])
    _w(["Estimated Budget", wf["estimated_budget"] if wf["estimated_budget"] is not None else "Unavailable", "Non-realized Estimate"])
    _w(["Estimated Crop Value", wf["estimated_crop_value"] if wf["estimated_crop_value"] is not None else "Unavailable", "Non-realized Estimate"])
    _w(["Potential Unsold Harvest Value", wf["potential_value_of_unsold_harvest"] if wf["potential_value_of_unsold_harvest"] is not None else "Unavailable", "Potential Benchmark Only (Not Realized)"])
    _w(["Actual Farming Expenses", wf["actual_farming_expenses"] if wf["actual_farming_expenses"] is not None else "Unavailable", "Realized Outflow"])
    _w(["Actual Selling Expenses", wf["actual_selling_expenses"], "Realized Outflow"])
    _w(["Actual Realized Revenue", wf["actual_realized_revenue"], "Realized Inflow"])
    _w(["Realized Net Cash Position", wf["realized_net_cash_position"] if wf["realized_net_cash_position"] is not None else INCOMPLETE_FINANCIAL_MESSAGE, wf["realized_net_cash_label"]])
    _w([])

    _w(["INDEPENDENT CROP-WISE LIFECYCLE & FINANCIAL SUMMARY"])
    _w(["Allocation ID", "Crop", "Variety", "Plot", "Acres", "Status", "Harvested (qtl)", "Sold (qtl)", "Unsold (qtl)", "Est Budget", "Farming Exp", "Realized Sales", "Net Cash"])
    for cp in report.get("crop_lifecycles") or []:
        hs = cp["harvest_summary"]
        fs = cp["financial_summary"]
        _w([
            cp["allocation_id"], cp["crop_name"], cp["variety"] or "", cp["plot_name"], cp["allocated_acres"], cp["crop_status"],
            hs["actual_harvested_quintals"] if hs["actual_harvested_quintals"] is not None else "N/A",
            hs["sold_quintals"],
            hs["remaining_unsold_quintals"] if hs["remaining_unsold_quintals"] is not None else "N/A",
            fs["estimated_budget"] if fs["estimated_budget"] is not None else "N/A",
            fs["actual_farming_expenses"] if fs["actual_farming_expenses"] is not None else "N/A",
            fs["actual_realized_revenue"],
            fs["realized_net_cash_position"] if fs["realized_net_cash_position"] is not None else INCOMPLETE_FINANCIAL_MESSAGE,
        ])
    _w([])

    _w(["MISSING OR UNAVAILABLE DATA DISCLOSURES"])
    for sec in dc.get("unavailable_sections") or []:
        _w(["Unavailable Section", sec])
    for item in dc.get("missing_financial_records") or []:
        _w(["Missing Financial Record", item])

    return "\ufeff" + buf.getvalue()


def build_lifecycle_report_pdf(report: Dict[str, Any]) -> bytes:
    """
    Generate a clean, multi-page PDF 1.4 Complete Farm Lifecycle Report with:
    - Title banner & farmer/farm overview
    - Deterministic Table of Contents with page numbers
    - Readable tables & Indian currency formatting (Rs. Latin-1 safe)
    - Strict separation of Estimated vs Potential Unsold vs Realized Financials
    - Data completeness & provenance footer + Page X of Y on every page
    """
    fp = report["farmer_profile"]
    land = report["land_ownership"]
    wf = report["whole_farm_financial_summary"]
    sp = report["seasonal_plans_summary"]
    hd = report["harvest_disposition_totals"]
    b_rev = report["budget_and_revisions"]
    gov = report["governance_and_audit"]
    dc = report["data_completeness"]

    sections: List[Tuple[str, List[str]]] = []

    sections.append(("1. Farmer Profile & Land Ownership", [
        f"Farmer: {fp['farmer_name']} | Region: {fp['district']} {fp['state']} ({fp['country']})",
        f"Farming Type: {fp['farming_type']} | Experience: {fp['farming_experience']} | Season: {fp['season']}",
        f"Soil / Water: {fp['soil_type']} | {fp['water_availability']} ({fp['irrigation_facilities']})",
        f"Land (Acres): Total={land.get('total_farm_acres') or 'N/A'} ac | Cultivable={land.get('cultivable_acres') or 'N/A'} ac | Allocated={land.get('allocated_acres', 0)} ac | Remaining={land.get('remaining_acres') if land.get('remaining_acres') is not None else 'N/A'} ac",
        f"Plots Recorded ({len(report.get('plots') or [])}): " + (
            "; ".join(f"{p['plot_name']} ({p['acres']} ac, {p['soil_type']})" for p in (report.get("plots") or [])[:8])
            or "No plots recorded."
        ),
    ]))

    sections.append(("2. Whole-Farm Financial Summary (Strict Cashflow Separation)", [
        f"Estimated Budget (Plan)        : {format_indian_inr(wf.get('estimated_budget'), ascii_safe=True, unavailable='Not recorded')}",
        f"Estimated Crop Value (Plan)    : {format_indian_inr(wf.get('estimated_crop_value'), ascii_safe=True, unavailable='Not recorded')}",
        f"Potential Unsold Benchmark Val : {format_indian_inr(wf.get('potential_value_of_unsold_harvest'), ascii_safe=True, unavailable='N/A (Not realized revenue)')}",
        f"Actual Farming Expenses        : {format_indian_inr(wf.get('actual_farming_expenses'), ascii_safe=True, unavailable='Not recorded')}",
        f"Actual Selling Expenses        : {format_indian_inr(wf.get('actual_selling_expenses'), ascii_safe=True)}",
        f"Total Realized Expenses        : {format_indian_inr(wf.get('realized_expenses'), ascii_safe=True, unavailable='Incomplete')}",
        f"Actual Realized Sales Revenue  : {format_indian_inr(wf.get('actual_realized_revenue'), ascii_safe=True)}",
        f"Realized Net Cash Position     : {format_indian_inr(wf.get('realized_net_cash_position'), ascii_safe=True, unavailable=INCOMPLETE_FINANCIAL_MESSAGE)} [{wf.get('realized_net_cash_label')}]",
        f"Note: {wf.get('separation_note')}",
    ]))

    crop_lines: List[str] = []
    if not report.get("crop_lifecycles"):
        crop_lines.append("No crop allocations recorded.")
    else:
        crop_lines.append("Crop | Plot | Acres | Status | Harv/Sold (qtl) | FarmExp | RealizedSales | NetCash")
        crop_lines.append("-" * 82)
        for cp in report["crop_lifecycles"]:
            hs = cp["harvest_summary"]
            fs = cp["financial_summary"]
            h_q = hs["actual_harvested_quintals"] if hs["actual_harvested_quintals"] is not None else "N/A"
            crop_lines.append(
                f"{cp['crop_name']}{' (' + cp['variety'] + ')' if cp.get('variety') else ''} | "
                f"{cp['plot_name']} | {cp['allocated_acres']}ac | {cp['crop_status']} | "
                f"{h_q}/{hs['sold_quintals']}q | "
                f"{format_indian_inr(fs['actual_farming_expenses'], ascii_safe=True, unavailable='N/A')} | "
                f"{format_indian_inr(fs['actual_realized_revenue'], ascii_safe=True)} | "
                f"{format_indian_inr(fs['realized_net_cash_position'], ascii_safe=True, unavailable='Incomplete')}"
            )
            crop_lines.append(
                f"   Dates: Planted={cp.get('planting_date') or 'N/A'}, ExpHarvest={cp.get('expected_harvest_date') or 'N/A'} "
                f"({cp.get('expected_harvest_provenance')}) | Tasks C/P/S/R: "
                f"{cp['tasks_summary']['completed']}/{cp['tasks_summary']['pending']}/{cp['tasks_summary']['skipped']}/{cp['tasks_summary']['needs_review']} "
                f"| Disease Scans: {cp['disease_records_count']}"
            )
            if fs.get("potential_unsold_value") is not None:
                crop_lines.append(
                    f"   Unsold Stock Benchmark Value (NOT Realized): {format_indian_inr(fs['potential_unsold_value'], ascii_safe=True)}"
                )
    sections.append(("3. Crop-Wise Lifecycle, Operations & Financial Separation", crop_lines))

    tc = sp.get("tasks_counts") or {}
    sections.append(("4. Operational Plans, Weather, Disease, Harvest & Budget Revisions", [
        f"Seasonal Planners: {sp.get('planners_count', 0)} | Tasks: completed={tc.get('completed', 0)}, pending={tc.get('pending', 0)}, overdue={tc.get('overdue', 0)}, skipped={tc.get('skipped', 0)}, needs_review={tc.get('needs_review', 0)}",
        f"Weather Source: {report['weather_observations']['records'][0]['source'] if report['weather_observations']['available'] else report['weather_observations']['note']}",
        f"Disease Detections Recorded: {report['disease_history']['total_records']}",
        f"Harvest Totals (qtl): Harvested={hd.get('actual_harvested_quintals') if hd.get('actual_harvested_quintals') is not None else 'N/A'} | Sold={hd.get('sold_quintals', 0)} | Storage={hd.get('storage_quintals') if hd.get('storage_quintals') is not None else 'N/A'} | Unsold={hd.get('remaining_unsold_quintals') if hd.get('remaining_unsold_quintals') is not None else 'N/A'}",
        f"Budget Revisions Recorded: {b_rev.get('revisions_count', 0)} (Active v{b_rev.get('active_version') or 'N/A'})",
        f"Market Watchlist Items: {report['market_intelligence']['watchlist_count']} | Recorded Sales: {len(report.get('actual_crop_sales') or [])}",
    ]))

    gov_lines = [
        f"Unified Governance Proposals: {gov.get('unified_proposals_count', 0)} | Session 4 Crop Changes: {gov.get('session4_crop_changes_count', 0)} | Audit Events: {gov.get('audit_events_count', 0)}",
    ]
    for p in (gov.get("recent_proposals") or [])[:8]:
        gov_lines.append(f"  * {p.get('proposal_type')} ({p.get('id')}) -> status={p.get('status')} v{p.get('version')}")
    if not (gov.get("recent_proposals") or []) and not (gov.get("recent_audit_events") or []):
        gov_lines.append("  No governance proposals or audit entries recorded yet.")
    sections.append(("5. Proposal & Approval Audit Governance", gov_lines))

    comp_lines = [
        f"Data Completeness: {dc['sections_populated']} / {dc['total_sections']} sections ({dc['completeness_pct']}%)",
        "Unavailable Sections: " + (", ".join(dc["unavailable_sections"]) if dc["unavailable_sections"] else "None"),
    ]
    for m in (dc.get("missing_financial_records") or [])[:12]:
        comp_lines.append(f"  ! Missing Financial Record: {m}")
    sections.append(("6. Data Completeness, Provenance & Limitations", comp_lines))

    # Build wrapped section blocks first to compute exact page numbers for Table of Contents
    lines_per_content_area = 43
    body_pages: List[List[str]] = []
    toc_entries: List[Tuple[str, int]] = []

    current_page: List[str] = []
    # Page 1 will be Cover/Title + TOC; body starts on page 2
    for heading, raw_lines in sections:
        wrapped_sec = _wrap_lines(raw_lines, width=84)
        # Ensure heading + at least 2 lines stay together
        if current_page and len(current_page) + 4 > lines_per_content_area:
            body_pages.append(current_page)
            current_page = []
        start_page_num = 2 + len(body_pages)
        toc_entries.append((heading, start_page_num))
        current_page.append(heading)
        current_page.append("-" * min(78, len(heading)))
        for ln in wrapped_sec:
            if len(current_page) >= lines_per_content_area:
                body_pages.append(current_page)
                current_page = [f"{heading} (cont.)"]
            current_page.append(ln)
        current_page.append("")

    if current_page:
        body_pages.append(current_page)

    cover_lines = [
        "AGROTECH AI - COMPLETE FARM LIFECYCLE REPORT",
        f"Generated At: {report['generated_at']} | Currency: INR",
        f"Reporting Period: {report['reporting_period']['start_date']} to {report['reporting_period']['end_date']}",
        f"Farmer: {fp['farmer_name']} | Region: {fp['district']} {fp['state']}".strip(),
        f"Completeness: {dc['sections_populated']}/{dc['total_sections']} sections ({dc['completeness_pct']}%)",
        "=" * 82,
        "TABLE OF CONTENTS",
        "-" * 40,
        *[f"  {title:<62} Page {pnum}" for title, pnum in toc_entries],
        "",
        "PROVENANCE NOTICE:",
        "  - Realized cashflows strictly reflect farmer-recorded expenses and sales.",
        "  - Planned budgets and unsold harvest benchmarks are never counted as profit.",
    ]

    all_pages = [_wrap_lines(cover_lines, width=84), *body_pages]
    total_pages = len(all_pages)

    objects: List[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"",
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    page_obj_ids: List[int] = []
    next_id = 4

    for page_idx, plines in enumerate(all_pages, start=1):
        cmds = ["BT", "/F1 9 Tf", "40 792 Td", "14 TL"]
        for i, ln in enumerate(plines[:45]):
            esc = _escape_pdf_text(ln)
            cmds.append(f"({esc}) Tj" if i == 0 else f"T* ({esc}) Tj")
        # Footer on fixed bottom coordinate
        footer_text = _escape_pdf_text(
            f"AgroTech AI Lifecycle Report | Page {page_idx} of {total_pages}"
        )
        cmds.extend(["ET", "BT", "/F1 8 Tf", "40 28 Td", f"({footer_text}) Tj", "ET"])
        stream_bytes = "\n".join(cmds).encode("latin-1", "replace")
        content_id = next_id
        page_id = next_id + 1
        next_id += 2
        page_obj_ids.append(page_id)
        objects.append(
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )
        objects.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\nendobj\n".encode("ascii")
        )

    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects[1] = f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_ids)} >>\nendobj\n".encode("ascii")

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: List[int] = []
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(pdf)
