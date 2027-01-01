"""AgroTech AI — Session 10 Farm Reports, Actual Sales & Profit/Loss Analysis Router."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field

from database import is_database_configured
from routers import farmer as farmer_router
from routers.farmer import get_authenticated_farmer
from services.farm_financial_report_service import (
    SUPPORTED_REPORT_TYPES,
    build_budget_vs_actual_report,
    build_farm_financial_overview,
    build_financial_report_csv,
    build_financial_report_pdf,
    build_structured_financial_report,
    extract_crop_sales,
    validate_and_build_sale_record,
)
from services.farmer_db import db_update_farmer_profile
from services.lifecycle_report_service import (
    build_complete_lifecycle_report,
    build_lifecycle_report_csv,
    build_lifecycle_report_pdf,
)

router = APIRouter(prefix="/api/financial", tags=["financial reports"])


class CropSaleCreateRequest(BaseModel):
    allocation_id: str = Field(..., min_length=1, max_length=64)
    harvest_record_id: Optional[str] = Field(default=None, max_length=64)
    sale_date: str = Field(..., min_length=8, max_length=32)
    quantity_sold: float
    quantity_unit: str = Field(default="quintal", max_length=24)
    actual_selling_price: float
    selling_price_unit: str = Field(default="quintal", max_length=24)
    buyer_or_market_name: str = Field(..., min_length=1, max_length=160)
    mandi_name: Optional[str] = Field(default=None, max_length=140)
    transport_expenses: float = 0.0
    commission: float = 0.0
    market_fees: float = 0.0
    other_selling_expenses: float = 0.0
    notes: Optional[str] = Field(default="", max_length=500)
    client_transaction_id: Optional[str] = Field(default=None, max_length=80)
    confirmed: bool = False


class CropSaleUpdateRequest(BaseModel):
    allocation_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    harvest_record_id: Optional[str] = Field(default=None, max_length=64)
    sale_date: Optional[str] = Field(default=None, min_length=8, max_length=32)
    quantity_sold: Optional[float] = None
    quantity_unit: Optional[str] = Field(default=None, max_length=24)
    actual_selling_price: Optional[float] = None
    selling_price_unit: Optional[str] = Field(default=None, max_length=24)
    buyer_or_market_name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    mandi_name: Optional[str] = Field(default=None, max_length=140)
    transport_expenses: Optional[float] = None
    commission: Optional[float] = None
    market_fees: Optional[float] = None
    other_selling_expenses: Optional[float] = None
    notes: Optional[str] = Field(default=None, max_length=500)
    confirmed: bool = False


def _assert_my_farm_financial_access(
    farmer_obj: Dict[str, Any],
    *,
    request_mode: Optional[str] = None,
    header_mode: Optional[str] = None,
) -> None:
    pref_mode = ""
    prefs = farmer_obj.get("preferences")
    if isinstance(prefs, dict):
        pref_mode = str(prefs.get("appMode") or "").strip().lower()
    if not pref_mode:
        pref_mode = str(farmer_obj.get("appMode") or "").strip().lower()
    effective_mode = (request_mode or "").strip().lower() or (header_mode or "").strip().lower() or pref_mode
    if effective_mode == "daily_use":
        raise HTTPException(
            status_code=403,
            detail="Private farm financial and lifecycle reports are restricted to My Farm mode.",
        )


def _load_farmer_enriched(authorization: Optional[str]) -> Tuple[str, Dict[str, Any]]:
    _, user_email, farmer = get_authenticated_farmer(authorization)
    if farmer and not is_database_configured():
        farmer = farmer_router._enrich_json_profile(farmer)
    return user_email, farmer


def _mutate_sales_for_farmer(authorization: Optional[str], mutate_fn) -> Tuple[List[Dict[str, Any]], Any]:
    """Persist cropSales updates atomically across SQLite/MySQL and JSON fallback."""
    if is_database_configured():
        _, user_email, farmer = get_authenticated_farmer(authorization)
        existing = extract_crop_sales(farmer)
        next_sales, result = mutate_fn(farmer, existing)
        db_update_farmer_profile(user_email, {"cropSales": next_sales})
        return next_sales, result

    with farmer_router._JSON_FARMERS_LOCK:
        farmers, user_email, farmer = farmer_router.get_authenticated_farmer(authorization)
        enriched = farmer_router._enrich_json_profile(farmer)
        existing = extract_crop_sales(enriched)
        next_sales, result = mutate_fn(enriched, existing)
        farmer["cropSales"] = next_sales
        farmers[user_email] = farmer
        if farmer.get("mobile"):
            farmers[farmer["mobile"]] = farmer
        farmer_router.save_farmers(farmers)
        return next_sales, result


@router.get("/dashboard")
def get_financial_dashboard(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    allocation_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return farm-wide financial overview, actual sales, unsold stock, and crop-wise P/L."""
    _, farmer = _load_farmer_enriched(authorization)
    _assert_my_farm_financial_access(farmer, request_mode=mode, header_mode=x_app_mode)
    return build_farm_financial_overview(
        farmer, start_date=start_date, end_date=end_date, allocation_id=allocation_id, crop=crop
    )


