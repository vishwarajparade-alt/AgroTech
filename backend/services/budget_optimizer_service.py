"""AgroTech AI — Session 4 Crop-Wise Budget Optimizer & Financial Planning Service.

Calculates crop-wise and multi-crop cultivation investment, break-even selling price,
expected revenue, potential profit/loss, and conservative/expected/optimistic scenarios
with strict agricultural & financial data integrity:

- Supports all 13 expense categories per acre or per whole crop.
- Uses verified historical 2018-19 Maharashtra Cost-C references strictly as labeled
  historical benchmarks (never presented as current local quotes).
- Never fabricates cultivation costs, yields, mandi prices, revenues, or profits.
- Avoids double-counting shared farm expenses across multi-crop plans.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from services.crop_intelligence_service import (
    parse_yield_quintals_per_acre,
    resolve_catalog_crop,
    resolve_cost_reference,
)
from services.farmer_db import parse_acreage_decimal

_TWO_DP = Decimal("0.01")

EXPENSE_CATEGORIES: List[Dict[str, str]] = [
    {"key": "seeds_planting_material", "label": "Seeds and planting material"},
    {"key": "land_preparation", "label": "Land preparation"},
    {"key": "fertilizers", "label": "Fertilizers"},
    {"key": "organic_manure", "label": "Organic manure"},
    {"key": "pesticides_protection", "label": "Pesticides and crop protection"},
    {"key": "irrigation_water", "label": "Irrigation and water"},
    {"key": "electricity_fuel", "label": "Electricity and fuel"},
    {"key": "labour", "label": "Labour"},
    {"key": "machinery_rental", "label": "Machinery and equipment rental"},
    {"key": "transportation", "label": "Transportation"},
    {"key": "packaging", "label": "Packaging"},
    {"key": "storage", "label": "Storage"},
    {"key": "other_expenses", "label": "Other expenses"},
]
EXPENSE_CATEGORY_KEYS = [c["key"] for c in EXPENSE_CATEGORIES]

# Multipliers for Conservative / Expected / Optimistic sensitivity scenarios
SCENARIO_DEFINITIONS = [
    {
        "id": "conservative",
        "label": "Conservative scenario",
        "yield_multiplier": Decimal("0.85"),
        "price_multiplier": Decimal("0.90"),
        "expense_multiplier": Decimal("1.10"),
        "assumptions": "Assumes 15% lower yield, 10% lower selling price, and 10% higher expenses than baseline.",
    },
    {
        "id": "expected",
        "label": "Expected scenario",
        "yield_multiplier": Decimal("1.00"),
        "price_multiplier": Decimal("1.00"),
        "expense_multiplier": Decimal("1.00"),
        "assumptions": "Uses supplied/reference baseline yield, expected selling price, and current expense assumptions.",
    },
    {
        "id": "optimistic",
        "label": "Optimistic scenario",
        "yield_multiplier": Decimal("1.10"),
        "price_multiplier": Decimal("1.10"),
        "expense_multiplier": Decimal("1.00"),
        "assumptions": "Assumes 10% higher yield and 10% better selling price with baseline expenses held steady.",
    },
]


def _money_dec(value: Any, *, field_name: str = "amount") -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be a valid number.") from exc
    if not dec.is_finite() or dec < Decimal("0"):
        raise HTTPException(status_code=422, detail=f"{field_name} cannot be negative.")
    return dec.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _positive_dec(value: Any, *, field_name: str = "value") -> Optional[Decimal]:
    dec = _money_dec(value, field_name=field_name)
    if dec is None:
        return None
    if dec <= Decimal("0"):
        raise HTTPException(status_code=422, detail=f"{field_name} must be greater than 0.")
    return dec


def parse_expense_date(raw_value: Any) -> str:
    """Validate and return an ISO YYYY-MM-DD payment date (defaulting to today UTC)."""
    cleaned = str(raw_value or "").strip()
    if not cleaned:
        return datetime.now(timezone.utc).date().isoformat()
    try:
        parsed = date.fromisoformat(cleaned[:10] if len(cleaned) >= 10 else cleaned)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Payment date must be a valid YYYY-MM-DD date.") from exc
    return parsed.isoformat()


def normalize_actual_expense_entry(rec: Dict[str, Any], *, crop_name: str = "", allocation_id: Optional[str] = None, fallback_idx: int = 1) -> Optional[Dict[str, Any]]:
    """Normalize and validate an actual expense entry while preserving metadata."""
    if not isinstance(rec, dict):
        return None
    amt_dec = _money_dec(rec.get("amount"), field_name=f"Actual expense #{fallback_idx}")
    if amt_dec is None or amt_dec == Decimal("0.00"):
        return None
    cat_key = str(rec.get("category") or "other_expenses").strip()
    if cat_key not in EXPENSE_CATEGORY_KEYS:
        cat_key = "other_expenses"
    qty_val = rec.get("quantity")
    qty_dec = _positive_dec(qty_val, field_name="Expense quantity") if qty_val not in (None, "") else None
    unit_val = str(rec.get("unit") or "").strip()[:32] or None
    vendor_val = str(rec.get("vendor") or "").strip()[:160]
    notes_val = str(rec.get("notes") if rec.get("notes") is not None else (rec.get("description") or "")).strip()[:300]
    paid_at = str(rec.get("paid_at") or rec.get("date") or "").strip()
    return {
        "id": str(rec.get("id") or f"act_{fallback_idx}"),
        "allocation_id": str(rec.get("allocation_id") or allocation_id or "").strip() or None,
        "crop_name": str(rec.get("crop_name") or crop_name or "").strip(),
        "category": cat_key,
        "amount": float(amt_dec),
        "paid_at": paid_at,
        "date": paid_at,
        "quantity": float(qty_dec) if qty_dec is not None else None,
        "unit": unit_val,
        "vendor": vendor_val,
        "notes": notes_val,
        "description": notes_val,
        **({"client_request_id": str(rec["client_request_id"]).strip()[:80]} if rec.get("client_request_id") else {}),
    }


def _resolve_yield_reference(
    crop_name: str,
    catalog_crop: Optional[Dict[str, Any]],
    farmer_yield_per_acre: Optional[Decimal],
) -> Dict[str, Any]:
    if farmer_yield_per_acre is not None:
        return {
            "status": "available",
            "per_acre_quintals": float(farmer_yield_per_acre),
            "range_quintals": [float(farmer_yield_per_acre), float(farmer_yield_per_acre)],
            "unit": "quintals/acre",
            "provenance": "farmer_entered",
            "note": f"Farmer-entered expected yield: {float(farmer_yield_per_acre):g} quintals/acre.",
        }

    yield_text = ((catalog_crop or {}).get("harvesting") or {}).get("expected_yield") or ""
    parsed = parse_yield_quintals_per_acre(yield_text)
    if parsed:
        low, high, raw_txt = parsed
        mid = round((low + high) / 2.0, 2)
        return {
            "status": "available",
            "per_acre_quintals": mid,
            "range_quintals": [round(low, 2), round(high, 2)],
            "unit": "quintals/acre",
            "provenance": "verified_reference",
            "note": f"Catalog reference range: {raw_txt} (midpoint {mid:g} q/acre used for indicative baseline).",
        }

    return {
        "status": "unavailable",
        "per_acre_quintals": None,
        "range_quintals": None,
        "unit": "quintals/acre",
        "provenance": "unavailable",
        "note": f"No standardized quintal/acre yield reference is connected for {crop_name}. Enter your expected yield per acre to model revenue.",
    }


def _resolve_price_reference(
    crop_name: str,
    farmer_price_per_quintal: Optional[Decimal],
    verified_market_price: Optional[Decimal],
    price_source_label: Optional[str],
) -> Dict[str, Any]:
    if farmer_price_per_quintal is not None:
        return {
            "status": "available",
            "price_per_quintal": float(farmer_price_per_quintal),
            "unit": "quintal",
            "provenance": "farmer_entered",
            "note": f"Farmer-entered expected selling price: ₹{float(farmer_price_per_quintal):,.2f}/quintal.",
        }
    if verified_market_price is not None:
        return {
            "status": "available",
            "price_per_quintal": float(verified_market_price),
            "unit": "quintal",
            "provenance": "verified_live_mandi",
            "note": price_source_label or f"Official AGMARKNET modal price reference: ₹{float(verified_market_price):,.2f}/quintal.",
        }
    return {
        "status": "unavailable",
        "price_per_quintal": None,
        "unit": "quintal",
        "provenance": "unavailable",
        "note": f"Expected selling price for {crop_name} is unavailable. Fetch live AGMARKNET mandi prices or enter an expected price per quintal.",
    }


def calculate_crop_budget(
    item: Dict[str, Any],
    *,
    state_country: Optional[str] = None,
    plot_name_lookup: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Calculate crop-wise expenses, historical comparison, revenue, break-even price, and scenarios."""
    crop_name = str(item.get("crop_name") or item.get("cropName") or "").strip()
    if not crop_name:
        raise HTTPException(status_code=422, detail="Crop name is required for budget calculation.")

    raw_acres = item.get("acres")
    if raw_acres is None:
        raise HTTPException(status_code=422, detail=f"Allocated acreage for '{crop_name}' is required and must be > 0.")
    acres_dec = parse_acreage_decimal(raw_acres, allow_zero=False)
    assert acres_dec is not None

    plot_id = str(item.get("plot_id") or item.get("plotId") or "").strip() or None
    plot_name = str(item.get("plot_name") or item.get("plotName") or "").strip() or (
        plot_name_lookup.get(plot_id, "") if plot_id and plot_name_lookup else ""
    )

    cat_crop = resolve_catalog_crop(crop_name)
    display_name = (cat_crop.get("name") if cat_crop else None) or crop_name

    # Historical Maharashtra Cost-C benchmark (strictly labeled as historical)
    hist_ref = resolve_cost_reference(display_name, cat_crop, state_country=state_country)
    hist_per_acre_dec = (
        Decimal(str(hist_ref["per_acre"])).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if hist_ref.get("per_acre") is not None
        else None
    )
    hist_total_dec = (hist_per_acre_dec * acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if hist_per_acre_dec is not None else None

    # Parse 13 expense categories in either "per_acre" or "total" input mode
    input_mode = str(item.get("expense_input_mode") or "total").strip().lower()
    if input_mode not in ("total", "per_acre"):
        raise HTTPException(status_code=422, detail="expense_input_mode must be 'total' or 'per_acre'.")

    raw_expenses = item.get("expenses") if isinstance(item.get("expenses"), dict) else {}
    breakdown: List[Dict[str, Any]] = []
    entered_total_dec = Decimal("0.00")
    entered_count = 0
    missing_categories: List[str] = []

    for cat in EXPENSE_CATEGORIES:
        key = cat["key"]
        raw_val = raw_expenses.get(key)
        val_dec = _money_dec(raw_val, field_name=cat["label"])
        if val_dec is not None:
            entered_count += 1
            if input_mode == "per_acre":
                per_acre_dec = val_dec
                total_dec = (val_dec * acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            else:
                total_dec = val_dec
                per_acre_dec = (val_dec / acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            entered_total_dec += total_dec
            breakdown.append({
                "key": key,
                "label": cat["label"],
                "per_acre": float(per_acre_dec),
                "total": float(total_dec),
                "entered": True,
                "source_type": "farmer_entered",
            })
        else:
            missing_categories.append(cat["label"])
            breakdown.append({
                "key": key,
                "label": cat["label"],
                "per_acre": None,
                "total": None,
                "entered": False,
                "source_type": "unavailable",
            })

    entered_total_dec = entered_total_dec.quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    entered_per_acre_dec = (entered_total_dec / acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if entered_count > 0 else None

    use_historical = bool(item.get("use_historical_reference", False))
    effective_total_dec: Optional[Decimal] = None
    effective_per_acre_dec: Optional[Decimal] = None
    expense_source = "unavailable"
    expense_confidence = "none"

    if entered_count > 0:
        effective_total_dec = entered_total_dec
        effective_per_acre_dec = entered_per_acre_dec
        expense_source = "farmer_entered"
        expense_confidence = "complete_quotes" if entered_count == len(EXPENSE_CATEGORIES) else "partial_quotes"
    elif use_historical and hist_total_dec is not None and hist_per_acre_dec is not None:
        effective_total_dec = hist_total_dec
        effective_per_acre_dec = hist_per_acre_dec
        expense_source = "verified_historical_reference"
        expense_confidence = "historical_reference_2018_19"

    # Optional actual expenses logged later
    raw_actuals = item.get("actual_expenses") if isinstance(item.get("actual_expenses"), list) else []
    actual_records: List[Dict[str, Any]] = []
    actual_total_dec = Decimal("0.00")
    actual_by_cat: Dict[str, Decimal] = {}
    allocation_id = str(item.get("allocation_id") or item.get("allocationId") or "").strip() or None
    for idx, rec in enumerate(raw_actuals, start=1):
        norm = normalize_actual_expense_entry(
            rec,
            crop_name=display_name,
            allocation_id=allocation_id,
            fallback_idx=idx,
        )
        if not norm:
            continue
        amt_dec = Decimal(str(norm["amount"])).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        actual_total_dec += amt_dec
        actual_by_cat[norm["category"]] = (
            actual_by_cat.get(norm["category"], Decimal("0.00")) + amt_dec
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        actual_records.append(norm)
    actual_total_dec = actual_total_dec.quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    # Category-wise and crop-level variance (Decimal arithmetic, zero fabricated budgets)
    category_variance: List[Dict[str, Any]] = []
    for cat_row in breakdown:
        ckey = cat_row["key"]
        est_dec = Decimal(str(cat_row["total"])).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if cat_row.get("entered") and cat_row.get("total") is not None else None
        act_dec = actual_by_cat.get(ckey, Decimal("0.00")).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        rem_dec = (est_dec - act_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if est_dec is not None else None
        var_dec = (act_dec - est_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if est_dec is not None else None
        if est_dec is None:
            cat_status = "unbudgeted_spend" if act_dec > Decimal("0.00") else "unavailable"
        elif act_dec > est_dec:
            cat_status = "over_budget"
        elif act_dec == Decimal("0.00"):
            cat_status = "no_actuals"
        elif act_dec == est_dec:
            cat_status = "exact"
        else:
            cat_status = "under_budget"
        category_variance.append({
            "key": ckey,
            "label": cat_row["label"],
            "estimated": float(est_dec) if est_dec is not None else None,
            "actual": float(act_dec),
            "remaining": float(rem_dec) if rem_dec is not None else None,
            "variance": float(var_dec) if var_dec is not None else None,
            "is_overspent": bool(est_dec is not None and act_dec > est_dec),
            "status": cat_status,
        })

    per_acre_actual_dec = (actual_total_dec / acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    if effective_total_dec is not None:
        rem_crop_dec = (effective_total_dec - actual_total_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        surplus_crop_dec = max(Decimal("0.00"), rem_crop_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        shortage_crop_dec = max(Decimal("0.00"), actual_total_dec - effective_total_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        is_crop_overspent = actual_total_dec > effective_total_dec
        util_pct = (
            float(((actual_total_dec / effective_total_dec) * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
            if effective_total_dec > Decimal("0.00")
            else None
        )
        crop_var_status = (
            "overspent"
            if is_crop_overspent
            else ("no_actuals" if actual_total_dec == Decimal("0.00") else "within_budget")
        )
    else:
        rem_crop_dec = None
        surplus_crop_dec = None
        shortage_crop_dec = None
        is_crop_overspent = False
        util_pct = None
        crop_var_status = "unbudgeted_actuals" if actual_total_dec > Decimal("0.00") else "no_budget"

    crop_variance = {
        "estimated_budget": float(effective_total_dec) if effective_total_dec is not None else None,
        "actual_expenses": float(actual_total_dec),
        "remaining_budget": float(rem_crop_dec) if rem_crop_dec is not None else None,
        "budget_surplus": float(surplus_crop_dec) if surplus_crop_dec is not None else None,
        "budget_shortage": float(shortage_crop_dec) if shortage_crop_dec is not None else None,
        "overspending_amount": float(shortage_crop_dec) if shortage_crop_dec is not None else None,
        "is_overspent": is_crop_overspent,
        "utilization_pct": util_pct,
        "per_acre_estimated_cost": float(effective_per_acre_dec) if effective_per_acre_dec is not None else None,
        "per_acre_actual_cost": float(per_acre_actual_dec),
        "status": crop_var_status,
        "category_variance": category_variance,
    }

    # Expected yield & selling price
    farmer_yield_dec = _positive_dec(item.get("expected_yield_per_acre"), field_name="Expected yield per acre")
    farmer_price_dec = _positive_dec(item.get("expected_price_per_quintal"), field_name="Expected selling price per quintal")
    verified_price_dec = _positive_dec(item.get("verified_market_price_per_quintal"), field_name="Verified market price")

    yield_info = _resolve_yield_reference(display_name, cat_crop, farmer_yield_dec)
    price_info = _resolve_price_reference(
        display_name,
        farmer_price_dec,
        verified_price_dec,
        item.get("verified_price_source_note"),
    )

    yield_per_acre_dec = (
        Decimal(str(yield_info["per_acre_quintals"]))
        if yield_info["status"] == "available" and yield_info["per_acre_quintals"] is not None
        else None
    )
    total_yield_dec = (yield_per_acre_dec * acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if yield_per_acre_dec is not None else None
    price_dec = (
        Decimal(str(price_info["price_per_quintal"])).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if price_info["status"] == "available" and price_info["price_per_quintal"] is not None
        else None
    )

    # Break-even selling price: total_expenses / total_expected_yield
    if effective_total_dec is not None and total_yield_dec is not None and total_yield_dec > Decimal("0"):
        break_even_dec = (effective_total_dec / total_yield_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        break_even = {
            "status": "available",
            "price_per_quintal": float(break_even_dec),
            "unit": "quintal",
            "provenance": "calculated",
            "note": f"Minimum selling price needed to cover ₹{float(effective_total_dec):,.2f} expenses across {float(total_yield_dec):,.2f} quintals expected production.",
        }
    else:
        missing_be = []
        if effective_total_dec is None:
            missing_be.append("cultivation expense total")
        if total_yield_dec is None:
            missing_be.append("expected yield per acre")
        break_even = {
            "status": "unavailable",
            "price_per_quintal": None,
            "unit": "quintal",
            "provenance": "unavailable",
            "reason": f"Cannot calculate break-even price without {' and '.join(missing_be)}.",
        }

    # Expected revenue & estimated profit (strictly gated)
    if total_yield_dec is not None and price_dec is not None:
        expected_revenue_dec = (total_yield_dec * price_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        revenue_per_acre_dec = (expected_revenue_dec / acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        expected_revenue = {
            "status": "available",
            "total": float(expected_revenue_dec),
            "per_acre": float(revenue_per_acre_dec),
            "total_yield_quintals": float(total_yield_dec),
            "provenance": "estimate",
            "note": "Expected revenue = expected yield × expected selling price; market price fluctuations may change actual realization.",
        }
    else:
        missing_rev = []
        if total_yield_dec is None:
            missing_rev.append("expected yield")
        if price_dec is None:
            missing_rev.append("expected or verified selling price")
        expected_revenue = {
            "status": "unavailable",
            "total": None,
            "per_acre": None,
            "total_yield_quintals": float(total_yield_dec) if total_yield_dec is not None else None,
            "provenance": "unavailable",
            "reason": f"Expected revenue is unavailable without {' and '.join(missing_rev)}. No revenue value is fabricated.",
        }
        expected_revenue_dec = None

    if expected_revenue_dec is not None and effective_total_dec is not None:
        est_profit_dec = (expected_revenue_dec - effective_total_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        profit_per_acre_dec = (est_profit_dec / acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        margin_pct = float(((est_profit_dec / expected_revenue_dec) * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if expected_revenue_dec > Decimal("0") else None
        estimated_profit = {
            "status": "available",
            "total": float(est_profit_dec),
            "per_acre": float(profit_per_acre_dec),
            "margin_pct": margin_pct,
            "is_loss": est_profit_dec < Decimal("0"),
            "provenance": "estimate",
            "note": "Indicative profit/loss = expected revenue − total estimated expenses. Not a guaranteed return.",
        }
    else:
        missing_prof = []
        if expected_revenue_dec is None:
            missing_prof.append("expected revenue")
        if effective_total_dec is None:
            missing_prof.append("total expenses")
        estimated_profit = {
            "status": "unavailable",
            "total": None,
            "per_acre": None,
            "margin_pct": None,
            "is_loss": None,
            "provenance": "unavailable",
            "reason": f"Estimated profit is unavailable without {' and '.join(missing_prof)}.",
        }

    # Scenarios (Conservative / Expected / Optimistic) — only when yield, price & expenses all exist
    if total_yield_dec is not None and price_dec is not None and effective_total_dec is not None:
        scenarios = []
        for sdef in SCENARIO_DEFINITIONS:
            s_yield = (total_yield_dec * sdef["yield_multiplier"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            s_price = (price_dec * sdef["price_multiplier"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            s_exp = (effective_total_dec * sdef["expense_multiplier"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            s_rev = (s_yield * s_price).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            s_prof = (s_rev - s_exp).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            scenarios.append({
                "id": sdef["id"],
                "label": sdef["label"],
                "yield_quintals": float(s_yield),
                "price_per_quintal": float(s_price),
                "expenses": float(s_exp),
                "revenue": float(s_rev),
                "profit_or_loss": float(s_prof),
                "assumptions": sdef["assumptions"],
            })
        scenarios_block = {
            "status": "available",
            "items": scenarios,
            "disclaimer": "Scenarios model sensitivity to yield, selling price, and expense variance; actual outcomes are not guaranteed.",
        }
    else:
        scenarios_block = {
            "status": "unavailable",
            "items": [],
            "reason": "Financial scenarios require expected yield, expected/verified selling price, and expense estimate.",
        }

    return {
        "crop_name": display_name,
        "crop_id": (cat_crop.get("id") if cat_crop else None) or crop_name.lower().replace(" ", "_"),
        "allocation_id": allocation_id,
        "acres": float(acres_dec),
        "plot_id": plot_id,
        "plot_name": plot_name,
        "review_required": bool(item.get("review_required", False)),
        "review_note": str(item.get("review_note") or "").strip() or None,
        "expense_input_mode": input_mode,
        "expense_source": expense_source,
        "expense_confidence": expense_confidence,
        "entered_categories_count": entered_count,
        "total_categories_count": len(EXPENSE_CATEGORIES),
        "missing_categories": missing_categories,
        "expense_breakdown": breakdown,
        "farmer_entered_total": float(entered_total_dec),
        "farmer_entered_per_acre": float(entered_per_acre_dec) if entered_per_acre_dec is not None else None,
        "total_investment": float(effective_total_dec) if effective_total_dec is not None else None,
        "per_acre_investment": float(effective_per_acre_dec) if effective_per_acre_dec is not None else None,
        "historical_reference": {
            "status": hist_ref["status"],
            "per_acre": hist_ref["per_acre"],
            "total_for_acres": float(hist_total_dec) if hist_total_dec is not None else None,
            "reference_year": hist_ref["reference_year"],
            "geographic_scope": hist_ref["geographic_scope"],
            "source_url": hist_ref["source_url"],
            "provenance": hist_ref["provenance"],
            "note": hist_ref["note"],
        },
        "actual_expenses": actual_records,
        "actual_spent_total": float(actual_total_dec),
        "variance": crop_variance,
        "yield_data": yield_info,
        "price_data": price_info,
        "break_even_price": break_even,
        "expected_revenue": expected_revenue,
        "estimated_profit": estimated_profit,
        "scenarios": scenarios_block,
    }


def calculate_multi_crop_budget(
    crops: List[Dict[str, Any]],
    *,
    shared_expenses: Optional[List[Dict[str, Any]]] = None,
    state_country: Optional[str] = None,
    plots: Optional[List[Dict[str, Any]]] = None,
    available_budget: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute multi-crop budget, plot-wise investment, shared expense deduplication & overall financial summary."""
    if not crops:
        raise HTTPException(status_code=422, detail="At least one crop with acreage > 0 is required to calculate a budget.")

    plot_lookup = {str(p.get("id")): str(p.get("plotName") or "") for p in (plots or []) if p.get("id")}
    crop_budgets = [
        calculate_crop_budget(item, state_country=state_country, plot_name_lookup=plot_lookup)
        for item in crops
    ]

    total_acres_dec = sum((Decimal(str(cb["acres"])) for cb in crop_budgets), Decimal("0.00")).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    # Shared farm expenses tracked ONCE at farm plan level (never duplicated inside per-crop rows)
    shared_items: List[Dict[str, Any]] = []
    shared_total_dec = Decimal("0.00")
    for idx, sh in enumerate(shared_expenses or [], start=1):
        if not isinstance(sh, dict):
            continue
        amt_dec = _money_dec(sh.get("amount"), field_name=f"Shared expense #{idx}")
        if amt_dec is None or amt_dec == Decimal("0.00"):
            continue
        shared_total_dec += amt_dec
        shared_items.append({
            "id": str(sh.get("id") or f"shared_{idx}"),
            "category": str(sh.get("category") or "other_expenses"),
            "label": str(sh.get("label") or f"Shared expense #{idx}").strip(),
            "amount": float(amt_dec),
            "note": str(sh.get("note") or "Counted once at whole-farm level to prevent double-counting.").strip(),
        })
    shared_total_dec = shared_total_dec.quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    all_crops_have_expenses = all(cb["total_investment"] is not None for cb in crop_budgets)
    any_crop_has_expenses = any(cb["total_investment"] is not None for cb in crop_budgets)

    crop_direct_dec = sum(
        (Decimal(str(cb["total_investment"])) for cb in crop_budgets if cb["total_investment"] is not None),
        Decimal("0.00"),
    ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    total_investment_dec = (crop_direct_dec + shared_total_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if (any_crop_has_expenses or shared_total_dec > Decimal("0")) else None
    weighted_per_acre_dec = (
        (total_investment_dec / total_acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if total_investment_dec is not None and total_acres_dec > Decimal("0")
        else None
    )

    # Plot-wise investment aggregation
    plot_totals: Dict[str, Dict[str, Any]] = {}
    for cb in crop_budgets:
        pkey = cb["plot_id"] or "_farm_level"
        pname = cb["plot_name"] or ("Unassigned / Farm-level" if not cb["plot_id"] else cb["plot_id"])
        bucket = plot_totals.setdefault(
            pkey,
            {
                "plot_id": cb["plot_id"],
                "plot_name": pname,
                "allocated_acres": Decimal("0.00"),
                "investment": Decimal("0.00"),
                "has_missing_cost": False,
                "crops": [],
            },
        )
        bucket["allocated_acres"] += Decimal(str(cb["acres"]))
        bucket["crops"].append(cb["crop_name"])
        if cb["total_investment"] is not None:
            bucket["investment"] += Decimal(str(cb["total_investment"]))
        else:
            bucket["has_missing_cost"] = True

    plot_wise_investment = [
        {
            "plot_id": b["plot_id"],
            "plot_name": b["plot_name"],
            "allocated_acres": float(b["allocated_acres"].quantize(_TWO_DP, rounding=ROUND_HALF_UP)),
            "estimated_investment": float(b["investment"].quantize(_TWO_DP, rounding=ROUND_HALF_UP)) if not b["has_missing_cost"] else None,
            "status": "complete" if not b["has_missing_cost"] else "incomplete_costs",
            "crops": b["crops"],
        }
        for b in plot_totals.values()
    ]

    actual_spent_total = sum(
        (Decimal(str(cb["actual_spent_total"])) for cb in crop_budgets),
        Decimal("0.00"),
    ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    avail_dec = _positive_dec(available_budget, field_name="Available budget") if available_budget is not None else None
    planned_shortage_dec = (
        max(Decimal("0.00"), total_investment_dec - avail_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if (total_investment_dec is not None and avail_dec is not None)
        else None
    )
    planned_surplus_dec = (
        max(Decimal("0.00"), avail_dec - total_investment_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if (total_investment_dec is not None and avail_dec is not None)
        else None
    )

    per_acre_actual_total = (
        (actual_spent_total / total_acres_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        if total_acres_dec > Decimal("0.00")
        else None
    )
    if total_investment_dec is not None:
        farm_remaining_dec = (total_investment_dec - actual_spent_total).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        farm_surplus_dec = max(Decimal("0.00"), farm_remaining_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        farm_shortage_dec = max(Decimal("0.00"), actual_spent_total - total_investment_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        farm_overspent = actual_spent_total > total_investment_dec
        farm_util_pct = (
            float(((actual_spent_total / total_investment_dec) * Decimal("100")).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
            if total_investment_dec > Decimal("0.00")
            else None
        )
        farm_variance_status = (
            "overspent"
            if farm_overspent
            else ("no_actuals" if actual_spent_total == Decimal("0.00") else "within_budget")
        )
    else:
        farm_remaining_dec = None
        farm_surplus_dec = None
        farm_shortage_dec = None
        farm_overspent = False
        farm_util_pct = None
        farm_variance_status = "unbudgeted_actuals" if actual_spent_total > Decimal("0.00") else "no_budget"

    consolidated_category_variance: List[Dict[str, Any]] = []
    for cat in EXPENSE_CATEGORIES:
        ckey = cat["key"]
        cat_est_vals = []
        cat_act_sum = Decimal("0.00")
        for cb in crop_budgets:
            cv_row = next((r for r in (cb.get("variance", {}).get("category_variance") or []) if r["key"] == ckey), None)
            if cv_row:
                cat_act_sum += Decimal(str(cv_row["actual"] or 0))
                if cv_row["estimated"] is not None:
                    cat_est_vals.append(Decimal(str(cv_row["estimated"])))
        cat_act_sum = cat_act_sum.quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        shared_cat_sum = sum(
            (Decimal(str(s["amount"])) for s in shared_items if s.get("category") == ckey),
            Decimal("0.00"),
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        est_sum = (
            (sum(cat_est_vals, Decimal("0.00")) + shared_cat_sum).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            if (cat_est_vals or shared_cat_sum > Decimal("0.00"))
            else None
        )
        rem_sum = (est_sum - cat_act_sum).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if est_sum is not None else None
        var_sum = (cat_act_sum - est_sum).quantize(_TWO_DP, rounding=ROUND_HALF_UP) if est_sum is not None else None
        if est_sum is None:
            cstatus = "unbudgeted_spend" if cat_act_sum > Decimal("0.00") else "unavailable"
        elif cat_act_sum > est_sum:
            cstatus = "over_budget"
        elif cat_act_sum == Decimal("0.00"):
            cstatus = "no_actuals"
        else:
            cstatus = "under_budget"
        consolidated_category_variance.append({
            "key": ckey,
            "label": cat["label"],
            "estimated": float(est_sum) if est_sum is not None else None,
            "estimated_crops_count": len(cat_est_vals),
            "actual": float(cat_act_sum),
            "remaining": float(rem_sum) if rem_sum is not None else None,
            "variance": float(var_sum) if var_sum is not None else None,
            "is_overspent": bool(est_sum is not None and cat_act_sum > est_sum),
            "status": cstatus,
        })

    variance_summary = {
        "estimated_farm_budget": float(total_investment_dec) if total_investment_dec is not None else None,
        "available_budget": float(avail_dec) if avail_dec is not None else None,
        "planned_budget_shortage": float(planned_shortage_dec) if planned_shortage_dec is not None else None,
        "planned_budget_surplus": float(planned_surplus_dec) if planned_surplus_dec is not None else None,
        "actual_expenses_total": float(actual_spent_total),
        "remaining_budget": float(farm_remaining_dec) if farm_remaining_dec is not None else None,
        "budget_surplus": float(farm_surplus_dec) if farm_surplus_dec is not None else None,
        "budget_shortage": float(farm_shortage_dec) if farm_shortage_dec is not None else None,
        "overspending_amount": float(farm_shortage_dec) if farm_shortage_dec is not None else None,
        "is_overspent": farm_overspent,
        "utilization_pct": farm_util_pct,
        "per_acre_estimated_cost": float(weighted_per_acre_dec) if weighted_per_acre_dec is not None else None,
        "per_acre_actual_cost": float(per_acre_actual_total) if per_acre_actual_total is not None else None,
        "overspent_crops_count": sum(1 for cb in crop_budgets if cb["variance"]["is_overspent"]),
        "flagged_for_review_count": sum(1 for cb in crop_budgets if cb.get("review_required")),
        "status": farm_variance_status,
        "category_variance": consolidated_category_variance,
    }

    # Total expected revenue strictly ONLY when ALL crops have reliable revenue
    rev_ready_count = sum(1 for cb in crop_budgets if cb["expected_revenue"]["status"] == "available")
    if rev_ready_count == len(crop_budgets):
        total_rev_dec = sum(
            (Decimal(str(cb["expected_revenue"]["total"])) for cb in crop_budgets),
            Decimal("0.00"),
        ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        total_expected_revenue = {
            "status": "available",
            "total": float(total_rev_dec),
            "ready_crops": rev_ready_count,
            "total_crops": len(crop_budgets),
            "provenance": "estimate",
        }
    else:
        total_rev_dec = None
        total_expected_revenue = {
            "status": "unavailable",
            "total": None,
            "ready_crops": rev_ready_count,
            "total_crops": len(crop_budgets),
            "provenance": "unavailable",
            "reason": f"Revenue data is complete for {rev_ready_count} of {len(crop_budgets)} crops; whole-farm revenue is not summed across incomplete crops.",
        }

    # Overall profit ONLY when ALL crops have revenue AND expenses
    if total_rev_dec is not None and all_crops_have_expenses and total_investment_dec is not None:
        overall_profit_dec = (total_rev_dec - total_investment_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        overall_estimated_profit = {
            "status": "available",
            "total": float(overall_profit_dec),
            "is_loss": overall_profit_dec < Decimal("0"),
            "provenance": "estimate",
            "note": "Whole-farm profit/loss includes shared farm expenses counted once; not a guaranteed return.",
        }
    else:
        overall_estimated_profit = {
            "status": "unavailable",
            "total": None,
            "is_loss": None,
            "provenance": "unavailable",
            "reason": "Overall estimated profit requires complete expense, yield, and selling price inputs for every crop in the plan.",
        }

    return {
        "crop_count": len(crop_budgets),
        "total_allocated_acres": float(total_acres_dec),
        "crop_direct_investment": float(crop_direct_dec) if any_crop_has_expenses else None,
        "shared_expenses": shared_items,
        "shared_farm_expenses_total": float(shared_total_dec),
        "total_farm_investment": float(total_investment_dec) if total_investment_dec is not None else None,
        "weighted_per_acre_investment": float(weighted_per_acre_dec) if weighted_per_acre_dec is not None else None,
        "all_crops_costed": all_crops_have_expenses,
        "actual_spent_total": float(actual_spent_total),
        "variance_summary": variance_summary,
        "crop_budgets": crop_budgets,
        "plot_wise_investment": plot_wise_investment,
        "total_expected_revenue": total_expected_revenue,
        "overall_estimated_profit": overall_estimated_profit,
        "disclaimer": (
            "Maharashtra 2018-19 Cost-C benchmarks are historical planning figures, not current market quotes. "
            "Revenues, profits, and scenarios are estimates based on entered/reference assumptions and are never guaranteed."
        ),
    }
