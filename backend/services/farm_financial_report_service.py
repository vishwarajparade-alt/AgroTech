"""AgroTech AI — Session 10 Farm Reports, Sales Records & Profit/Loss Analysis Service.

Connects farmer allocations (Session 2), saved budget plans & actual expenses (Session 4),
actual harvest records (Session 7), and market benchmarks (Session 8) without ever:
- confusing expected harvest or planned estimates with actual financial outcomes,
- double-counting selling expenses recorded on crop sales inside cultivation expenses,
- fabricating missing sales, selling prices, or expenses when records are incomplete,
- allowing overselling beyond available unsold actual harvest stock.
"""

from __future__ import annotations

import csv
import io
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from services.crop_intelligence_service import resolve_catalog_crop
from services.harvest_planner_service import build_harvest_dashboard_summary
from services.market_intelligence_service import (
    convert_price_value,
    convert_quantity_to_unit,
    normalize_weight_unit,
)
from services.seasonal_planner_service import parse_strict_iso_date

INCOMPLETE_FINANCIAL_MESSAGE = "Incomplete financial data"

SUPPORTED_REPORT_TYPES = {
    "crop_performance": "Crop Performance Report",
    "farm_financial": "Farm Financial Report",
    "harvest_and_sales": "Harvest and Sales Report",
    "budget_vs_actual": "Budget vs Actual Report",
    "market_selling": "Market Selling Report",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def format_inr_text(value: Optional[float], *, ascii_safe: bool = False) -> str:
    if value is None or not math.isfinite(float(value)):
        return "Unavailable"
    prefix = "Rs. " if ascii_safe else "₹"
    v = float(value)
    if v < 0:
        return f"-{prefix}{abs(v):,.2f}"
    return f"{prefix}{v:,.2f}"


def _require_confirmed(confirmed: bool, action: str) -> None:
    if not confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": f"Please explicitly confirm before {action}.",
            },
        )


def _validate_positive_float(val: Any, *, field_name: str, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or val is None:
        raise HTTPException(status_code=422, detail=f"{field_name} must be a valid number.")
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be a valid number.") from exc
    if not math.isfinite(num) or (num < 0 if allow_zero else num <= 0):
        op = "0 or greater" if allow_zero else "greater than 0"
        raise HTTPException(status_code=422, detail=f"{field_name} must be {op}.")
    return round(num, 2)


def extract_crop_sales(farmer: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = farmer.get("cropSales")
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, dict) and item.get("id")]


def _csv_safe_cell(val: Any) -> str:
    text = str(val if val is not None else "")
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        text = "'" + text
    return text


def _filter_by_date_and_crop(
    date_val: Optional[str],
    crop_val: Optional[str],
    alloc_val: Optional[str],
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    crop: Optional[str],
    allocation_id: Optional[str],
) -> bool:
    if allocation_id and str(alloc_val or "") != allocation_id.strip():
        return False
    if crop and crop.strip().casefold() not in str(crop_val or "").casefold():
        return False
    d = str(date_val or "")[:10]
    if start_date and d and d < start_date:
        return False
    if end_date and d and d > end_date:
        return False
    return True


def _remaining_unsold_quintals_for_harvest(
    harvest_record: Dict[str, Any],
    existing_sales: List[Dict[str, Any]],
    *,
    exclude_sale_id: Optional[str] = None,
) -> float:
    total_harvest_q = float(harvest_record.get("actual_quantity_quintals") or 0.0)
    if total_harvest_q <= 0:
        qty = float(harvest_record.get("actual_quantity") or 0.0)
        unit = normalize_weight_unit(str(harvest_record.get("quantity_unit") or "quintals")) or "quintal"
        total_harvest_q = convert_quantity_to_unit(qty, unit, "quintal") if qty > 0 else 0.0

    sold_q = sum(
        float(s.get("quantity_sold_quintals") or 0.0)
        for s in existing_sales
        if str(s.get("harvest_record_id") or "") == str(harvest_record.get("id") or "")
        and (not exclude_sale_id or str(s.get("id") or "") != exclude_sale_id)
    )
    return round(max(0.0, total_harvest_q - sold_q), 3)


