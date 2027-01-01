"""AgroTech AI — Session 5 Crop-Specific Seasonal Planner & Daily Farming Task Engine.

Builds independent, crop-specific cultivation lifecycles and daily task schedules for
each active crop allocation without mixing tasks across plots or crops:

- Uses verified agricultural catalog data (`backend/data/crop_catalog.json`) when available.
- Tailors lifecycle stages to crop category/type (transplanted vegetables, direct-seeded
  field crops, staked/vine crops, orchards/perennials).
- Generates safe, reference-backed tasks without inventing unsafe chemical/pesticide dosages.
- Prevents duplicate tasks via deterministic `task_key` matching.
- Preserves completed/skipped task history & farmer observations across schedule recalculations.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from services.crop_intelligence_service import normalize_crop_token, resolve_catalog_crop

VALID_TASK_STATUSES = ("pending", "in_progress", "completed", "postponed", "skipped", "needs_review")
VALID_TASK_PRIORITIES = ("high", "medium", "low")


def parse_strict_iso_date(raw_value: Optional[str], *, field_name: str = "date") -> date:
    """Validate and parse strict YYYY-MM-DD dates; reject empty or malformed inputs."""
    text = (raw_value or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail=f"{field_name} is required in YYYY-MM-DD format.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise HTTPException(status_code=422, detail=f"{field_name} ('{text}') must use YYYY-MM-DD format.")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} ('{text}') is not a valid calendar date.") from exc


def _parse_duration_days(catalog_crop: Optional[Dict[str, Any]]) -> Tuple[int, str, bool]:
    """Extract duration in days from catalog duration text; return (days, label, is_perennial)."""
    if not catalog_crop:
        return 110, "Estimated 100–120 days (catalog guide unavailable)", False

    raw = str(catalog_crop.get("duration") or "")
    is_perennial = catalog_crop.get("category") == "fruit" or "perennial" in raw.casefold()
    range_match = re.search(r"(\d+)\s*(?:–|-|—|to)\s*(\d+)\s*(days?|months?)", raw, re.IGNORECASE)
    if range_match:
        low = int(range_match.group(1))
        high = int(range_match.group(2))
        unit = range_match.group(3).lower()
        avg = round((low + high) / 2.0)
        days = round(avg * 30.4) if unit.startswith("month") else avg
        return max(35, min(days, 540)), raw, is_perennial

    single_match = re.search(r"(\d+)\s*(days?|months?)", raw, re.IGNORECASE)
    if single_match:
        val = int(single_match.group(1))
        unit = single_match.group(2).lower()
        days = round(val * 30.4) if unit.startswith("month") else val
        return max(35, min(days, 540)), raw, is_perennial

    return (180 if is_perennial else 110), (raw or "Seasonal guide estimate"), is_perennial


def _is_transplanted_crop(crop_name: str, catalog_crop: Optional[Dict[str, Any]]) -> bool:
    sowing_time = str(((catalog_crop or {}).get("sowing") or {}).get("time") or "").casefold()
    sowing_method = str(((catalog_crop or {}).get("sowing") or {}).get("method") or "").casefold()
    token = normalize_crop_token(crop_name)
    if any(w in sowing_time or w in sowing_method for w in ("nursery", "transplant")):
        return True
    return token in {"onion", "tomato", "brinjal", "cabbage", "cauliflower", "green chilli", "capsicum"}


def _needs_staking_or_pruning(crop_name: str, catalog_crop: Optional[Dict[str, Any]]) -> bool:
    token = normalize_crop_token(crop_name)
    text = str(catalog_crop or "").casefold()
    if token in {"tomato", "grapes", "pomegranate", "bottle gourd", "bitter gourd", "cucumber", "capsicum", "dragon fruit"}:
        return True
    return "stak" in text or "trellis" in text or "prun" in text


def generate_crop_lifecycle(
    crop_name: str,
    sowing_date: date,
    *,
    catalog_crop: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], int, str]:
    """Generate crop-specific cultivation lifecycle stages (never one rigid template)."""
    cat = catalog_crop or resolve_catalog_crop(crop_name)
    duration_days, duration_label, is_perennial = _parse_duration_days(cat)
    transplanted = _is_transplanted_crop(crop_name, cat)
    staked_or_pruned = _needs_staking_or_pruning(crop_name, cat)
    category = (cat or {}).get("category") or "field_crop"

    def stage_entry(sid: str, name: str, start_off: int, end_off: int, goal: str) -> Dict[str, Any]:
        s_dt = sowing_date + timedelta(days=start_off)
        e_dt = sowing_date + timedelta(days=max(start_off, end_off))
        return {
            "id": sid,
            "name": name,
            "day_start": start_off,
            "day_end": max(start_off, end_off),
            "start_date": s_dt.isoformat(),
            "end_date": e_dt.isoformat(),
            "goal": goal,
        }

    stages: List[Dict[str, Any]] = []
    if is_perennial and category == "fruit":
        stages.append(stage_entry("orchard_prep", "Pre-Flowering & Basin Preparation", -10, -1, "Clean orchard basins, check drip lines, and prepare balanced organic nutrition."))
        stages.append(stage_entry("flowering_set", "Flowering & Fruit Set", 0, round(duration_days * 0.25), "Protect pollination, avoid water stress, and monitor blossom insects."))
        if staked_or_pruned:
            stages.append(stage_entry("canopy_training", "Canopy Training & Pruning Care", round(duration_days * 0.25) + 1, round(duration_days * 0.45), "Manage canopy airflow and support fruiting branches."))
        stages.append(stage_entry("fruit_growth", "Fruit Sizing & Development", round(duration_days * 0.45) + 1, round(duration_days * 0.80), "Maintain even soil moisture and scout fruits weekly."))
        stages.append(stage_entry("maturity", "Fruit Maturity & Quality Check", round(duration_days * 0.80) + 1, max(duration_days - 5, round(duration_days * 0.92)), "Monitor fruit colour, brix/sugar or size maturity indicators."))
        stages.append(stage_entry("harvest_ready", "Harvest Readiness & Picking", max(duration_days - 4, round(duration_days * 0.92) + 1), duration_days, "Begin selective picking at recommended maturity."))
        return stages, duration_days, duration_label

    if transplanted:
        stages.append(stage_entry("land_prep", "Land Preparation & Bed Making", -10, -4, "Plough, harrow, level raised beds/ridges, and incorporate compost."))
        stages.append(stage_entry("seed_nursery", "Seed Treatment & Nursery Care", -3, -1, "Select certified seed/seedlings and treat safely before transplanting."))
        stages.append(stage_entry("transplanting", "Transplanting & Root Establishment", 0, 12, "Transplant healthy seedlings with light irrigation to minimize shock."))
        stages.append(stage_entry("vegetative", "Vegetative Growth & Interculture", 13, round(duration_days * 0.42), "Manage early weeds, soil aeration, and balanced nutrition."))
        if staked_or_pruned:
            stages.append(stage_entry("staking_support", "Staking / Trailing & Canopy Care", round(duration_days * 0.30), round(duration_days * 0.55), "Install stakes/trellis and remove diseased lower leaves."))
        stages.append(stage_entry("reproductive", "Flowering / Bulb or Head Initiation", round(duration_days * 0.42) + 1, round(duration_days * 0.72), "Protect critical moisture stage and intensify pest/disease monitoring."))
        stages.append(stage_entry("maturity", "Maturation & Pre-Harvest Curing", round(duration_days * 0.72) + 1, duration_days - 6, "Inspect bulb/fruit development and stop excess late water."))
        stages.append(stage_entry("harvest_ready", "Harvest Readiness", max(1, duration_days - 5), duration_days, "Confirm maturity indicators before first picking or lifting."))
        return stages, duration_days, duration_label

    # Direct-seeded field crops, cereals, pulses & oilseeds
    stages.append(stage_entry("land_prep", "Land Preparation", -10, -3, "Fine tilth preparation, field levelling, and drainage channel check."))
    stages.append(stage_entry("seed_treatment", "Seed Selection & Treatment", -2, -1, "Verify seed germination (>80%) and safe seed treatment before sowing."))
    stages.append(stage_entry("sowing", "Sowing & Basal Nutrition", 0, 2, "Sow at recommended depth and row spacing into moist soil."))
    stages.append(stage_entry("germination", "Germination & Seedling Emergence", 3, 14, "Check emergence uniformity, fill gaps if severe, and avoid crusting."))
    stages.append(stage_entry("vegetative", "Vegetative Growth & Weed Control", 15, round(duration_days * 0.42), "Keep crop weed-free during critical early competition window."))
    if staked_or_pruned:
        stages.append(stage_entry("vine_support", "Trellis / Trailing Management", round(duration_days * 0.28), round(duration_days * 0.55), "Train vines on trellis/bower to keep fruits off wet soil."))
    stages.append(stage_entry("flowering", "Flowering / Pod or Ear Initiation", round(duration_days * 0.42) + 1, round(duration_days * 0.65), "Prevent moisture stress during flowering and scout for sucking pests."))
    stages.append(stage_entry("grain_pod_dev", "Pod / Grain Filling", round(duration_days * 0.65) + 1, round(duration_days * 0.88), "Maintain root-zone moisture until grain/pod filling completes."))
    stages.append(stage_entry("maturity", "Physiological Maturity", round(duration_days * 0.88) + 1, max(duration_days - 5, round(duration_days * 0.94)), "Leaves/pods yellow; inspect grain moisture and avoid unnecessary irrigation."))
    stages.append(stage_entry("harvest_ready", "Harvest Readiness", max(1, duration_days - 4), duration_days, "Check harvest indicators and weather window before harvesting."))
    return stages, duration_days, duration_label


def _stage_for_offset(stages: List[Dict[str, Any]], day_offset: int) -> str:
    for st in stages:
        if st["day_start"] <= day_offset <= st["day_end"]:
            return st["name"]
    return stages[0]["name"] if day_offset < 0 else stages[-1]["name"]


def _parse_critical_stage_offsets(catalog_crop: Optional[Dict[str, Any]], duration_days: int) -> List[Tuple[int, str]]:
    out: List[Tuple[int, str]] = []
    stages = ((catalog_crop or {}).get("water") or {}).get("critical_stages") or []
    for raw in stages:
        txt = str(raw or "")
        m_range = re.search(r"(\d{1,3})\s*(?:–|-|—|to)\s*(\d{1,3})\s*(?:DAS|days?)", txt, re.IGNORECASE)
        if m_range:
            off = round((int(m_range.group(1)) + int(m_range.group(2))) / 2)
        else:
            m_single = re.search(r"(\d{1,3})\s*(?:DAS|days?)", txt, re.IGNORECASE)
            off = int(m_single.group(1)) if m_single else None
        if off is not None and 3 <= off <= duration_days - 2:
            out.append((off, txt))
    return out


def generate_crop_tasks(
    allocation: Dict[str, Any],
    sowing_date: date,
    *,
    location: Optional[str] = None,
    irrigation_method: Optional[str] = None,
    soil_type: Optional[str] = None,
    water_availability: Optional[str] = None,
    expected_harvest_date: Optional[str] = None,
    actual_weather: Optional[Dict[str, Any]] = None,
    weather_forecast: Optional[List[Dict[str, Any]]] = None,
    weather_source: Optional[str] = None,
    weather_fetched_at: Optional[str] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Generate an independent seasonal planner + deduplicated daily/lifecycle tasks for one allocation."""
    alloc_id = str(allocation.get("id") or allocation.get("allocation_id") or "").strip()
    if not alloc_id:
        raise HTTPException(status_code=422, detail="Crop allocation id is required for a seasonal planner.")

    crop_name = str(allocation.get("cropName") or allocation.get("crop_name") or "").strip()
    if not crop_name:
        raise HTTPException(status_code=422, detail="Crop name is required to build a seasonal planner.")

    variety = str(allocation.get("variety") or "").strip()
    acres = allocation.get("allocatedAcres") or allocation.get("acres")
    plot_id = str(allocation.get("plotId") or allocation.get("plot_id") or "").strip() or None
    plot_name = str(allocation.get("plotName") or allocation.get("plot_name") or "").strip()
    season = str(allocation.get("season") or "").strip()
    irr = str(irrigation_method or allocation.get("irrigationMethod") or allocation.get("irrigationInfo") or "").strip()
    soil_clean = str(soil_type or allocation.get("soilType") or allocation.get("soilNotes") or "").strip()
    water_clean = str(water_availability or "").strip()
    cat = resolve_catalog_crop(crop_name)
    display_name = (cat.get("name") if cat else None) or crop_name

    stages, duration_days, duration_label = generate_crop_lifecycle(display_name, sowing_date, catalog_crop=cat)
    sowing_iso = sowing_date.isoformat()
    farmer_harvest_raw = str(expected_harvest_date or allocation.get("expectedHarvestDate") or "").strip()
    farmer_harvest_iso = (
        parse_strict_iso_date(farmer_harvest_raw, field_name="expected_harvest_date").isoformat()
        if farmer_harvest_raw
        else None
    )
    harvest_start = (sowing_date + timedelta(days=max(1, duration_days - 5))).isoformat()
    harvest_end = farmer_harvest_iso or (sowing_date + timedelta(days=duration_days)).isoformat()
    harvest_estimate_source = (
        "farmer_entered"
        if farmer_harvest_iso
        else ("verified_catalog_duration_estimate" if cat else "agronomic_duration_estimate")
    )

    soil_prep = ((cat or {}).get("soil") or {}).get("preparation") or "Deep plough and harrow to prepare a clean, well-drained seedbed."
    soil_drain = ((cat or {}).get("soil") or {}).get("drainage") or "Check field levelling and drainage channels."
    seed_rate = ((cat or {}).get("sowing") or {}).get("seed_rate") or ""
    sowing_method = ((cat or {}).get("sowing") or {}).get("method") or ""
    spacing = ((cat or {}).get("sowing") or {}).get("spacing") or ""
    water_method = ((cat or {}).get("water") or {}).get("method") or irr or "Check soil moisture before irrigation."
    fert_basal = ((cat or {}).get("fertilizer") or {}).get("basal") or "Apply basal nutrients based on a recent soil test and KVK advisory."
    fert_top = ((cat or {}).get("fertilizer") or {}).get("top_dressing") or "Split top-dressing only at active growth when soil moisture is sufficient."
    fert_org = ((cat or {}).get("fertilizer") or {}).get("organic") or "Incorporate well-decomposed FYM/compost before sowing."
    pest_doc = (cat or {}).get("pest_disease") or {}
    pests = [p.get("name") for p in (pest_doc.get("pests") or []) if isinstance(p, dict) and p.get("name")]
    diseases = [d.get("name") for d in (pest_doc.get("diseases") or []) if isinstance(d, dict) and d.get("name")]
    harvest_ind = ((cat or {}).get("harvesting") or {}).get("indicators") or "Inspect physiological maturity signs before harvesting."

    # Separate Actual Observed Weather vs Forecast Advisory cleanly (never fabricate recommendations)
    rain_alert = None
    heat_alert = None
    observed_note = None
    observed_summary: Optional[Dict[str, Any]] = None
    if isinstance(actual_weather, dict) and (actual_weather.get("temp") is not None or actual_weather.get("condition")):
        observed_summary = {
            "temp": actual_weather.get("temp"),
            "humidity": actual_weather.get("humidity"),
            "precipitation": actual_weather.get("precipitation"),
            "condition": actual_weather.get("condition"),
            "provenance": "actual_observed",
        }
        if actual_weather.get("precipitation") and float(actual_weather.get("precipitation") or 0) > 0:
            observed_note = f"Observed current precipitation ({actual_weather.get('precipitation')} mm): confirm soil drainage before irrigating or spraying."

    forecast_summary: Optional[Dict[str, Any]] = None
    if isinstance(weather_forecast, list) and weather_forecast:
        rainy_days = [d.get("day") for d in weather_forecast if (d.get("rain") or 0) >= 65 or (d.get("rainfallMm") or 0) >= 12]
        hot_days = [d.get("day") for d in weather_forecast if (d.get("temp") or 0) >= 38]
        if rainy_days:
            rain_alert = f"Forecast advisory (not guaranteed): higher rain chance around {', '.join(str(x) for x in rainy_days[:2])}; verify local moisture & drainage before irrigating or spraying."
        if hot_days:
            heat_alert = f"Forecast advisory (not guaranteed): >=38°C heat expected around {', '.join(str(x) for x in hot_days[:2])}; prefer cooler morning/evening hours for field work."
        forecast_summary = {
            "days_count": len(weather_forecast),
            "rain_alert": rain_alert,
            "heat_alert": heat_alert,
            "provenance": "forecast_advisory",
        }

    weather_context = {
        "status": "available" if (observed_summary or forecast_summary) else "unavailable",
        "source": (weather_source or "").strip() or ("Client weather snapshot" if (observed_summary or forecast_summary) else "Not connected"),
        "fetched_at": (weather_fetched_at or "").strip() or None,
        "observed_current": observed_summary,
        "forecast_advisory": forecast_summary,
        "uncertainty_note": (
            "Weather forecasts are short-range advisories and may shift; verify field moisture on-site before irrigation or spraying."
            if forecast_summary
            else "No weather forecast was connected when this planner was generated; no weather-based instructions were fabricated."
        ),
    }

    raw_templates: List[Dict[str, Any]] = [
        {
            "slug": "land_prep",
            "offset_start": -7,
            "offset_end": -3,
            "title": f"Land preparation & soil check ({display_name})",
            "task_type": "land_preparation",
            "priority": "high",
            "description": f"{soil_prep} {soil_drain}",
            "provenance": "verified_reference" if cat else "estimate",
        },
        {
            "slug": "organic_manure",
            "offset_start": -5,
            "offset_end": -2,
            "title": f"Soil moisture & organic matter incorporation",
            "task_type": "soil_monitoring",
            "priority": "medium",
            "description": f"{fert_org} Verify soil moisture is workable before field equipment enters.",
            "provenance": "verified_reference" if cat else "estimate",
        },
        {
            "slug": "seed_readiness",
            "offset_start": -2,
            "offset_end": -1,
            "title": f"Verify seed / planting material & safe seed check",
            "task_type": "sowing",
            "priority": "high",
            "description": f"Use certified seed{f' ({seed_rate})' if seed_rate else ''}. Check germination (>=80%); confirm any seed treatment directly with your district KVK (no unverified chemical dosage is prescribed here).",
            "provenance": "verified_reference" if cat else "estimate",
        },
        {
            "slug": "sowing_basal",
            "offset_start": 0,
            "offset_end": 1,
            "title": f"Execute sowing / planting & basal nutrition",
            "task_type": "sowing",
            "priority": "high",
            "description": f"{f'Method: {sowing_method}. ' if sowing_method else ''}{f'Spacing: {spacing}. ' if spacing else ''}{fert_basal} Base exact fertilizer quantities strictly on your soil test and local KVK advice.",
            "provenance": "verified_reference" if cat else "estimate",
        },
        {
            "slug": "establishment_inspection",
            "offset_start": 7,
            "offset_end": 10,
            "title": f"Emergence & establishment field walk",
            "task_type": "crop_observation",
            "priority": "high",
            "description": f"Inspect crop stand uniformity across {plot_name or 'the plot'}, check root-zone moisture, and identify gaps or waterlogging early.",
            "provenance": "estimate",
        },
        {
            "slug": "weed_management",
            "offset_start": 20,
            "offset_end": 25,
            "title": f"Early weed management & interculture",
            "task_type": "weed_management",
            "priority": "high",
            "description": "Remove early-season weeds mechanically or by hand hoeing while weeds are young; consult your KVK before using any crop-specific herbicide.",
            "provenance": "estimate",
        },
        {
            "slug": "top_dressing_check",
            "offset_start": min(30, max(15, round(duration_days * 0.25))),
            "offset_end": min(35, max(18, round(duration_days * 0.28))),
            "title": f"Fertilizer split-dose & nutrient check",
            "task_type": "fertilizer",
            "priority": "medium",
            "description": f"{fert_top} Confirm exact nutrient quantity from your soil health card or KVK before application.",
            "provenance": "verified_reference" if cat else "estimate",
        },
        {
            "slug": "pest_scouting_mid",
            "offset_start": max(25, round(duration_days * 0.38)),
            "offset_end": max(28, round(duration_days * 0.42)),
            "title": f"Pest & disease field scouting ({display_name})",
            "task_type": "pest_disease_monitoring",
            "priority": "high",
            "description": (
                f"Scout representative plants for {', '.join((pests + diseases)[:4])}. Inspect underside of leaves and use threshold-based IPM; never apply unverified pesticide dosages."
                if (pests or diseases)
                else "Scout leaves, stems, and roots for insects, spots, or wilting. Record observations or use Disease Detection before any spray."
            ),
            "provenance": "verified_reference" if (pests or diseases) else "estimate",
        },
    ]

    if _needs_staking_or_pruning(display_name, cat):
        st_day = max(25, round(duration_days * 0.30))
        raw_templates.append({
            "slug": "pruning_staking",
            "offset_start": st_day,
            "offset_end": st_day + 4,
            "title": f"Canopy pruning / staking support ({display_name})",
            "task_type": "pruning_staking",
            "priority": "medium",
            "description": "Support plants with clean stakes/trellis and remove damaged basal leaves to improve airflow and reduce fungal rot.",
            "provenance": "verified_reference" if cat else "estimate",
        })

    # Add catalog critical water stages without duplicating the exact same day
    critical_offsets = _parse_critical_stage_offsets(cat, duration_days)
    if critical_offsets:
        for idx, (off, st_txt) in enumerate(critical_offsets[:4], start=1):
            raw_templates.append({
                "slug": f"critical_irrigation_{idx}",
                "offset_start": off,
                "offset_end": min(duration_days - 2, off + 2),
                "title": f"Critical moisture stage check: {st_txt.split('(')[0].strip()}",
                "task_type": "irrigation",
                "priority": "high",
                "description": f"Stage: {st_txt}. Method: {water_method}. Inspect root-zone moisture and local rainfall before running irrigation.",
                "provenance": "verified_reference",
            })
    else:
        irr_off = max(20, round(duration_days * 0.48))
        raw_templates.append({
            "slug": "flowering_irrigation",
            "offset_start": irr_off,
            "offset_end": irr_off + 3,
            "title": f"Flowering / fruiting moisture & irrigation check",
            "task_type": "irrigation",
            "priority": "high",
            "description": f"Avoid moisture stress during reproductive development ({water_method}). Check soil moisture before irrigating.",
            "provenance": "estimate",
        })

    raw_templates.extend([
        {
            "slug": "soil_health_check",
            "offset_start": max(35, round(duration_days * 0.65)),
            "offset_end": max(38, round(duration_days * 0.68)),
            "title": f"Mid-late soil drainage & crop vigour inspection",
            "task_type": "field_inspection",
            "priority": "medium",
            "description": "Walk the field to evaluate pod/fruit/grain fill, check for nutrient deficiency signs, and prevent water stagnation.",
            "provenance": "estimate",
        },
        {
            "slug": "harvest_readiness",
            "offset_start": max(duration_days - 5, 1),
            "offset_end": duration_days,
            "title": f"Harvest maturity check & harvest planning ({display_name})",
            "task_type": "harvest",
            "priority": "high",
            "description": f"{harvest_ind} Calendar end ({harvest_end}) is an estimate ({duration_label}); harvest based on actual crop maturity and dry weather.",
            "provenance": "verified_reference" if cat else "estimate",
        },
    ])

    tasks: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for tpl in raw_templates:
        t_key = f"{alloc_id}::{tpl['slug']}"
        if t_key in seen_keys:
            continue
        seen_keys.add(t_key)
        rec_start = sowing_date + timedelta(days=int(tpl["offset_start"]))
        rec_end = sowing_date + timedelta(days=max(int(tpl["offset_start"]), int(tpl["offset_end"])))
        mid_off = round((int(tpl["offset_start"]) + int(tpl["offset_end"])) / 2)
        stage_name = _stage_for_offset(stages, mid_off)

        weather_note = ""
        weather_note_type = None
        if tpl["task_type"] in ("irrigation", "pest_disease_monitoring", "harvest", "sowing"):
            if rain_alert or heat_alert:
                weather_note = rain_alert or heat_alert or ""
                weather_note_type = "forecast_advisory"
            elif observed_note:
                weather_note = f"Actual observed weather: {observed_note}"
                weather_note_type = "actual_observed"

        tasks.append({
            "id": f"task_{uuid.uuid4().hex[:10]}",
            "task_key": t_key,
            "allocation_id": alloc_id,
            "crop_name": display_name,
            "variety": variety,
            "plot_id": plot_id,
            "plot_name": plot_name,
            "allocated_acres": acres,
            "title": tpl["title"],
            "task_type": tpl["task_type"],
            "description": tpl["description"],
            "recommended_date": rec_start.isoformat(),
            "recommended_end_date": rec_end.isoformat(),
            "growth_stage": stage_name,
            "priority": tpl["priority"],
            "status": "pending",
            "source": "crop_catalog_reference" if tpl["provenance"] == "verified_reference" else "agronomic_lifecycle_estimate",
            "provenance": tpl["provenance"],
            "weather_note": weather_note,
            "weather_note_type": weather_note_type,
            "completion_notes": "",
            "completed_at": None,
            "postponed_from": None,
            "skip_reason": "",
            "observations": [],
            "updated_at": now_iso,
        })

    tasks.sort(key=lambda x: (x["recommended_date"], x["priority"] != "high"))

    planner = {
        "allocation_id": alloc_id,
        "crop_id": (cat.get("id") if cat else None) or normalize_crop_token(display_name).replace(" ", "_"),
        "crop_name": display_name,
        "variety": variety,
        "allocated_acres": acres,
        "plot_id": plot_id,
        "plot_name": plot_name,
        "sowing_date": sowing_iso,
        "current_growth_stage": str(allocation.get("currentGrowthStage") or "").strip() or stages[0]["name"],
        "location": (location or "").strip(),
        "season": season,
        "irrigation_method": irr,
        "soil_type": soil_clean,
        "water_availability": water_clean,
        "duration_days": duration_days,
        "duration_label": duration_label,
        "expected_harvest_start": harvest_start,
        "expected_harvest_end": harvest_end,
        "expected_harvest_source": harvest_estimate_source,
        "weather_context": weather_context,
        "stages": stages,
        "in_catalog": bool(cat),
        "updated_at": now_iso,
    }
    return planner, tasks