@router.get("/sales")
def list_crop_sales(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    allocation_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return authenticated farmer's actual recorded crop sales filtered optionally."""
    _, farmer = _load_farmer_enriched(authorization)
    _assert_my_farm_financial_access(farmer, request_mode=mode, header_mode=x_app_mode)
    dash = build_farm_financial_overview(
        farmer, start_date=start_date, end_date=end_date, allocation_id=allocation_id, crop=crop
    )
    return {"sales": dash["sales"], "count": len(dash["sales"]), "overview": dash["overview"]}


@router.post("/sales", status_code=201)
def create_crop_sale(
    req: CropSaleCreateRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Record a confirmed actual crop sale with overselling & duplicate prevention."""
    def _mutate(farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
        entry = validate_and_build_sale_record(
            farmer=farmer,
            allocation_id=req.allocation_id,
            harvest_record_id=req.harvest_record_id,
            sale_date=req.sale_date,
            quantity_sold=req.quantity_sold,
            quantity_unit=req.quantity_unit,
            actual_selling_price=req.actual_selling_price,
            selling_price_unit=req.selling_price_unit,
            buyer_or_market_name=req.buyer_or_market_name,
            mandi_name=req.mandi_name,
            transport_expenses=req.transport_expenses,
            commission=req.commission,
            market_fees=req.market_fees,
            other_selling_expenses=req.other_selling_expenses,
            notes=req.notes,
            client_transaction_id=req.client_transaction_id,
            confirmed=req.confirmed,
        )
        return [entry, *existing], entry

    next_sales, created = _mutate_sales_for_farmer(authorization, _mutate)
    return {"status": "saved", "sale": created, "sales": next_sales, "count": len(next_sales)}


@router.put("/sales/{sale_id}")
def update_crop_sale(
    sale_id: str,
    req: CropSaleUpdateRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Correct an owned crop sale record with explicit confirmation and harvest bounds re-validation."""
    clean_id = sale_id.strip()

    def _mutate(farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
        target = next((s for s in existing if s.get("id") == clean_id), None)
        if not target:
            raise HTTPException(status_code=404, detail=f"Crop sale '{clean_id}' was not found.")

        updated = validate_and_build_sale_record(
            farmer=farmer,
            allocation_id=req.allocation_id if req.allocation_id is not None else target.get("allocation_id", ""),
            harvest_record_id=req.harvest_record_id if req.harvest_record_id is not None else target.get("harvest_record_id"),
            sale_date=req.sale_date if req.sale_date is not None else target.get("sale_date", ""),
            quantity_sold=req.quantity_sold if req.quantity_sold is not None else target.get("quantity_sold", 0),
            quantity_unit=req.quantity_unit if req.quantity_unit is not None else target.get("quantity_unit", "quintal"),
            actual_selling_price=(
                req.actual_selling_price if req.actual_selling_price is not None else target.get("actual_selling_price", 0)
            ),
            selling_price_unit=(
                req.selling_price_unit if req.selling_price_unit is not None else target.get("selling_price_unit", "quintal")
            ),
            buyer_or_market_name=(
                req.buyer_or_market_name if req.buyer_or_market_name is not None else target.get("buyer_or_market_name", "")
            ),
            mandi_name=req.mandi_name if req.mandi_name is not None else target.get("mandi_name"),
            transport_expenses=(
                req.transport_expenses if req.transport_expenses is not None else target.get("transport_expenses", 0.0)
            ),
            commission=req.commission if req.commission is not None else target.get("commission", 0.0),
            market_fees=req.market_fees if req.market_fees is not None else target.get("market_fees", 0.0),
            other_selling_expenses=(
                req.other_selling_expenses
                if req.other_selling_expenses is not None
                else target.get("other_selling_expenses", 0.0)
            ),
            notes=req.notes if req.notes is not None else target.get("notes", ""),
            client_transaction_id=target.get("client_transaction_id"),
            confirmed=req.confirmed,
            existing_sale=target,
        )
        next_sales = [updated if s.get("id") == clean_id else s for s in existing]
        return next_sales, updated

    next_sales, updated_sale = _mutate_sales_for_farmer(authorization, _mutate)
    return {"status": "updated", "sale": updated_sale, "sales": next_sales, "count": len(next_sales)}


@router.delete("/sales/{sale_id}")
def delete_crop_sale(
    sale_id: str,
    confirmed: bool = Query(default=False),
    authorization: Optional[str] = Header(default=None),
):
    """Delete an owned crop sale record with explicit confirmation."""
    if not confirmed:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Please explicitly confirm before deleting a crop sale record.",
            },
        )
    clean_id = sale_id.strip()

    def _mutate(_farmer: Dict[str, Any], existing: List[Dict[str, Any]]):
        next_sales = [s for s in existing if s.get("id") != clean_id]
        if len(next_sales) == len(existing):
            raise HTTPException(status_code=404, detail=f"Crop sale '{clean_id}' was not found.")
        return next_sales, clean_id

    next_sales, deleted_id = _mutate_sales_for_farmer(authorization, _mutate)
    return {"status": "deleted", "deleted_id": deleted_id, "sales": next_sales, "count": len(next_sales)}


@router.get("/profit-loss")
def get_profit_loss_summary(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    allocation_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """Return verified actual gross revenue, farming/selling expenses, and net profit/loss."""
    _, farmer = _load_farmer_enriched(authorization)
    dash = build_farm_financial_overview(
        farmer, start_date=start_date, end_date=end_date, allocation_id=allocation_id, crop=crop
    )
    return {
        "overview": dash["overview"],
        "crop_performance": dash["crop_performance"],
        "missing_financial_items": dash["missing_financial_items"],
    }


@router.get("/crop-performance")
def get_crop_wise_performance(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """Return allocation-level crop & plot profitability breakdown."""
    _, farmer = _load_farmer_enriched(authorization)
    dash = build_farm_financial_overview(farmer, start_date=start_date, end_date=end_date, crop=crop)
    return {
        "crop_performance": dash["crop_performance"],
        "count": len(dash["crop_performance"]),
        "missing_financial_items": dash["missing_financial_items"],
    }


@router.get("/budget-vs-actual")
def get_budget_vs_actual(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    """Compare original planned budget, revised budget, and actual recorded cultivation spending."""
    _, farmer = _load_farmer_enriched(authorization)
    return build_budget_vs_actual_report(farmer, start_date=start_date, end_date=end_date, crop=crop)


@router.get("/reports")
def get_structured_financial_report(
    report_type: str = Query(default="farm_financial"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    allocation_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return structured Report A–E JSON payload with full provenance and missing-data disclosures."""
    _, farmer = _load_farmer_enriched(authorization)
    _assert_my_farm_financial_access(farmer, request_mode=mode, header_mode=x_app_mode)
    report = build_structured_financial_report(
        farmer,
        report_type=report_type,
        start_date=start_date,
        end_date=end_date,
        allocation_id=allocation_id,
        crop=crop,
    )
    return {
        **report,
        "available_report_types": SUPPORTED_REPORT_TYPES,
    }


@router.get("/reports/export")
def export_financial_report(
    report_type: str = Query(default="farm_financial"),
    format: Literal["csv", "pdf"] = Query(default="csv"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    allocation_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Download farm financial reports (Types A–E) cleanly in CSV or PDF format."""
    _, farmer = _load_farmer_enriched(authorization)
    _assert_my_farm_financial_access(farmer, request_mode=mode, header_mode=x_app_mode)
    report = build_structured_financial_report(
        farmer,
        report_type=report_type,
        start_date=start_date,
        end_date=end_date,
        allocation_id=allocation_id,
        crop=crop,
    )
    safe_slug = f"agrotech-{report['report_type']}"
    if format == "pdf":
        pdf_bytes = build_financial_report_pdf(report)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{safe_slug}.pdf"'},
        )
    csv_text = build_financial_report_csv(report)
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_slug}.csv"'},
    )


@router.get("/lifecycle-report")
def get_complete_lifecycle_report(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    allocation_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Return the complete 24-section My Farm lifecycle & Decimal financial report."""
    user_email, farmer = _load_farmer_enriched(authorization)
    _assert_my_farm_financial_access(farmer, request_mode=mode, header_mode=x_app_mode)
    return build_complete_lifecycle_report(
        farmer,
        user_email=user_email,
        start_date=start_date,
        end_date=end_date,
        allocation_id=allocation_id,
        crop=crop,
    )


@router.get("/lifecycle-report/export")
def export_complete_lifecycle_report(
    format: Literal["pdf", "csv"] = Query(default="pdf"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    allocation_id: Optional[str] = Query(default=None),
    crop: Optional[str] = Query(default=None),
    mode: Optional[Literal["daily_use", "my_farm"]] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
    x_app_mode: Optional[str] = Header(default=None, alias="X-App-Mode"),
):
    """Export the Complete Farm Lifecycle Report in formatted multi-page PDF or CSV."""
    user_email, farmer = _load_farmer_enriched(authorization)
    _assert_my_farm_financial_access(farmer, request_mode=mode, header_mode=x_app_mode)
    report = build_complete_lifecycle_report(
        farmer,
        user_email=user_email,
        start_date=start_date,
        end_date=end_date,
        allocation_id=allocation_id,
        crop=crop,
    )
    if format == "pdf":
        pdf_bytes = build_lifecycle_report_pdf(report)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="agrotech-farm-lifecycle-report.pdf"'},
        )
    csv_text = build_lifecycle_report_csv(report)
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="agrotech-farm-lifecycle-report.csv"'},
    )