def validate_and_build_sale_record(
    *,
    farmer: Dict[str, Any],
    allocation_id: str,
    harvest_record_id: Optional[str],
    sale_date: str,
    quantity_sold: float,
    quantity_unit: str,
    actual_selling_price: float,
    selling_price_unit: str,
    buyer_or_market_name: str,
    mandi_name: Optional[str] = None,
    transport_expenses: float = 0.0,
    commission: float = 0.0,
    market_fees: float = 0.0,
    other_selling_expenses: float = 0.0,
    notes: Optional[str] = "",
    client_transaction_id: Optional[str] = None,
    confirmed: bool = False,
    existing_sale: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate and construct an actual crop sale record preventing overselling, unit errors, and duplicates."""
    action_label = "updating this crop sale record" if existing_sale else "saving this crop sale record"
    _require_confirmed(confirmed, action_label)

    clean_tx_id = " ".join(str(client_transaction_id or "").split()).strip()[:80] or None
    existing_sales = extract_crop_sales(farmer)
    if clean_tx_id and not existing_sale:
        if any(str(s.get("client_transaction_id") or "") == clean_tx_id for s in existing_sales):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DUPLICATE_TRANSACTION",
                    "message": f"Sale transaction '{clean_tx_id}' has already been recorded.",
                },
            )

    allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
    alloc = next((a for a in allocs if str(a.get("id") or "") == allocation_id.strip()), None)
    if not alloc:
        raise HTTPException(status_code=404, detail=f"Crop allocation '{allocation_id}' was not found on your farm.")

    sale_dt = parse_strict_iso_date(sale_date, field_name="sale_date")
    norm_qty_unit = normalize_weight_unit(quantity_unit)
    norm_price_unit = normalize_weight_unit(selling_price_unit)
    if not norm_qty_unit or not norm_price_unit:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported quantity/price unit ('{quantity_unit}' / '{selling_price_unit}'). Supported units: quintal, kg, tonne.",
        )

    qty_val = _validate_positive_float(quantity_sold, field_name="quantity_sold", allow_zero=False)
    price_val = _validate_positive_float(actual_selling_price, field_name="actual_selling_price", allow_zero=False)
    trans_val = _validate_positive_float(transport_expenses, field_name="transport_expenses", allow_zero=True)
    comm_val = _validate_positive_float(commission, field_name="commission", allow_zero=True)
    fee_val = _validate_positive_float(market_fees, field_name="market_fees", allow_zero=True)
    other_val = _validate_positive_float(other_selling_expenses, field_name="other_selling_expenses", allow_zero=True)

    buyer_clean = " ".join(str(buyer_or_market_name or "").split()).strip()[:160]
    if not buyer_clean:
        raise HTTPException(status_code=422, detail="Buyer or market name is required.")

    qty_quintals = convert_quantity_to_unit(qty_val, norm_qty_unit, "quintal")
    price_per_quintal = convert_price_value(price_val, norm_price_unit, "quintal")
    qty_in_price_unit = convert_quantity_to_unit(qty_val, norm_qty_unit, norm_price_unit)

    harvest_recs = ((farmer.get("harvestData") or {}).get("records") or []) if isinstance(farmer.get("harvestData"), dict) else []
    linked_harvest: Optional[Dict[str, Any]] = None
    if harvest_record_id and harvest_record_id.strip():
        linked_harvest = next((h for h in harvest_recs if str(h.get("id") or "") == harvest_record_id.strip()), None)
        if not linked_harvest:
            raise HTTPException(
                status_code=404,
                detail=f"Harvest record '{harvest_record_id}' was not found in your farm account.",
            )
        if str(linked_harvest.get("allocation_id") or "") != alloc["id"]:
            raise HTTPException(
                status_code=422,
                detail="Linked harvest record belongs to a different crop allocation.",
            )
        avail_q = _remaining_unsold_quintals_for_harvest(
            linked_harvest,
            existing_sales,
            exclude_sale_id=existing_sale["id"] if existing_sale else None,
        )
        if qty_quintals > avail_q + 1e-6:
            raise HTTPException(
                status_code=422,
                detail=f"Quantity sold ({qty_quintals} quintals) exceeds available unsold harvest stock ({avail_q} quintals) for this harvest round.",
            )
    else:
        # Check allocation-wide recorded actual harvest stock if harvest records exist for this allocation
        alloc_harvests = [h for h in harvest_recs if str(h.get("allocation_id") or "") == alloc["id"]]
        if alloc_harvests:
            total_avail_q = sum(
                _remaining_unsold_quintals_for_harvest(
                    h, existing_sales, exclude_sale_id=existing_sale["id"] if existing_sale else None
                )
                for h in alloc_harvests
            )
            unlinked_sold_q = sum(
                float(s.get("quantity_sold_quintals") or 0.0)
                for s in existing_sales
                if str(s.get("allocation_id") or "") == alloc["id"]
                and not s.get("harvest_record_id")
                and (not existing_sale or str(s.get("id") or "") != existing_sale["id"])
            )
            rem_q = round(max(0.0, total_avail_q - unlinked_sold_q), 3)
            if qty_quintals > rem_q + 1e-6:
                raise HTTPException(
                    status_code=422,
                    detail=f"Quantity sold ({qty_quintals} quintals) exceeds remaining unsold harvested quantity ({rem_q} quintals) for {alloc.get('cropName')}.",
                )

    gross_amount = round(float(price_val) * float(qty_in_price_unit), 2)
    total_sell_exp = round(trans_val + comm_val + fee_val + other_val, 2)
    net_realization = round(gross_amount - total_sell_exp, 2)
    now_iso = _now_iso()

    return {
        "id": existing_sale["id"] if existing_sale else f"sale_{uuid.uuid4().hex[:12]}",
        "client_transaction_id": clean_tx_id or (existing_sale.get("client_transaction_id") if existing_sale else None),
        "allocation_id": alloc["id"],
        "plot_id": linked_harvest.get("plot_id") if linked_harvest else alloc.get("plotId"),
        "plot_name": linked_harvest.get("plot_name") if linked_harvest else (alloc.get("plotName") or ""),
        "harvest_record_id": linked_harvest["id"] if linked_harvest else None,
        "harvest_round": linked_harvest.get("round_number") if linked_harvest else None,
        "crop_name": str(alloc.get("cropName") or ""),
        "variety": str((linked_harvest.get("variety") if linked_harvest else None) or alloc.get("variety") or ""),
        "sale_date": sale_dt.isoformat(),
        "quantity_sold": qty_val,
        "quantity_unit": norm_qty_unit,
        "quantity_sold_quintals": qty_quintals,
        "actual_selling_price": price_val,
        "selling_price_unit": norm_price_unit,
        "selling_price_per_quintal": price_per_quintal,
        "buyer_or_market_name": buyer_clean,
        "mandi_name": " ".join(str(mandi_name or "").split()).strip()[:140] or buyer_clean,
        "transport_expenses": trans_val,
        "commission": comm_val,
        "market_fees": fee_val,
        "other_selling_expenses": other_val,
        "total_selling_expenses": total_sell_exp,
        "total_sale_amount": gross_amount,
        "net_sale_realization": net_realization,
        "notes": " ".join(str(notes or "").split()).strip()[:500],
        "confirmed": True,
        "provenance": "farmer_entered_actual_sale",
        "created_at": existing_sale.get("created_at", now_iso) if existing_sale else now_iso,
        "updated_at": now_iso,
    }


def _collect_actual_farming_expenses(
    farmer: Dict[str, Any],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Aggregate strictly recorded actual cultivation expenses from Session 4 Budget Optimizer
    without treating planned budgets as actual spend and without double-counting sale-record selling expenses.
    """
    plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else None
    crops_input = list(plan.get("cropsInput") or []) if plan and isinstance(plan.get("cropsInput"), list) else []

    by_crop_key: Dict[str, Dict[str, Any]] = {}
    entries_flat: List[Dict[str, Any]] = []

    for c_row in crops_input:
        cname = str(c_row.get("crop_name") or "").strip()
        plot_id = str(c_row.get("plot_id") or "").strip() or None
        actuals = c_row.get("actual_expenses") if isinstance(c_row.get("actual_expenses"), list) else []
        for exp in actuals:
            if not isinstance(exp, dict):
                continue
            # Never double-count selling expenses that originated from crop sales
            if exp.get("source") == "sale_record" or exp.get("category") in {"market_commission", "sale_transport"}:
                continue
            paid_at = str(exp.get("paid_at") or exp.get("date") or "")[:10]
            if start_date and paid_at and paid_at < start_date:
                continue
            if end_date and paid_at and paid_at > end_date:
                continue
            amt = float(exp.get("amount") or 0.0)
            if amt <= 0:
                continue
            key = f"{cname.casefold()}::{plot_id or '*'}"
            bucket = by_crop_key.setdefault(key, {"crop_name": cname, "plot_id": plot_id, "total": 0.0, "entries": []})
            bucket["total"] = round(bucket["total"] + amt, 2)
            rec = {
                "id": exp.get("id"),
                "crop_name": cname,
                "plot_id": plot_id,
                "category": exp.get("category") or "other_expenses",
                "amount": round(amt, 2),
                "paid_at": paid_at,
                "description": exp.get("description") or "",
            }
            bucket["entries"].append(rec)
            entries_flat.append(rec)

    return {
        "has_budget_plan": bool(plan),
        "by_crop_key": by_crop_key,
        "entries": entries_flat,
        "total_actual_farming_expenses": round(sum(e["amount"] for e in entries_flat), 2),
    }


def _match_crop_farming_expenses(alloc: Dict[str, Any], exp_index: Dict[str, Any]) -> Tuple[Optional[float], List[Dict[str, Any]]]:
    cname = str(alloc.get("cropName") or "").strip().casefold()
    pid = str(alloc.get("plotId") or "").strip() or None
    exact_key = f"{cname}::{pid or '*'}"
    wildcard_key = f"{cname}::*"
    by_key = exp_index["by_crop_key"]
    if exact_key in by_key:
        return by_key[exact_key]["total"], by_key[exact_key]["entries"]
    if wildcard_key in by_key:
        return by_key[wildcard_key]["total"], by_key[wildcard_key]["entries"]
    # Fallback matching any entry sharing crop name
    matching_entries = [e for e in exp_index["entries"] if str(e.get("crop_name") or "").casefold() == cname]
    if matching_entries:
        return round(sum(e["amount"] for e in matching_entries), 2), matching_entries
    return None, []


def _extract_estimated_crop_reference(farmer: Dict[str, Any], alloc: Dict[str, Any]) -> Dict[str, Any]:
    """Extract estimated revenue/profit from Session 4 budget plan strictly as non-actual reference."""
    plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else None
    calc = plan.get("calculated") if isinstance(plan, dict) and isinstance(plan.get("calculated"), dict) else {}
    crop_budgets = calc.get("crop_budgets") if isinstance(calc.get("crop_budgets"), list) else []
    cname = str(alloc.get("cropName") or "").strip().casefold()
    pid = str(alloc.get("plotId") or "").strip() or None
    match = next(
        (
            cb for cb in crop_budgets
            if str(cb.get("crop_name") or "").casefold() == cname and (not pid or cb.get("plot_id") in (None, pid))
        ),
        None,
    )
    if not match:
        return {"available": False, "estimated_revenue": None, "estimated_cost": None, "estimated_profit": None}
    return {
        "available": True,
        "estimated_cost": match.get("total_investment"),
        "estimated_revenue": (match.get("expected_revenue") or {}).get("total"),
        "estimated_profit": (match.get("estimated_profit") or {}).get("total"),
        "provenance": "estimate",
    }


def build_budget_vs_actual_report(
    farmer: Dict[str, Any],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    crop: Optional[str] = None,
) -> Dict[str, Any]:
    """Compare original planned budget, revised budget, and actual recorded cultivation spending."""
    plan = farmer.get("budgetPlan") if isinstance(farmer.get("budgetPlan"), dict) else None
    revs = farmer.get("budgetRevisions") if isinstance(farmer.get("budgetRevisions"), list) else []
    exp_index = _collect_actual_farming_expenses(farmer, start_date=start_date, end_date=end_date)

    if not plan and not revs:
        return {
            "available": False,
            "message": "No saved crop budget plan found. Save a budget in Budget Optimizer to track planned vs actual variance.",
            "original_budget": None,
            "latest_revised_budget": None,
            "crop_comparisons": [],
            "totals": None,
        }

    sorted_revs = sorted(revs, key=lambda r: (int(r.get("version") or 0), str(r.get("savedAt") or "")))
    orig_rev = sorted_revs[0] if sorted_revs else None
    latest_rev = sorted_revs[-1] if sorted_revs else None

    calc = plan.get("calculated") if plan and isinstance(plan.get("calculated"), dict) else {}
    crop_budgets = calc.get("crop_budgets") if isinstance(calc.get("crop_budgets"), list) else []

    rows: List[Dict[str, Any]] = []
    for cb in crop_budgets:
        cname = str(cb.get("crop_name") or "")
        if crop and crop.strip().casefold() not in cname.casefold():
            continue
        pid = cb.get("plot_id")
        planned_inv = cb.get("total_investment")
        orig_match = None
        if orig_rev and isinstance(orig_rev.get("crop_budgets"), list):
            orig_match = next(
                (oc for oc in orig_rev["crop_budgets"] if str(oc.get("crop_name") or "").casefold() == cname.casefold()),
                None,
            )
        orig_planned = orig_match.get("total_investment") if orig_match else planned_inv
        matching_actual = sum(
            e["amount"]
            for e in exp_index["entries"]
            if str(e.get("crop_name") or "").casefold() == cname.casefold() and (not pid or e.get("plot_id") in (None, pid))
        )
        matching_actual = round(matching_actual, 2)
        actual_recorded = any(
            str(e.get("crop_name") or "").casefold() == cname.casefold() for e in exp_index["entries"]
        )
        variance = round(matching_actual - float(planned_inv), 2) if (actual_recorded and planned_inv is not None) else None
        variance_pct = (
            round((variance / float(planned_inv)) * 100.0, 2)
            if (variance is not None and float(planned_inv or 0) > 0)
            else None
        )
        rows.append({
            "crop_name": cname,
            "plot_name": cb.get("plot_name") or "",
            "acres": cb.get("acres"),
            "original_planned_budget": orig_planned,
            "current_planned_budget": planned_inv,
            "actual_recorded_expenses": matching_actual if actual_recorded else None,
            "actual_expenses_recorded": actual_recorded,
            "variance_amount": variance,
            "variance_pct": variance_pct,
            "variance_status": (
                "incomplete" if not actual_recorded
                else ("under_budget" if variance is not None and variance <= 0 else "over_budget")
            ),
        })

    total_planned = calc.get("total_farm_investment")
    total_actual = exp_index["total_actual_farming_expenses"] if exp_index["entries"] else None
    total_var = round(total_actual - float(total_planned), 2) if (total_actual is not None and total_planned is not None) else None

    return {
        "available": True,
        "original_budget": {
            "version": orig_rev.get("version") if orig_rev else 1,
            "saved_at": orig_rev.get("savedAt") if orig_rev else (plan.get("savedAt") if plan else None),
            "total_planned_investment": orig_rev.get("total_farm_investment") if orig_rev else total_planned,
            "note": orig_rev.get("note") if orig_rev else "",
        },
        "latest_revised_budget": {
            "version": latest_rev.get("version") if latest_rev else (plan.get("version") if plan else 1),
            "saved_at": latest_rev.get("savedAt") if latest_rev else (plan.get("savedAt") if plan else None),
            "total_planned_investment": latest_rev.get("total_farm_investment") if latest_rev else total_planned,
            "note": latest_rev.get("note") if latest_rev else "",
        },
        "crop_comparisons": rows,
        "totals": {
            "planned_investment": total_planned,
            "actual_farming_expenses": total_actual,
            "variance_amount": total_var,
            "expenses_recorded": bool(exp_index["entries"]),
            "missing_message": None if exp_index["entries"] else INCOMPLETE_FINANCIAL_MESSAGE,
        },
    }


def build_farm_financial_overview(
    farmer: Dict[str, Any],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    allocation_id: Optional[str] = None,
    crop: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Build verified farm-wide and crop-wise actual P/L, unsold harvest inventory,
    and completeness disclosures without mixing estimated figures with actual cashflows.
    """
    if start_date:
        parse_strict_iso_date(start_date, field_name="start_date")
    if end_date:
        parse_strict_iso_date(end_date, field_name="end_date")

    allocs = farmer.get("allocations") if isinstance(farmer.get("allocations"), list) else []
    harvest_recs = ((farmer.get("harvestData") or {}).get("records") or []) if isinstance(farmer.get("harvestData"), dict) else []
    all_sales = extract_crop_sales(farmer)
    exp_index = _collect_actual_farming_expenses(farmer, start_date=start_date, end_date=end_date)

    # Filtered sales
    filtered_sales = [
        s for s in all_sales
        if _filter_by_date_and_crop(
            s.get("sale_date"), s.get("crop_name"), s.get("allocation_id"),
            start_date=start_date, end_date=end_date, crop=crop, allocation_id=allocation_id,
        )
    ]
    filtered_harvests = [
        h for h in harvest_recs
        if _filter_by_date_and_crop(
            h.get("harvest_date"), h.get("crop_name"), h.get("allocation_id"),
            start_date=start_date, end_date=end_date, crop=crop, allocation_id=allocation_id,
        )
    ]

    harvest_summary = build_harvest_dashboard_summary(farmer)
    filtered_allocs = [
        a for a in allocs
        if (not allocation_id or str(a.get("id") or "") == allocation_id.strip())
        and (not crop or crop.strip().casefold() in str(a.get("cropName") or "").casefold())
    ]

    crop_performance: List[Dict[str, Any]] = []
    missing_financial_items: List[str] = []

    for alloc in filtered_allocs:
        aid = str(alloc.get("id") or "")
        cname = str(alloc.get("cropName") or "")
        acres = float(alloc.get("allocatedAcres") or 0.0)
        a_harvests = [h for h in filtered_harvests if str(h.get("allocation_id") or "") == aid]
        a_sales = [s for s in filtered_sales if str(s.get("allocation_id") or "") == aid]

        harvested_q = round(sum(float(h.get("actual_quantity_quintals") or 0.0) for h in a_harvests), 3)
        sold_q = round(sum(float(s.get("quantity_sold_quintals") or 0.0) for s in a_sales), 3)
        unsold_q = round(max(0.0, harvested_q - sold_q), 3) if a_harvests else None

        has_sales = len(a_sales) > 0
        gross_sales = round(sum(float(s.get("total_sale_amount") or 0.0) for s in a_sales), 2) if has_sales else None
        selling_exp = round(sum(float(s.get("total_selling_expenses") or 0.0) for s in a_sales), 2) if has_sales else None

        farming_exp, exp_entries = _match_crop_farming_expenses(alloc, exp_index)
        has_farming_exp = farming_exp is not None

        crop_missing: List[str] = []
        if not a_harvests:
            crop_missing.append(f"No actual harvest recorded yet for {cname}.")
        if not has_sales:
            crop_missing.append(f"No actual crop sales recorded yet for {cname}.")
        if not has_farming_exp:
            crop_missing.append(f"Actual cultivation expenses not logged yet for {cname}.")

        for m in crop_missing:
            if m not in missing_financial_items:
                missing_financial_items.append(m)

        # Profitability computed ONLY when both actual sales AND actual farming expenses exist
        if has_sales and has_farming_exp:
            net_pl = round(float(gross_sales) - float(farming_exp) - float(selling_exp or 0.0), 2)
            profit_per_acre = round(net_pl / acres, 2) if acres > 0 else None
            is_provisional = bool((unsold_q or 0.0) > 0.001)
            status = "provisional" if is_provisional else "final"
        else:
            net_pl = None
            profit_per_acre = None
            status = "incomplete"

        est_ref = _extract_estimated_crop_reference(farmer, alloc)

        crop_performance.append({
            "allocation_id": aid,
            "crop_name": cname,
            "variety": alloc.get("variety") or "",
            "plot_id": alloc.get("plotId"),
            "plot_name": alloc.get("plotName") or "",
            "cultivated_acres": acres,
            "harvest_records_count": len(a_harvests),
            "actual_harvested_quintals": harvested_q if a_harvests else None,
            "sales_count": len(a_sales),
            "quantity_sold_quintals": sold_q if has_sales else 0.0,
            "remaining_unsold_quintals": unsold_q,
            "gross_sales": gross_sales,
            "farming_expenses": farming_exp,
            "farming_expense_entries_count": len(exp_entries),
            "selling_expenses": selling_exp,
            "net_profit_loss": net_pl,
            "profit_per_acre": profit_per_acre,
            "financial_status": status,
            "status_label": (
                "Final" if status == "final"
                else "Provisional (unsold stock remaining)" if status == "provisional"
                else INCOMPLETE_FINANCIAL_MESSAGE
            ),
            "missing_data": crop_missing,
            "estimated_reference": est_ref,
        })

    # Farm-wide actual totals
    total_gross_rev = round(sum(float(s.get("total_sale_amount") or 0.0) for s in filtered_sales), 2) if filtered_sales else None
    total_selling_exp = round(sum(float(s.get("total_selling_expenses") or 0.0) for s in filtered_sales), 2) if filtered_sales else None
    has_any_farming_exp = len(exp_index["entries"]) > 0
    total_farming_exp = (
        round(
            sum(
                float(e["amount"])
                for e in exp_index["entries"]
                if (not crop or crop.strip().casefold() in str(e.get("crop_name") or "").casefold())
            ),
            2,
        )
        if has_any_farming_exp
        else None
    )

    total_harvested_q = round(sum(float(h.get("actual_quantity_quintals") or 0.0) for h in filtered_harvests), 3) if filtered_harvests else 0.0
    total_sold_q = round(sum(float(s.get("quantity_sold_quintals") or 0.0) for s in filtered_sales), 3)
    total_unsold_q = round(max(0.0, total_harvested_q - total_sold_q), 3) if filtered_harvests else None

    if filtered_sales and has_any_farming_exp:
        net_farm_pl = round(float(total_gross_rev) - float(total_farming_exp) - float(total_selling_exp or 0.0), 2)
        all_crops_complete = all(c["financial_status"] == "final" for c in crop_performance) if crop_performance else True
        farm_pl_status = "final" if (all_crops_complete and (total_unsold_q or 0.0) <= 0.001) else "provisional"
    else:
        net_farm_pl = None
        farm_pl_status = "incomplete"

    return {
        "filters": {
            "start_date": start_date,
            "end_date": end_date,
            "allocation_id": allocation_id,
            "crop": crop,
        },
        "currency": "INR",
        "quantity_unit": "quintal",
        "overview": {
            "total_gross_revenue": total_gross_rev,
            "total_actual_sales_count": len(filtered_sales),
            "total_farming_expenses": total_farming_exp,
            "total_selling_expenses": total_selling_exp,
            "net_profit_loss": net_farm_pl,
            "profit_loss_status": farm_pl_status,
            "profit_loss_label": (
                "Final Actual Profit/Loss" if farm_pl_status == "final"
                else "Provisional Actual Profit/Loss (incomplete crops or unsold stock)" if farm_pl_status == "provisional"
                else INCOMPLETE_FINANCIAL_MESSAGE
            ),
            "total_harvested_quintals": total_harvested_q if filtered_harvests else None,
            "total_sold_quintals": total_sold_q,
            "total_unsold_quintals": total_unsold_q,
            "expected_production_estimate_quintals": (harvest_summary.get("summary") or {}).get("total_expected_mid_quintals"),
            "estimates_disclaimer": "Expected harvest and planned budgets are non-guaranteed estimates kept separate from actual cashflows.",
        },
        "crop_performance": crop_performance,
        "sales": sorted(filtered_sales, key=lambda s: (str(s.get("sale_date") or ""), str(s.get("created_at") or "")), reverse=True),
        "missing_financial_items": missing_financial_items,
        "incomplete_records_count": sum(1 for c in crop_performance if c["financial_status"] == "incomplete"),
    }


def _reference_benchmark_price_quintal(crop_name: str) -> Optional[Dict[str, Any]]:
    """Return historical/reference APMC/catalog benchmark price strictly labeled historical_reference."""
    # Lightweight historical MSP/benchmark map aligned with existing chat.py MARKET_BENCHMARKS (2025-26 references)
    refs = {
        "wheat": {"price": 2425, "mandi": "Nashik APMC (Historical Ref)"},
        "rice": {"price": 2320, "mandi": "Gondia APMC (Historical Ref)"},
        "maize": {"price": 2180, "mandi": "Malegaon Mandi (Historical Ref)"},
        "soybean": {"price": 4892, "mandi": "Latur APMC (Historical Ref)"},
        "cotton": {"price": 7121, "mandi": "Jalgaon Cotton Yard (Historical Ref)"},
        "onion": {"price": 2650, "mandi": "Lasalgaon Onion Mandi (Historical Ref)"},
        "tomato": {"price": 2200, "mandi": "Pimpalgaon APMC (Historical Ref)"},
        "sugarcane": {"price": 340, "mandi": "Sakhar Karkhana (Historical Ref)"},
        "chickpea": {"price": 5440, "mandi": "Akola Grain Mandi (Historical Ref)"},
        "pigeon pea": {"price": 7550, "mandi": "Gulbarga Tur Mandi (Historical Ref)"},
    }
    clean = (crop_name or "").strip().casefold()
    for k, val in refs.items():
        if k in clean or clean in k:
            return {**val, "provenance": "historical_reference_not_current"}
    cat = resolve_catalog_crop(crop_name)
    if cat and cat.get("name"):
        low_cat = str(cat["name"]).casefold()
        for k, val in refs.items():
            if k in low_cat:
                return {**val, "provenance": "historical_reference_not_current"}
    return None


def build_structured_financial_report(
    farmer: Dict[str, Any],
    *,
    report_type: str = "farm_financial",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    allocation_id: Optional[str] = None,
    crop: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate structured report payload for types A–E with full provenance and non-PII profile context."""
    rtype = str(report_type or "farm_financial").strip().lower()
    if rtype not in SUPPORTED_REPORT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported report_type '{report_type}'. Supported: {sorted(SUPPORTED_REPORT_TYPES.keys())}.",
        )

    dash = build_farm_financial_overview(
        farmer, start_date=start_date, end_date=end_date, allocation_id=allocation_id, crop=crop
    )
    bva = build_budget_vs_actual_report(farmer, start_date=start_date, end_date=end_date, crop=crop)
    harvest_recs = ((farmer.get("harvestData") or {}).get("records") or []) if isinstance(farmer.get("harvestData"), dict) else []
    filtered_harvests = [
        h for h in harvest_recs
        if _filter_by_date_and_crop(
            h.get("harvest_date"), h.get("crop_name"), h.get("allocation_id"),
            start_date=start_date, end_date=end_date, crop=crop, allocation_id=allocation_id,
        )
    ]

    # Non-PII farmer summary (omits email, mobile, password, internal DB UUID, exact GPS coordinates)
    farm_meta = {
        "farmer_name": farmer.get("name") or "Farmer",
        "district": farmer.get("district") or "",
        "state": farmer.get("state") or "",
        "season": farmer.get("season") or "",
        "total_farm_acres": farmer.get("totalFarmAcres"),
    }

    market_comparisons = []
    for s in dash["sales"]:
        ref = _reference_benchmark_price_quintal(s.get("crop_name") or "")
        actual_pq = s.get("selling_price_per_quintal")
        diff_pq = round(float(actual_pq) - float(ref["price"]), 2) if (ref and actual_pq is not None) else None
        market_comparisons.append({
            "sale_date": s.get("sale_date"),
            "crop_name": s.get("crop_name"),
            "mandi_or_buyer": s.get("mandi_name") or s.get("buyer_or_market_name"),
            "quantity_sold": f"{s.get('quantity_sold')} {s.get('quantity_unit')}",
            "actual_price_per_quintal": actual_pq,
            "selling_expenses": s.get("total_selling_expenses"),
            "net_realization": s.get("net_sale_realization"),
            "historical_reference_price": ref["price"] if ref else None,
            "historical_reference_source": ref["mandi"] if ref else "Unavailable",
            "difference_vs_historical_ref": diff_pq,
            "note": "Reference price is historical benchmark only (not a live daily mandi quote).",
        })

    return {
        "report_type": rtype,
        "title": f"AgroTech AI — {SUPPORTED_REPORT_TYPES[rtype]}",
        "generated_at": _now_iso(),
        "reporting_period": {
            "start_date": start_date or "All recorded dates",
            "end_date": end_date or "Latest",
        },
        "currency": "INR",
        "quantity_unit": "quintal",
        "farmer_summary": farm_meta,
        "overview": dash["overview"],
        "crop_performance": dash["crop_performance"],
        "harvest_records": [
            {
                "harvest_date": h.get("harvest_date"),
                "round_number": h.get("round_number"),
                "crop_name": h.get("crop_name"),
                "variety": h.get("variety") or "",
                "plot_name": h.get("plot_name") or "",
                "actual_quantity": h.get("actual_quantity"),
                "quantity_unit": h.get("quantity_unit"),
                "actual_quantity_quintals": h.get("actual_quantity_quintals"),
                "quality_grade": h.get("quality_grade"),
            }
            for h in filtered_harvests
        ],
        "sales": dash["sales"],
        "budget_vs_actual": bva,
        "market_selling_analysis": market_comparisons,
        "missing_disclosures": dash["missing_financial_items"],
        "provenance_notes": [
            "Actual Revenue, Selling Expenses, Farming Expenses, and Harvest Quantities reflect farmer-recorded transactions.",
            "Planned budgets and expected yields are displayed only as non-guaranteed estimates.",
            "Historical reference prices (where shown) are benchmark references only and must not be treated as live mandi rates.",
        ],
    }


def build_financial_report_csv(report: Dict[str, Any]) -> str:
    """Serialize structured financial report into a safe UTF-8 BOM CSV export."""
    buf = io.StringIO()
    writer = csv.writer(buf)

    def _row(cells: List[Any]) -> None:
        writer.writerow([_csv_safe_cell(c) for c in cells])

    _row([report["title"]])
    _row(["Generated At", report["generated_at"]])
    _row(["Reporting Period", f"{report['reporting_period']['start_date']} to {report['reporting_period']['end_date']}"])
    _row(["Farmer", report["farmer_summary"].get("farmer_name"), "District/State", f"{report['farmer_summary'].get('district')} {report['farmer_summary'].get('state')}".strip()])
    _row(["Currency", report["currency"], "Standard Quantity Unit", report["quantity_unit"]])
    _row([])

    ov = report["overview"]
    _row(["FARM FINANCIAL OVERVIEW"])
    _row(["Metric", "Value", "Status / Notes"])
    _row(["Total Gross Revenue", ov.get("total_gross_revenue") if ov.get("total_gross_revenue") is not None else "Unavailable", f"{ov.get('total_actual_sales_count')} actual sale(s)"])
    _row(["Total Actual Farming Expenses", ov.get("total_farming_expenses") if ov.get("total_farming_expenses") is not None else "Unavailable", "Excludes selling expenses to prevent double counting"])
    _row(["Total Selling Expenses", ov.get("total_selling_expenses") if ov.get("total_selling_expenses") is not None else "Unavailable", "Transport, commission, mandi fees & other selling costs"])
    _row(["Net Actual Profit / Loss", ov.get("net_profit_loss") if ov.get("net_profit_loss") is not None else INCOMPLETE_FINANCIAL_MESSAGE, ov.get("profit_loss_label")])
    _row(["Total Harvested (Quintals)", ov.get("total_harvested_quintals") if ov.get("total_harvested_quintals") is not None else "Unavailable", "Actual recorded harvests"])
    _row(["Total Sold (Quintals)", ov.get("total_sold_quintals"), "Actual recorded sales"])
    _row(["Remaining Unsold Stock (Quintals)", ov.get("total_unsold_quintals") if ov.get("total_unsold_quintals") is not None else "Unavailable", "Unsold recorded harvest"])
    _row([])

    _row(["CROP-WISE PROFITABILITY"])
    _row(["Crop", "Plot", "Acres", "Harvested (qtl)", "Sold (qtl)", "Unsold (qtl)", "Gross Sales (INR)", "Farming Exp (INR)", "Selling Exp (INR)", "Net P/L (INR)", "Profit/Acre (INR)", "Status"])
    for cp in report.get("crop_performance") or []:
        _row([
            cp.get("crop_name"),
            cp.get("plot_name"),
            cp.get("cultivated_acres"),
            cp.get("actual_harvested_quintals") if cp.get("actual_harvested_quintals") is not None else "N/A",
            cp.get("quantity_sold_quintals"),
            cp.get("remaining_unsold_quintals") if cp.get("remaining_unsold_quintals") is not None else "N/A",
            cp.get("gross_sales") if cp.get("gross_sales") is not None else "N/A",
            cp.get("farming_expenses") if cp.get("farming_expenses") is not None else "N/A",
            cp.get("selling_expenses") if cp.get("selling_expenses") is not None else "N/A",
            cp.get("net_profit_loss") if cp.get("net_profit_loss") is not None else INCOMPLETE_FINANCIAL_MESSAGE,
            cp.get("profit_per_acre") if cp.get("profit_per_acre") is not None else "N/A",
            cp.get("status_label"),
        ])
    _row([])

    _row(["ACTUAL CROP SALES TRANSACTIONS"])
    _row(["Sale Date", "Crop", "Plot", "Qty Sold", "Unit", "Price/Unit", "Price Unit", "Buyer/Mandi", "Gross Amount", "Selling Exp", "Net Realization"])
    for s in report.get("sales") or []:
        _row([
            s.get("sale_date"),
            s.get("crop_name"),
            s.get("plot_name"),
            s.get("quantity_sold"),
            s.get("quantity_unit"),
            s.get("actual_selling_price"),
            s.get("selling_price_unit"),
            s.get("mandi_name") or s.get("buyer_or_market_name"),
            s.get("total_sale_amount"),
            s.get("total_selling_expenses"),
            s.get("net_sale_realization"),
        ])
    _row([])

    _row(["PROVENANCE & MISSING DATA DISCLOSURES"])
    for note in report.get("provenance_notes") or []:
        _row(["Note", note])
    for miss in report.get("missing_disclosures") or []:
        _row(["Missing Data", miss])

    return "\ufeff" + buf.getvalue()


def _escape_pdf_text(text: str) -> str:
    ascii_txt = str(text or "").encode("latin-1", "replace").decode("latin-1")
    return ascii_txt.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(lines: List[str], width: int = 86) -> List[str]:
    out: List[str] = []
    for raw in lines:
        s = str(raw or "")
        if len(s) <= width:
            out.append(s)
            continue
        while len(s) > width:
            cut = s.rfind(" ", 0, width)
            if cut <= 15:
                cut = width
            out.append(s[:cut].rstrip())
            s = s[cut:].lstrip()
        if s:
            out.append(s)
    return out


def build_financial_report_pdf(report: Dict[str, Any]) -> bytes:
    """
    Generate a clean, multi-page standard PDF 1.4 document with zero external dependencies,
    including AgroTech AI header, reporting period, financials, crop table, & missing-data disclosures.
    """
    ov = report["overview"]
    fm = report["farmer_summary"]
    lines: List[str] = [
        report["title"].replace("—", "-"),
        f"Generated At: {report['generated_at']} | Currency: {report['currency']} | Unit: {report['quantity_unit']}",
        f"Reporting Period: {report['reporting_period']['start_date']} to {report['reporting_period']['end_date']}",
        f"Farmer: {fm.get('farmer_name')} | Region: {fm.get('district') or ''} {fm.get('state') or ''} | Season: {fm.get('season') or 'N/A'}",
        "-" * 84,
        "1. ACTUAL FINANCIAL SUMMARY (Farmer-Recorded Cashflows Only)",
        f"   Total Gross Revenue : {format_inr_text(ov.get('total_gross_revenue'), ascii_safe=True)} ({ov.get('total_actual_sales_count', 0)} sale(s))",
        f"   Farming Expenses    : {format_inr_text(ov.get('total_farming_expenses'), ascii_safe=True)}",
        f"   Selling Expenses    : {format_inr_text(ov.get('total_selling_expenses'), ascii_safe=True)}",
        f"   Net Profit / Loss   : {format_inr_text(ov.get('net_profit_loss'), ascii_safe=True) if ov.get('net_profit_loss') is not None else INCOMPLETE_FINANCIAL_MESSAGE}",
        f"   Status              : {ov.get('profit_loss_label')}",
        f"   Harvest / Sold / Unsold (qtl): {ov.get('total_harvested_quintals') if ov.get('total_harvested_quintals') is not None else 'N/A'} / {ov.get('total_sold_quintals', 0)} / {ov.get('total_unsold_quintals') if ov.get('total_unsold_quintals') is not None else 'N/A'}",
        "",
        "2. CROP-WISE PERFORMANCE",
    ]
    if not report.get("crop_performance"):
        lines.append("   No crop allocations found for the selected filter.")
    else:
        for cp in report["crop_performance"]:
            pl_str = format_inr_text(cp.get("net_profit_loss"), ascii_safe=True) if cp.get("net_profit_loss") is not None else INCOMPLETE_FINANCIAL_MESSAGE
            ppa_str = format_inr_text(cp.get("profit_per_acre"), ascii_safe=True) if cp.get("profit_per_acre") is not None else "N/A"
            lines.append(
                f"   * {cp.get('crop_name')} ({cp.get('cultivated_acres')} ac, {cp.get('plot_name') or 'Plot'}): "
                f"Sales={format_inr_text(cp.get('gross_sales'), ascii_safe=True)} | "
                f"FarmExp={format_inr_text(cp.get('farming_expenses'), ascii_safe=True)} | "
                f"Net P/L={pl_str} | Profit/ac={ppa_str} [{cp.get('status_label')}]"
            )

    lines.append("")
    lines.append("3. RECORDED SALES TRANSACTIONS")
    if not report.get("sales"):
        lines.append("   No actual crop sales recorded in this period.")
    else:
        for s in report["sales"][:20]:
            lines.append(
                f"   * {s.get('sale_date')} | {s.get('crop_name')} | {s.get('quantity_sold')} {s.get('quantity_unit')} @ "
                f"{format_inr_text(s.get('actual_selling_price'), ascii_safe=True)}/{s.get('selling_price_unit')} | "
                f"{s.get('mandi_name') or s.get('buyer_or_market_name')} | Net: {format_inr_text(s.get('net_sale_realization'), ascii_safe=True)}"
            )

    bva = report.get("budget_vs_actual") or {}
    if bva.get("available"):
        lines.append("")
        lines.append("4. BUDGET VS ACTUAL SPEND")
        tots = bva.get("totals") or {}
        lines.append(
            f"   Planned Investment: {format_inr_text(tots.get('planned_investment'), ascii_safe=True)} | "
            f"Actual Farming Spend: {format_inr_text(tots.get('actual_farming_expenses'), ascii_safe=True)}"
        )

    lines.append("")
    lines.append("5. DATA PROVENANCE & MISSING DISCLOSURES")
    for p in report.get("provenance_notes") or []:
        lines.append(f"   - {p}")
    for m in report.get("missing_disclosures") or []:
        lines.append(f"   ! Missing: {m}")

    wrapped = _wrap_lines(lines, width=86)
    lines_per_page = 46
    pages = [wrapped[i:i + lines_per_page] for i in range(0, max(1, len(wrapped)), lines_per_page)]

    # Build PDF objects manually
    objects: List[bytes] = []
    # 1: Catalog, 2: Pages (placeholder filled later), 3: Font Helvetica
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(b"")  # placeholder 2 0 obj
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")

    page_obj_ids: List[int] = []
    next_id = 4
    for page_lines in pages:
        content_cmds = ["BT", "/F1 9 Tf", "40 792 Td", "14 TL"]
        for idx, ln in enumerate(page_lines):
            escaped = _escape_pdf_text(ln)
            if idx == 0:
                content_cmds.append(f"({escaped}) Tj")
            else:
                content_cmds.append(f"T* ({escaped}) Tj")
        content_cmds.append("ET")
        stream_bytes = "\n".join(content_cmds).encode("latin-1", "replace")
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
            (
                f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\nendobj\n"
            ).encode("ascii")
        )

    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects[1] = f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_ids)} >>\nendobj\n".encode("ascii")

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: List[int] = []
    for obj_bytes in objects:
        offsets.append(len(pdf))
        pdf.extend(obj_bytes)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)