def recalculate_allocation_tasks(
    existing_tasks: List[Dict[str, Any]],
    allocation: Dict[str, Any],
    new_sowing_date: date,
    *,
    location: Optional[str] = None,
    irrigation_method: Optional[str] = None,
    soil_type: Optional[str] = None,
    water_availability: Optional[str] = None,
    expected_harvest_date: Optional[str] = None,
    current_growth_stage: Optional[str] = None,
    actual_weather: Optional[Dict[str, Any]] = None,
    weather_forecast: Optional[List[Dict[str, Any]]] = None,
    weather_source: Optional[str] = None,
    weather_fetched_at: Optional[str] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
    """Safely recalculate pending schedule dates when sowing_date/stage changes while keeping completed & custom history."""
    alloc_id = str(allocation.get("id") or allocation.get("allocation_id") or "").strip()
    updated_alloc = {
        **allocation,
        **({"currentGrowthStage": current_growth_stage} if current_growth_stage else {}),
    }
    new_planner, fresh_generated = generate_crop_tasks(
        updated_alloc,
        new_sowing_date,
        location=location,
        irrigation_method=irrigation_method,
        soil_type=soil_type,
        water_availability=water_availability,
        expected_harvest_date=expected_harvest_date,
        actual_weather=actual_weather,
        weather_forecast=weather_forecast,
        weather_source=weather_source,
        weather_fetched_at=weather_fetched_at,
    )

    new_crop_tok = normalize_crop_token(new_planner["crop_name"])
    alloc_existing = [t for t in existing_tasks if t.get("allocation_id") == alloc_id]
    other_tasks = [t for t in existing_tasks if t.get("allocation_id") != alloc_id]

    existing_by_key: Dict[str, Dict[str, Any]] = {}
    preserved_tasks: List[Dict[str, Any]] = []
    preserved_keys: set[str] = set()
    preserved_completed = 0
    preserved_crop_change_review = 0
    shifted_count = 0

    for t in alloc_existing:
        t_crop_tok = normalize_crop_token(str(t.get("crop_name") or ""))
        crop_mismatch = bool(t_crop_tok and new_crop_tok and t_crop_tok != new_crop_tok)
        is_custom = t.get("task_type") == "custom" or t.get("source") == "farmer_custom"
        is_finished = t.get("status") in ("completed", "skipped")
        is_in_progress = t.get("status") == "in_progress"
        is_needs_review = t.get("status") == "needs_review"

        if crop_mismatch:
            # Never silently transfer old-crop tasks to the newly approved crop!
            if is_finished or is_needs_review or t.get("status") in ("pending", "postponed", "in_progress"):
                preserved_copy = {
                    **t,
                    "task_key": None,
                    "status": t.get("status") if is_finished else "needs_review",
                    "crop_change_preserved": True,
                }
                preserved_tasks.append(preserved_copy)
                if is_finished and t.get("status") == "completed":
                    preserved_completed += 1
                else:
                    preserved_crop_change_review += 1
            continue

        if is_custom or is_finished or is_in_progress:
            preserved_tasks.append(t)
            if t.get("task_key"):
                preserved_keys.add(str(t["task_key"]))
            if t.get("status") == "completed":
                preserved_completed += 1
        elif t.get("task_key"):
            existing_by_key[str(t["task_key"])] = t

    rebuilt_tasks: List[Dict[str, Any]] = list(preserved_tasks)
    for gen in fresh_generated:
        key = str(gen["task_key"])
        if key in preserved_keys:
            # Already in progress, completed, or skipped — NEVER duplicate or overwrite!
            continue
        prev = existing_by_key.get(key)
        if prev:
            if prev.get("recommended_date") != gen["recommended_date"]:
                shifted_count += 1
            rebuilt_tasks.append({
                **prev,
                "title": gen["title"],
                "description": gen["description"],
                "recommended_date": gen["recommended_date"],
                "recommended_end_date": gen["recommended_end_date"],
                "growth_stage": gen["growth_stage"],
                "weather_note": gen["weather_note"],
                "weather_note_type": gen.get("weather_note_type"),
                "updated_at": gen["updated_at"],
            })
        else:
            rebuilt_tasks.append(gen)

    rebuilt_tasks.sort(key=lambda x: (x.get("recommended_date") or "", x.get("priority") != "high"))
    all_tasks = other_tasks + rebuilt_tasks
    explanation = {
        "allocation_id": alloc_id,
        "crop_name": new_planner["crop_name"],
        "new_sowing_date": new_planner["sowing_date"],
        "new_growth_stage": new_planner["current_growth_stage"],
        "shifted_future_tasks": shifted_count,
        "preserved_completed_tasks": preserved_completed,
        "preserved_crop_change_review_tasks": preserved_crop_change_review,
        "total_tasks_for_crop": len(rebuilt_tasks),
        "summary": (
            f"Recalculated {shifted_count} pending task date(s) for {new_planner['crop_name']} "
            f"from sowing date {new_planner['sowing_date']} while preserving {preserved_completed} completed task record(s) "
            f"and {preserved_crop_change_review} prior-crop review task(s) without duplication."
        ),
    }
    return new_planner, all_tasks, explanation


def build_tasks_dashboard_summary(
    planners_map: Dict[str, Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    *,
    reference_date: Optional[str] = None,
    allocation_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Partition tasks into Today / Weekly / Overdue / Upcoming / In Progress / Needs Review / Completed / Skipped and multi-crop calendar."""
    if reference_date:
        ref_dt = parse_strict_iso_date(reference_date, field_name="reference_date")
    else:
        ref_dt = datetime.now(timezone.utc).date()
    ref_iso = ref_dt.isoformat()
    week_end_iso = (ref_dt + timedelta(days=6)).isoformat()
    cal_end_iso = (ref_dt + timedelta(days=13)).isoformat()

    filtered_tasks = [
        t for t in tasks
        if not allocation_filter or t.get("allocation_id") == allocation_filter
    ]

    today_tasks: List[Dict[str, Any]] = []
    weekly_tasks: List[Dict[str, Any]] = []
    overdue_tasks: List[Dict[str, Any]] = []
    upcoming_tasks: List[Dict[str, Any]] = []
    in_progress_tasks: List[Dict[str, Any]] = []
    needs_review_tasks: List[Dict[str, Any]] = []
    completed_tasks: List[Dict[str, Any]] = []
    skipped_tasks: List[Dict[str, Any]] = []

    calendar_buckets: Dict[str, List[Dict[str, Any]]] = {}

    for t in filtered_tasks:
        status = t.get("status") or "pending"
        if status == "completed":
            completed_tasks.append(t)
            continue
        if status == "skipped":
            skipped_tasks.append(t)
            continue
        if status == "needs_review":
            needs_review_tasks.append(t)

        start_d = str(t.get("recommended_date") or "")
        end_d = str(t.get("recommended_end_date") or start_d)
        is_overdue = bool(start_d and end_d < ref_iso and status != "needs_review")
        task_view = {**t, "is_overdue": is_overdue}

        if status == "in_progress":
            in_progress_tasks.append(task_view)

        if start_d and start_d <= week_end_iso and end_d >= ref_iso and status != "needs_review":
            weekly_tasks.append(task_view)

        if start_d and start_d <= cal_end_iso and end_d >= ref_iso and status != "needs_review":
            bucket_day = max(ref_iso, start_d)
            calendar_buckets.setdefault(bucket_day, []).append(task_view)

        if status == "needs_review":
            continue
        if not start_d:
            upcoming_tasks.append(task_view)
        elif end_d < ref_iso:
            overdue_tasks.append(task_view)
        elif start_d <= ref_iso <= end_d:
            today_tasks.append(task_view)
        else:
            upcoming_tasks.append(task_view)

    completed_tasks.sort(key=lambda x: str(x.get("completed_at") or x.get("updated_at") or ""), reverse=True)
    calendar_days = [
        {"date": d, "tasks": calendar_buckets[d]}
        for d in sorted(calendar_buckets.keys())
    ]

    crop_progress: List[Dict[str, Any]] = []
    for alloc_id, planner in planners_map.items():
        alloc_tasks = [t for t in tasks if t.get("allocation_id") == alloc_id]
        done_cnt = sum(1 for t in alloc_tasks if t.get("status") in ("completed", "skipped"))
        tot_cnt = len(alloc_tasks)
        next_open = next(
            (t for t in sorted(alloc_tasks, key=lambda x: str(x.get("recommended_date") or "")) if t.get("status") in ("pending", "in_progress", "postponed")),
            None,
        )
        crop_progress.append({
            "allocation_id": alloc_id,
            "crop_name": planner.get("crop_name"),
            "variety": planner.get("variety") or "",
            "plot_name": planner.get("plot_name") or "",
            "allocated_acres": planner.get("allocated_acres"),
            "sowing_date": planner.get("sowing_date"),
            "current_growth_stage": planner.get("current_growth_stage"),
            "expected_harvest_start": planner.get("expected_harvest_start"),
            "expected_harvest_end": planner.get("expected_harvest_end"),
            "review_required": bool(planner.get("review_required", False)),
            "pending_crop_change_to": planner.get("pending_crop_change_to"),
            "completed_count": done_cnt,
            "total_count": tot_cnt,
            "progress_pct": round((done_cnt / tot_cnt) * 100.0, 1) if tot_cnt else 0.0,
            "next_milestone": (
                {
                    "title": next_open.get("title"),
                    "recommended_date": next_open.get("recommended_date"),
                    "growth_stage": next_open.get("growth_stage"),
                }
                if next_open else None
            ),
        })

    return {
        "reference_date": ref_iso,
        "week_end_date": week_end_iso,
        "planners": list(planners_map.values()),
        "crop_progress": crop_progress,
        "counts": {
            "active_planners": len(planners_map),
            "today": len(today_tasks),
            "weekly": len(weekly_tasks),
            "overdue": len(overdue_tasks),
            "upcoming": len(upcoming_tasks),
            "in_progress": len(in_progress_tasks),
            "needs_review": len(needs_review_tasks),
            "completed": len(completed_tasks),
            "skipped": len(skipped_tasks),
            "total_tasks": len(filtered_tasks),
        },
        "today_tasks": today_tasks,
        "weekly_tasks": weekly_tasks,
        "overdue_tasks": overdue_tasks,
        "upcoming_tasks": upcoming_tasks,
        "in_progress_tasks": in_progress_tasks,
        "needs_review_tasks": needs_review_tasks,
        "completed_tasks": completed_tasks,
        "skipped_tasks": skipped_tasks,
        "calendar_days": calendar_days,
    }
