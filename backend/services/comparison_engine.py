"""
AgroTech AI — Dynamic Agricultural Comparison & Smart Recommendation Engine

Supports dynamic 2, 3, or more option comparisons across:
1. Fertilizers (Urea, DAP, SSP, MOP, NPK 19:19:19, NPK 10:26:26, Nano Urea, FYM, Vermicompost, Biofertilizers)
2. Irrigation Systems (Drip, Sprinkler, Flood/Furrow, Rain Gun)
3. Farming Methods (Organic, Chemical/Conventional, Integrated INM/IPM, Polyhouse/Greenhouse, Open-Field)
4. Seed Types & Crop Varieties (F1 Hybrid, Open-Pollinated/Improved, Certified Seed + Crop Catalog varieties)
5. Pest & Disease Control Methods (Botanical/Neem IPM, Biological Trichoderma/Pheromone, Synthetic Chemical, Full IPM)
6. Agricultural Machinery (Tractor, Power Tiller, Rotavator, Seed Drill, Combine Harvester, Manual Harvest, Battery Sprayer, Agri Drone)
7. Dynamic Crop-vs-Crop Comparison (any 2-4 crops from crop_catalog.json + live/benchmark market price)

Returns both:
- Structured `comparison` JSON for rich frontend comparison tables & winner badges
- 8-part Markdown response localized in English, Hindi, or Marathi.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from services.agri_rag import CROP_ALIASES, CROP_CATALOG, _word_match, detect_language

# ---------------------------------------------------------------------------
# Knowledge Matrix for Domain Comparisons (ICAR / FCO / Govt Standards)
# ---------------------------------------------------------------------------
COMPARISON_CATALOG: Dict[str, Dict[str, Dict[str, Any]]] = {
    "fertilizers": {
        "urea": {
            "name": "Urea (46% N)",
            "aliases": ["urea", "यूरिया", "युरिया"],
            "attrs": {
                "Nutrient Content": "46% Nitrogen (N)",
                "Main Purpose": "Rapid leafy & vegetative growth",
                "Best Crop Stage": "Split top-dressing (vegetative / tillering / branching)",
                "Soil pH Effect": "Slightly acidifying over long heavy use",
                "Cost & Subsidy (India)": "Neem-Coated Urea statutory MRP ₹266.50 / 45 kg bag (DoF India)",
                "Suitability": "When soil/crop shows Nitrogen need; avoid single heavy basal dose",
            },
            "pros": ["Highest N concentration (46%)", "Lowest cost per kg Nitrogen due to subsidy", "Fast greening response"],
            "cons": ["Contains zero P, K, or Sulphur", "High leaching/volatilization loss if broadcast before heavy rain", "Excess use attracts sucking pests & lodging"],
        },
        "dap": {
            "name": "DAP (18-46-0)",
            "aliases": ["dap", "डीएमपी", "डीएपी"],
            "attrs": {
                "Nutrient Content": "18% Nitrogen (N), 46% Phosphorus (P2O5)",
                "Main Purpose": "Root establishment, early vigour & flowering start",
                "Best Crop Stage": "Basal dose at sowing / transplanting",
                "Soil pH Effect": "Temporarily raises pH near granule; slightly acidifies later",
                "Cost & Subsidy (India)": "Statutory/retail NBS benchmark ~₹1,350 / 50 kg bag (verify dealer bill)",
                "Suitability": "Phosphorus-deficient soils; must be placed near root zone",
            },
            "pros": ["Concentrated starter P + N in one bag", "Strong root branching and crop stand", "Ideal basal dose for cereals, pulses & vegetables"],
            "cons": ["Higher cost per bag than Urea/SSP", "Contains no Potash (K) or Sulphur", "Fixes in high-calcium/alkaline soils if surface broadcast"],
        },
        "npk": {
            "name": "Complex NPK (19:19:19 / 10:26:26)",
            "aliases": ["npk", "19:19:19", "10:26:26", "12:32:16", "एनपीके"],
            "attrs": {
                "Nutrient Content": "Balanced N, P2O5 & K2O (e.g., 19-19-19 or 10-26-26)",
                "Main Purpose": "Complete balanced vegetative, root & fruit/grain nutrition",
                "Best Crop Stage": "Basal (10:26:26 / 12:32:16) or Drip/Foliar (19:19:19)",
                "Soil pH Effect": "Generally mild / balanced depending on formulation",
                "Cost & Subsidy (India)": "Higher upfront cost (~₹1,400–₹1,700+/50 kg or water-soluble rates)",
                "Suitability": "Vegetables, fruits, cotton, sugarcane & high-value crops needing all 3 macros",
            },
            "pros": ["Supplies N, P and K together evenly", "Water-soluble 19:19:19 boosts drip/foliar uptake", "Reduces risk of missing Potash"],
            "cons": ["More expensive than straight Urea + SSP", "Fixed ratio may not match every soil-test deficit exactly"],
        },
        "ssp": {
            "name": "SSP (Single Super Phosphate)",
            "aliases": ["ssp", "super phosphate", "सिंगल सुपर फास्फेट"],
            "attrs": {
                "Nutrient Content": "16% P2O5, 11% Sulphur (S), 19% Calcium (Ca)",
                "Main Purpose": "Root growth + oilseed/pulse protein & oil synthesis",
                "Best Crop Stage": "Basal incorporation before sowing",
                "Soil pH Effect": "Near-neutral; Calcium helps structure in black/sodic soils",
                "Cost & Subsidy (India)": "Budget P source (~₹450–₹550 / 50 kg bag under NBS; confirm locally)",
                "Suitability": "Soybean, Groundnut, Mustard, Pulses, Onion & Sulphur-deficient fields",
            },
            "pros": ["Cheapest source of P + free Sulphur + Calcium", "Great for oilseeds, pulses & onion pungency", "Lower financial risk on rainfed farms"],
            "cons": ["No Nitrogen (needs starter Urea)", "Bulkier (3 bags SSP ≈ P of 1 bag DAP, increasing transport/labour)"],
        },
        "mop": {
            "name": "MOP (Muriate of Potash)",
            "aliases": ["mop", "potash", "म्यूरेट ऑफ पोटाश", "पोटाश"],
            "attrs": {
                "Nutrient Content": "60% Potassium (K2O)",
                "Main Purpose": "Grain weight, fruit shine/sugar, drought & disease resistance",
                "Best Crop Stage": "Basal or split before flowering/bulb sizing",
                "Soil pH Effect": "Neutral (contains chloride — avoid excess in salt-sensitive crops like grapes)",
                "Cost & Subsidy (India)": "Higher cost per bag (~₹1,650–₹1,750 / 50 kg; verify NBS MRP)",
                "Suitability": "Potassium-deficient light/red soils, Banana, Potato, Sugarcane, Onion",
            },
            "pros": ["Concentrated 60% Potash", "Dramatically improves shelf life, taste & pest tolerance", "Helps plants survive dry spells"],
            "cons": ["Zero N and P", "Chloride content unsuitable for high-EC/saline soils or grapes/tobacco (use SOP there)"],
        },
        "nano_urea": {
            "name": "IFFCO Nano Urea (Liquid)",
            "aliases": ["nano urea", "nano", "नैनो यूरिया"],
            "attrs": {
                "Nutrient Content": "4% Total Nitrogen (nanoparticle foliar suspension)",
                "Main Purpose": "Supplemental foliar top-dressing at active growth",
                "Best Crop Stage": "Foliar spray at 30–35 DAS & pre-flowering",
                "Soil pH Effect": "Zero direct soil acidification",
                "Cost & Subsidy (India)": "₹225 / 500 ml bottle (recommended by manufacturer for foliar supplementation)",
                "Suitability": "Supplementing vegetative N alongside recommended basal NPK — not a sole basal replacement",
            },
            "pros": ["Very easy to carry & store (500 ml bottle)", "Low leaching & groundwater pollution", "Useful during wet field when top-dressing is hard"],
            "cons": ["Cannot supply basal Phosphorus/Potash", "Does not fully replace soil N in severe N-deficient crops alone", "Needs sprayer labour"],
        },
        "organic_manure": {
            "name": "FYM / Vermicompost (Organic)",
            "aliases": ["vermicompost", "fym", "compost", "cow dung", "manure", "organic fertilizer", "शेणखत", "गांडूळखत", "गोबर खाद"],
            "attrs": {
                "Nutrient Content": "0.5–2% N, 0.3–1% P, 0.5–1.5% K + Micronutrients & Organic Carbon",
                "Main Purpose": "Long-term soil structure, beneficial microbes & moisture holding",
                "Best Crop Stage": "Field preparation 15–30 days before sowing",
                "Soil pH Effect": "Buffers pH extremes & reduces salinity stress",
                "Cost & Subsidy (India)": "Low cash cost if made on-farm; commercial ₹6–₹12/kg vermicompost",
                "Suitability": "All soils & crops as foundation alongside reduced chemical NPK or full organic",
            },
            "pros": ["Rebuilds soil organic carbon & earthworms", "Improves water-holding capacity in drought", "Zero chemical burn risk"],
            "cons": ["Slow nutrient release; high bulk needed per acre", "Alone cannot meet peak N-P-K demand of high-yielding hybrids immediately"],
        },
    },
    "irrigation": {
        "drip": {
            "name": "Drip Irrigation",
            "aliases": ["drip", "ठिबक", "टपक"],
            "attrs": {
                "Water Saving vs Flood": "40% – 60% water saved",
                "Fertilizer Efficiency": "Supports fertigation directly at root zone (25–30% fertilizer saving)",
                "Best Crops": "Vegetables, Banana, Grapes, Pomegranate, Sugarcane, Cotton, Orchards",
                "Yield Impact": "+20% to +40% yield & better uniform size",
                "Initial Cost & Subsidy": "High upfront (~₹35,000–₹55,000/acre); 45–55%+ subsidy under PMKSY / MahaDBT",
                "Maintenance Needed": "Needs filtration (sand/disc filter) & periodic acid/chlorine flushing against clogging",
            },
            "pros": ["Maximum water & electricity saving", "Less weed growth between rows", "Supports liquid fertigation & mulching"],
            "cons": ["Highest initial setup cost", "Emitters clog with hard water/iron without filter care", "Rats/rodents can chew laterals"],
        },
        "sprinkler": {
            "name": "Sprinkler Irrigation",
            "aliases": ["sprinkler", "तुषार", "फव्वारा"],
            "attrs": {
                "Water Saving vs Flood": "25% – 35% water saved",
                "Fertilizer Efficiency": "Moderate (foliar wash-off risk if fertigated poorly)",
                "Best Crops": "Wheat, Gram, Soybean, Groundnut, Onion, Garlic, Pea, Leafy Greens",
                "Yield Impact": "+10% to +20% yield; protects against frost & heat waves",
                "Initial Cost & Subsidy": "Medium (~₹15,000–₹25,000/acre); eligible under PMKSY subsidy",
                "Maintenance Needed": "Easy pipe shifting; low clogging risk compared to drip",
            },
            "pros": ["Works well on uneven/undulating & sandy soils", "Great for closely spaced field crops", "Lower cost than drip & cools canopy"],
            "cons": ["High wind distorts spray pattern", "Wet foliage can raise fungal blight/mildew risk in humid crops (tomato/grape)"],
        },
        "flood": {
            "name": "Flood / Furrow Irrigation",
            "aliases": ["flood", "furrow", "conventional irrigation", "पाटपाणी", "बाढ़ सिंचाई"],
            "attrs": {
                "Water Saving vs Flood": "Baseline (only 35–45% water-use efficiency)",
                "Fertilizer Efficiency": "Lower efficiency due to nutrient leaching below root zone",
                "Best Crops": "Lowland Paddy (rice), Wheat on flat laser-leveled basins with abundant canal water",
                "Yield Impact": "Lower uniformity unless land is laser-leveled",
                "Initial Cost & Subsidy": "Minimal capital cost (earth bunds/furrows); no subsidy needed",
                "Maintenance Needed": "High field-bunding & irrigation supervision labour",
            },
            "pros": ["Zero capital investment or filtration hardware", "Simple for tenants or short-term leased plots"],
            "cons": ["High water loss, fertilizer leaching, soil salinity buildup & heavy weed growth"],
        },
    },
    "farming_methods": {
        "organic": {
            "name": "Organic / Natural Farming",
            "aliases": ["organic farming", "organic", "natural farming", "zbnf", "सेंद्रिय", "जैविक"],
            "attrs": {
                "Core Inputs": "FYM, Vermicompost, Jeevamrut, Biofertilizers, Neem/Botanical sprays",
                "Year 1–2 Yield Trend": "Often 10–20% lower during soil transition if previously high-chemical",
                "Input Cost": "Lower off-farm cash spend if cow/compost inputs made on-farm",
                "Soil Health (3–5 Yrs)": "Steadily increases organic carbon, earthworms & drought resilience",
                "Market & Pricing": "Can fetch 15–30% premium ONLY if certified (PGS-India/NPOP) & linked to buyers",
                "Pest Risk Management": "Preventive IPM required; slower rescue during sudden severe pest outbreaks",
            },
            "pros": ["Zero chemical residue & healthier soil", "Lower debt dependence on external agro-chemicals", "PKVY cluster subsidies available"],
            "cons": ["2–3 year conversion period for yield stability", "More compost/botanical preparation labour", "No premium without buyer linkage"],
        },
        "chemical": {
            "name": "Conventional (Chemical) Farming",
            "aliases": ["chemical farming", "conventional farming", "chemical", "inorganic", "रासायनिक"],
            "attrs": {
                "Core Inputs": "Synthetic NPK fertilizers, hybrid seeds, chemical herbicides/pesticides",
                "Year 1–2 Yield Trend": "High immediate yield in high-potential varieties",
                "Input Cost": "High recurring expenditure every season on agro-inputs",
                "Soil Health (3–5 Yrs)": "Depletes organic carbon & beneficial microbes if FYM/rotation skipped",
                "Market & Pricing": "Standard APMC mandi rates; residue rejections risk in exports",
                "Pest Risk Management": "Fast knockdown of sudden pest outbreaks, but resistance builds with overuse",
            },
            "pros": ["Predictable fast nutrient supply", "Quick emergency pest/weed control", "Widely available inputs & easy mandi sale"],
            "cons": ["Rising input costs shrink margins", "Soil hardening, micronutrient deficiencies & pest resurgence over time"],
        },
        "integrated": {
            "name": "Integrated Farming (INM + IPM)",
            "aliases": ["integrated", "inm", "ipm", "mixed", "संयुक्त", "एकात्मिक"],
            "attrs": {
                "Core Inputs": "FYM/Biofertilizers + Soil-Test Balanced NPK + Traps/Neem + Need-based sprays",
                "Year 1–2 Yield Trend": "Full commercial yield (95–105%) without transition dip",
                "Input Cost": "Optimized (cuts chemical waste by 20–30%)",
                "Soil Health (3–5 Yrs)": "Maintains & gradually improves soil organic matter",
                "Market & Pricing": "Consistent high Grade-A output for standard & residue-safe markets",
                "Pest Risk Management": "Best balance: preventive traps + biologicals first, safe chemical backup at ETL",
            },
            "pros": ["Protects both yield and soil simultaneously", "Lowest financial risk across seasons", "ICAR-recommended best practice for Indian farmers"],
            "cons": ["Requires soil testing & basic monitoring discipline rather than routine spraying"],
        },
        "polyhouse": {
            "name": "Polyhouse / Greenhouse Farming",
            "aliases": ["polyhouse", "greenhouse", "protected cultivation", "शेडनेट", "पॉलीहाउस"],
            "attrs": {
                "Core Inputs": "UV-film structure, drip fertigation, F1 indeterminate hybrids",
                "Yield vs Open Field": "3x to 5x higher yield per sq meter + off-season harvest",
                "Initial Capital Cost": "Very High (~₹30–₹45 lakh/acre; ~50% NHB/state subsidy possible)",
                "Best Crops": "Coloured Capsicum, English Cucumber, Cherry Tomato, Gerbera, Rose",
                "Weather Protection": "Shields crops from hail, unseasonal rain, heat & many insects",
                "Skill & Market Need": "Requires daily climate/fertigation management & assured metro/hotel buyer link",
            },
            "pros": ["Massive water efficiency & off-season premium rates", "High export/supermarket quality"],
            "cons": ["High bank loan/EMIs", "Failure to control whitefly/nematodes or humidity inside structure causes fast loss"],
        },
        "open_field": {
            "name": "Open-Field Farming",
            "aliases": ["open field", "open-field", "open", "खुली खेती"],
            "attrs": {
                "Core Inputs": "Natural sunlight, field soil/beds, drip or sprinkler/furrow",
                "Yield vs Open Field": "Standard seasonal yield baseline",
                "Initial Capital Cost": "Low (land prep + seed + seasonal inputs only)",
                "Best Crops": "All cereals, pulses, oilseeds, cotton, sugarcane, onion, seasonal veggies, orchards",
                "Weather Protection": "Exposed to hailstorms, drought & unseasonal rains (needs PMFBY insurance)",
                "Skill & Market Need": "Traditional familiarity; flexible selling across APMC mandis",
            },
            "pros": ["Low capital & zero debt lock-in", "Suitable for any scale and crop"],
            "cons": ["Vulnerable to climate shocks & seasonal market gluts"],
        },
    },
    "seeds": {
        "hybrid": {
            "name": "Hybrid (F1) Seeds",
            "aliases": ["hybrid", "f1", "हायब्रीड", "संकरित"],
            "attrs": {
                "Yield Potential": "High (15–30% hybrid vigour advantage under good care)",
                "Seed Saving": "Cannot reuse harvested grain as seed next season (yield drops sharply)",
                "Seed Cost": "Higher cost per kg/packet every season",
                "Input Demand": "Needs assured irrigation & balanced NPK to reach full potential",
                "Uniformity": "Very uniform maturity, fruit size & attractive mandi colour",
            },
            "pros": ["Maximum marketable yield & uniformity", "Better tolerance to specific target diseases when bred in"],
            "cons": ["Must buy fresh F1 seed every season", "Performs poorly under severe drought/low-input stress compared to hardy varieties"],
        },
        "op_variety": {
            "name": "Open-Pollinated / Improved Varieties",
            "aliases": ["variety", "op", "open pollinated", "desi", "improved", "सुधारित वाण", "देसी"],
            "attrs": {
                "Yield Potential": "Good & stable across varying weather",
                "Seed Saving": "Yes — farmer can save healthy seed for 2–3 years (soybean, wheat, gram, onion)",
                "Seed Cost": "Very affordable (certified Govt/SAU seed at subsidized rates)",
                "Input Demand": "Lower to moderate; adapts better to rainfed/moderate soil",
                "Uniformity": "Good culinary taste, keeping quality & shelf life (e.g., Bhima Kiran/N-53 onion)",
            },
            "pros": ["Seed self-reliance cuts annual seed expense", "Often superior taste & storage life", "Reliable under moderate stress"],
            "cons": ["Lower peak yield ceiling than top F1 vegetable/maize hybrids"],
        },
    },
    "machinery": {
        "tractor": {
            "name": "Tractor (35–50 HP + Implements)",
            "aliases": ["tractor", "ट्रैक्टर", "ट्रॅक्टर"],
            "attrs": {
                "Ideal Farm Size": "> 5 acres OR custom hiring business",
                "Operations Covered": "Ploughing, rotavator, seed drill, trolley haulage, sprayer pump",
                "Purchase Price Range": "High (~₹5.5 – ₹9.5 lakh+ depending on HP; 40–50% SMAM subsidy for eligible groups/small farmers)",
                "Operating Speed": "Fast (~0.8–1.5 acres/hr with rotavator/seed drill)",
                "Alternative Option": "Hire from local Custom Hiring Centre (CHC) @ ₹700–₹1,200/hr for farms < 4 acres",
            },
            "pros": ["Multi-purpose power for every field & transport task", "Fast coverage in tight sowing windows"],
            "cons": ["Heavy EMI burden on small <3 acre farms", "Compacts wet clay soils if overused"],
        },
        "power_tiller": {
            "name": "Power Tiller (8–15 HP)",
            "aliases": ["power tiller", "tiller", "पॉवर टिलर"],
            "attrs": {
                "Ideal Farm Size": "1 – 4 acres, hilly/terraced farms, orchards & vegetable rows",
                "Operations Covered": "Inter-cultivation, weeding, ridging, small plot puddling & mini haulage",
                "Purchase Price Range": "Moderate (~₹1.3 – ₹2.5 lakh before SMAM 40–50% subsidy)",
                "Operating Speed": "Moderate (~0.25–0.4 acres/hr)",
                "Alternative Option": "Brush cutter / mini weeder for very small plots",
            },
            "pros": ["Fits narrow orchard/vegetable spacing where 4-wheel tractors cannot turn", "1/4th the price of a tractor"],
            "cons": ["Operator walks behind — physically tiring on large (>5 acre) fields", "Limited deep ploughing in hard dry clay"],
        },
        "combine_harvester": {
            "name": "Combine Harvester",
            "aliases": ["combine", "harvester", "हार्वेस्टर", "काढणी यंत्र"],
            "attrs": {
                "Ideal Farm Size": "Rental for any Wheat, Paddy, Soybean, Gram plot (>1 acre accessible)",
                "Operations Covered": "Cutting + Threshing + Cleaning in a single pass",
                "Cost vs Manual": "Custom hire ~₹1,800–₹2,800/acre vs ₹4,500–₹7,000/acre manual + thresher",
                "Operating Speed": "Finishes 1 acre in 45–60 minutes",
                "Grain & Straw Note": "Reduces weather-damage risk fast, though extra straw-reaper needed if fodder bhusa is desired",
            },
            "pros": ["Cuts harvest cost by 40–50%", "Saves crop before sudden rain/hailstorms", "Solves peak labour shortage"],
            "cons": ["Needs dry crop & firm soil (bogs down in mud)", "Leaves tall stubble unless paired with Straw Management System/Reaper"],
        },
        "manual_harvest": {
            "name": "Manual Harvesting (+ Stationary Thresher)",
            "aliases": ["manual", "manual harvest", "sickle", "मजूर", "हाताने काढणी"],
            "attrs": {
                "Ideal Farm Size": "Small plots, intercropped fields (Soybean+Tur), delicate vegetables/fruits",
                "Operations Covered": "Selective picking/cutting, bundling & clean fodder recovery",
                "Cost vs Manual": "Higher labour cost (₹350–₹500/worker/day; ~8–12 workers/acre)",
                "Operating Speed": "Slow (1–3 days per acre); higher weather exposure",
                "Grain & Straw Note": "100% clean straw/fodder recovery & minimal grain breakage",
            },
            "pros": ["Ideal for staggered fruit/vegetable harvests & intercrops", "Preserves 100% animal fodder"],
            "cons": ["Expensive & hard to find workers at peak harvest", "Long field exposure risks unseasonal rain loss"],
        },
        "drone_sprayer": {
            "name": "Agri-Drone Sprayer",
            "aliases": ["drone", "ड्रोन"],
            "attrs": {
                "Ideal Farm Size": "Tall crops (Sugarcane, Maize, Cotton), Orchards, Paddy fields",
                "Speed & Capacity": "1 acre sprayed in 7–10 minutes using ~10 L water/acre",
                "Cost": "Rental ~₹450–₹650/acre (DGCA-certified operator; purchase subsidized for FPOs/CHCs)",
                "Safety & Precision": "Zero farmer chemical exposure; uniform fine droplets",
                "Limitation": "Restricted in winds >15 km/h & not ideal for dense soil-drenching",
            },
            "pros": ["Safest for human health", "Ideal in tall dense canopies & muddy paddy"],
            "cons": ["Low water volume unsuitable for bulky contact sprays requiring drenching"],
        },
        "battery_sprayer": {
            "name": "Knapsack / Battery Sprayer",
            "aliases": ["sprayer", "knapsack", "battery sprayer", "फवारणी पंप", "स्प्रेयर"],
            "attrs": {
                "Ideal Farm Size": "Vegetables, seedlings, spot-spraying (0.5–5 acres)",
                "Speed & Capacity": "1–1.5 acres/day using 150–200 L water/acre",
                "Cost": "Very affordable (~₹2,500–₹4,500 to own; 40–50% subsidy possible)",
                "Safety & Precision": "Direct under-leaf & plant-base targeting; MUST wear PPE mask/gloves",
                "Limitation": "Hard to reach tops of tall mature sugarcane or orchard trees without HTP pump",
            },
            "pros": ["Low investment & full coverage on underside of leaves where whiteflies/mites hide"],
            "cons": ["Slow on large farms; higher chemical exposure risk for operator if PPE skipped"],
        },
    },
    "pest_control": {
        "botanical_ipm": {
            "name": "Neem Oil / Botanical & Bio-Control",
            "aliases": ["neem", "neem oil", "organic pesticide", "trichoderma", "bio pesticide", "निंबोळी अर्क", "नीम तेल"],
            "attrs": {
                "Mode of Action": "Antifeedant, repellent, egg-laying deterrent & beneficial fungus competition",
                "Target Stage": "Early pest buildup, eggs, young nymphs & preventive soil drenching",
                "Safety & Residue": "Safe for honeybees, earthworms & zero toxic harvest residue (0–1 day PHI)",
                "Cost": "Low to moderate (Neem oil 1500 ppm ~₹250–₹450/L)",
                "Resistance Risk": "Negligible — pests do not build quick resistance",
            },
            "pros": ["Zero chemical residue & safe for pollinators", "Economical preventive shield"],
            "cons": ["Slower knockdown; less effective once severe pest outbreak has crossed threshold"],
        },
        "chemical_pesticide": {
            "name": "Synthetic Chemical Pesticide/Fungicide",
            "aliases": ["chemical pesticide", "insecticide", "fungicide", "chemical spray", "रासायनिक फवारणी", "कीटनाशक"],
            "attrs": {
                "Mode of Action": "Fast contact/systemic neuro-toxicity or fungal inhibition",
                "Target Stage": "Emergency rescue ONLY when pest/disease crosses Economic Threshold Level (ETL)",
                "Safety & Residue": "Strict PPE, exact label dosage & 7–21 day Pre-Harvest Interval (PHI) mandatory",
                "Cost": "Higher (~₹400–₹1,200+/acre per spray)",
                "Resistance Risk": "High if same chemical group is sprayed repeatedly",
            },
            "pros": ["Rapid knockdown of acute pest/blight outbreaks to save standing yield"],
            "cons": ["Kills beneficial predators/bees if misused", "Human health toxicity & export residue rejection risk"],
        },
    },
}


# ---------------------------------------------------------------------------
# Comparison Trigger & Option Detection
# ---------------------------------------------------------------------------
COMPARISON_TRIGGERS = [
    r"\bvs\.?\b", r"\bversus\b", r"\bcompare\b", r"\bcomparison\b", r"\bdifference\s+between\b",
    r"\bwhich\s+(?:one\s+)?is\s+(?:better|best|suitable|profitable|cheaper)\b",
    r"\bbetter\s+(?:option|choice|for|among|between)\b",
    r"\bbest\s+(?:among|between|option|fertilizer|irrigation|crop|seed|variety|method)\b",
    r"तुलना", r"बनाम", r"कौन\s*सा\s*(?:बेहतर|अच्छा|सही|फायदेमंद)",
    r"कोणते\s*(?:चांगले|उत्तम|फायदेशीर|योग्य)", r"कोणता\s*(?:चांगला|उत्तम)", r"फरक", r"अंतर",
]


def is_comparison_query(query: str) -> bool:
    q = (query or "").lower()
    if any(re.search(pat, q) for pat in COMPARISON_TRIGGERS):
        return True
    # Also detect "A or B" when >=2 catalog options/crops appear
    if re.search(r"\b(or|किंवा|या)\b", q):
        crops = _find_crops_for_comparison(query)
        if len(crops) >= 2:
            return True
        cat, opts = _find_domain_options(query)
        if cat and len(opts) >= 2:
            return True
    return False


def _find_domain_options(query: str) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    q_lower = (query or "").lower()
    best_cat = None
    best_opts: List[Dict[str, Any]] = []

    for cat, items in COMPARISON_CATALOG.items():
        matched: List[Dict[str, Any]] = []
        for key, item in items.items():
            if any(_word_match(alias, q_lower) or alias in query for alias in item["aliases"]):
                matched.append({"id": key, **item})
        if len(matched) > len(best_opts):
            best_cat = cat
            best_opts = matched

    # Special fallback: user asks "Which fertilizer is best for wheat?" or "Compare irrigation systems"
    if len(best_opts) < 2:
        if any(w in q_lower for w in ["fertilizer", "fertiliser", "खाद", "खत"]):
            return "fertilizers", [
                {"id": "urea", **COMPARISON_CATALOG["fertilizers"]["urea"]},
                {"id": "dap", **COMPARISON_CATALOG["fertilizers"]["dap"]},
                {"id": "npk", **COMPARISON_CATALOG["fertilizers"]["npk"]},
                {"id": "ssp", **COMPARISON_CATALOG["fertilizers"]["ssp"]},
            ]
        if any(w in q_lower for w in ["irrigation", "सिंचाई", "सिंचन", "पाणी"]):
            return "irrigation", [
                {"id": "drip", **COMPARISON_CATALOG["irrigation"]["drip"]},
                {"id": "sprinkler", **COMPARISON_CATALOG["irrigation"]["sprinkler"]},
                {"id": "flood", **COMPARISON_CATALOG["irrigation"]["flood"]},
            ]
        if any(w in q_lower for w in ["organic", "जैविक", "सेंद्रिय"]) and any(w in q_lower for w in ["chemical", "रासायनिक", "integrated"]):
            return "farming_methods", [
                {"id": "organic", **COMPARISON_CATALOG["farming_methods"]["organic"]},
                {"id": "chemical", **COMPARISON_CATALOG["farming_methods"]["chemical"]},
                {"id": "integrated", **COMPARISON_CATALOG["farming_methods"]["integrated"]},
            ]
        if any(w in q_lower for w in ["farming method", "polyhouse", "greenhouse"]):
            return "farming_methods", [
                {"id": "polyhouse", **COMPARISON_CATALOG["farming_methods"]["polyhouse"]},
                {"id": "open_field", **COMPARISON_CATALOG["farming_methods"]["open_field"]},
                {"id": "integrated", **COMPARISON_CATALOG["farming_methods"]["integrated"]},
            ]
        if any(w in q_lower for w in ["seed", "variety", "varieties", "hybrid", "बीज", "बियाणे", "वाण"]):
            return "seeds", [
                {"id": "hybrid", **COMPARISON_CATALOG["seeds"]["hybrid"]},
                {"id": "op_variety", **COMPARISON_CATALOG["seeds"]["op_variety"]},
            ]

    return (best_cat, best_opts) if len(best_opts) >= 2 else (None, [])


def _find_crops_for_comparison(query: str) -> List[Dict[str, Any]]:
    q_lower = (query or "").lower()
    matched: List[Tuple[int, Dict[str, Any]]] = []
    seen = set()
    for crop in CROP_CATALOG:
        cid = str(crop.get("id", "")).lower()
        cname = str(crop.get("name", "")).lower()
        aliases = set(CROP_ALIASES.get(cid, [])) | {cid, cname}
        pos = -1
        for alias in aliases:
            if not alias:
                continue
            m = re.search(rf"(?<![a-z0-9]){re.escape(alias.lower())}(?![a-z0-9])", q_lower)
            if m:
                pos = m.start()
                break
            if any("\u0900" <= c <= "\u097f" for c in alias) and alias in query:
                pos = query.find(alias)
                break
        if pos >= 0 and cid not in seen:
            seen.add(cid)
            matched.append((pos, crop))
    matched.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in matched[:4]]


# ---------------------------------------------------------------------------
# Smart Personalized Winner & Trade-Off Logic
# ---------------------------------------------------------------------------
def _missing_context_questions(
    category: str,
    query: str,
    farmer: Optional[Dict[str, Any]],
    language: str,
) -> List[str]:
    q = (query or "").lower()
    farmer = farmer or {}
    has_crop = bool(farmer.get("primaryCrop") or _find_crops_for_comparison(query))
    has_soil = bool(farmer.get("soilType") or any(w in q for w in ["black", "red", "sandy", "loam", "clay", "alkaline", "acidic", "soil test"]))
    has_water = bool(farmer.get("waterSource") or farmer.get("irrigation") or any(w in q for w in ["rainfed", "irrigated", "drip", "borewell", "canal", "water"]))

    questions: List[str] = []
    if category == "fertilizers":
        if not has_crop:
            questions.append("Which crop and growth stage (sowing/basal vs top-dressing) are you applying this to?")
        if not has_soil:
            questions.append("Do you have a Soil Health Card showing your N-P-K and pH status?")
    elif category in ("irrigation", "crops", "farming_methods"):
        if not has_soil:
            questions.append("What is your soil type (e.g., Black cotton, Red loam, Sandy, Alluvial) and drainage?")
        if not has_water:
            questions.append("What is your water availability (borewell/canal year-round vs seasonal rainfed)?")
        if not farmer.get("location") and not farmer.get("district"):
            questions.append("Which district/taluka are you located in for accurate seasonal climate fit?")
    return questions


def _pick_domain_winner(
    category: str,
    options: List[Dict[str, Any]],
    query: str,
    farmer: Optional[Dict[str, Any]],
    matched_crop_names: List[str],
) -> Dict[str, Any]:
    q = (query or "").lower()
    ids = {o["id"] for o in options}
    farmer = farmer or {}
    soil = str(farmer.get("soilType", "")).lower()

    if category == "fertilizers":
        # Check stage/crop context
        if any(w in q for w in ["basal", "sowing", "root", "बुवाई", "पेरणी"]):
            if "dap" in ids or "ssp" in ids:
                rec = "SSP" if any(c in ("soybean", "groundnut", "mustard", "onion") for c in [n.lower() for n in matched_crop_names]) and "ssp" in ids else ("DAP (18-46-0)" if "dap" in ids else options[0]["name"])
                return {
                    "overall": rec,
                    "budget": "SSP (Single Super Phosphate)" if "ssp" in ids else "Urea (46% N)" if "urea" in ids else options[0]["name"],
                    "condition_fit": f"Best for Basal Sowing & Root Development ({', '.join(matched_crop_names) or 'field crops'})",
                    "reason": f"{rec} supplies essential Phosphorus right at sowing to build deep roots; Urea alone cannot supply Phosphorus.",
                    "risks": "Applying DAP/SSP on top of dry soil without incorporation wastes availability; never mix Urea with alkaline lime.",
                    "when_alternative": "Choose **Urea (46% N)** 20–30 days later as top-dressing for leafy growth, or **NPK 19:19:19** if drip fertigating.",
                }
        if any(c in ("wheat", "rice", "maize", "sugarcane") for c in [n.lower() for n in matched_crop_names]):
            return {
                "overall": "Balanced Schedule: DAP/NPK at Sowing + Split Urea Top-Dressing",
                "budget": "SSP + Split Urea (per Soil Health Card)",
                "condition_fit": f"Best for {', '.join(matched_crop_names)} across full season",
                "reason": "No single fertilizer is 'better' alone — Urea (46% N) drives leafy tillering while DAP (18-46-0) or NPK provides vital root Phosphorus & Potash at sowing.",
                "risks": "Overusing Urea alone creates weak tall stems that lodge in rain/wind and attract sucking pests & leaf blight.",
                "when_alternative": "If your Soil Health Card already shows High Phosphorus, skip DAP and use only split Urea + Potash (MOP) + Zinc/FYM as needed.",
            }
        return {
            "overall": "Depends on Crop Stage & Soil Test (DAP/NPK for Basal; Urea for Vegetative Nitrogen)",
            "budget": "Urea (₹266.50/bag) for N; SSP for economical P + Sulphur",
            "condition_fit": "Combine basal FYM + soil-tested DAP/SSP/NPK + split Urea",
            "reason": "Urea and DAP/NPK do completely different jobs: Urea supplies only Nitrogen (46% N), while DAP (18-46-0) & NPK supply Phosphorus (and Potash in NPK) for roots, flowers & grain weight.",
            "risks": "Choosing solely by bag price without a Soil Health Card leads to nutrient lockup, poor grain filling, and wasted money.",
            "when_alternative": "Use **Complex NPK (19:19:19 / 10:26:26)** for vegetables/fruits via drip, **SSP** for oilseeds/pulses needing Sulphur, and **Vermicompost/FYM** to protect soil carbon.",
        }

    if category == "irrigation":
        if any(w in q for w in ["wheat", "gram", "soybean", "groundnut", "onion", "garlic", "gehu", "harbhara"]):
            return {
                "overall": "Sprinkler Irrigation (Best Field-Crop Fit) vs Drip (Best Water Saving)" if "sprinkler" in ids else options[0]["name"],
                "budget": "Sprinkler (~₹15k–₹25k/acre before subsidy)" if "sprinkler" in ids else "Flood/Furrow (Zero hardware cost)",
                "condition_fit": "Sprinkler for dense crops (wheat/gram/soybean/groundnut); Drip for wide-row crops & orchards",
                "reason": "Closely spaced crops (wheat, groundnut, gram, soybean) need prohibitive lengths of drip tape, making Sprinkler far more practical while saving 25–35% water.",
                "risks": "High daytime winds skew sprinkler coverage; spraying water over tomato/grape leaves in humid weather increases fungal blight.",
                "when_alternative": "Choose **Drip Irrigation** for orchards, banana, grapes, sugarcane, cotton, tomato, or capsicum where water is scarce (saves 40–60%).",
            }
        return {
            "overall": "Drip Irrigation (Highest Water Saving & Yield)" if "drip" in ids else options[0]["name"],
            "budget": "Sprinkler for moderate budget; Laser-leveled Furrow if zero capital",
            "condition_fit": "Drip for water-scarce farms & row crops/orchards; Sprinkler for dense field crops",
            "reason": "Drip delivers water + fertigation directly to the root zone with 40–60% water saving, 20–40% higher yield, and minimal weeds — supported by PMKSY/MahaDBT subsidies.",
            "risks": "Requires clean water filtration (sand/disc filter) and routine flushing; upfront cost is high if subsidy approval is delayed.",
            "when_alternative": "Choose **Sprinkler** for wheat, gram, groundnut, soybean, or uneven sandy land, and **Flood/Furrow** only in abundant canal-irrigated paddy belts.",
        }

    if category == "farming_methods":
        if "polyhouse" in ids and "open_field" in ids:
            return {
                "overall": "Open-Field + Drip/Mulching (Most Farmers) | Polyhouse (High-Capital Niche Markets)",
                "budget": "Open-Field Farming (Low capital, zero heavy loan risk)",
                "condition_fit": "Polyhouse for Coloured Capsicum/Cucumber/Flowers near cities; Open-Field for staple/bulk crops",
                "reason": "Polyhouses multiply yield 3–5x and protect from hail/rain, but require ₹30–₹45 lakh/acre and guaranteed urban buyer tie-ups to service EMIs safely.",
                "risks": "Heat buildup, nematodes, or lack of market off-take can turn high polyhouse EMIs into severe financial stress.",
                "when_alternative": "Start small with a **low-cost Shade-Net or Open-Field + Plastic Mulching + Drip**, giving 60% of protected benefits at ~10% of polyhouse cost.",
            }
        return {
            "overall": "Integrated Farming (INM + IPM — Organic Foundation + Soil-Test Balanced Nutrients)" if "integrated" in ids else options[0]["name"],
            "budget": "Natural/Organic inputs made on-farm (Jeevamrut + FYM) cut off-farm cash spend",
            "condition_fit": f"Soil: {soil or 'General Indian Soils'} — Integrated keeps full yield while rebuilding humus",
            "reason": "Pure chemical farming slowly degrades soil carbon, while abrupt 100% organic conversion often cuts Years 1–2 yield by 10–20%. Integrated (FYM/Bio + precise NPK + IPM) maximizes both profit and soil health.",
            "risks": "Going 100% organic without PGS/NPOP certification and an assured premium buyer can lower Year 1–2 income.",
            "when_alternative": "Choose **100% Organic/Natural** once soil organic carbon >0.7% and you have direct FPO/urban consumer premium buyers, or under PKVY clusters.",
        }

    if category == "seeds":
        return {
            "overall": "Improved/OP Varieties for Field Crops & Seed Saving | F1 Hybrids for Commercial Vegetables/Maize",
            "budget": "Certified Improved / OP Varieties (can save own seed for 2–3 years)",
            "condition_fit": "F1 Hybrids for irrigated high-input vegetables; OP Varieties for pulses/soybean/wheat/rainfed plots",
            "reason": "F1 Hybrids deliver 15–30% higher uniform marketable yield when fed well, whereas OP/SAU varieties save seed cost every season and tolerate moderate rainfall fluctuations better.",
            "risks": "Saving seed harvested from F1 hybrids causes severe yield drop and uneven plants next year; buying uncertified loose seed risks low germination.",
            "when_alternative": "Always verify lot number & germination >=80% on the tag, or do a 100-seed damp-cloth germination test at home before sowing.",
        }

    if category == "machinery":
        return {
            "overall": f"Match to Acreage — CHC Custom Hiring (<4 acres) or {options[0]['name']} (>5 acres)",
            "budget": "Rent via local Custom Hiring Centre (CHC) / Power Tiller / Battery Sprayer",
            "condition_fit": "Power Tiller & Sprayers for 1–4 acre orchards/veggies; Combine Harvester for grain/pulse rush; Tractor for >5 acres",
            "reason": "Owning heavy machinery on <4 acres locks capital in EMIs; renting Combine Harvesters or Tractors from CHCs cuts harvest/prep cost by 30–50% with zero depreciation.",
            "risks": "Purchasing oversized equipment without custom-hiring income strains farm cashflow; combine harvesting wet grain increases moisture deduction in mandi.",
            "when_alternative": "Apply through your state **SMAM / MahaDBT** portal (40–50% subsidy) or pool machinery purchase through your village **FPO**.",
        }

    if category == "pest_control":
        return {
            "overall": "IPM Pyramid: Neem / Traps / Bio-Control First -> Targeted Chemical ONLY Above Threshold",
            "budget": "Yellow/Blue Sticky Traps + Neem Oil 1500 ppm (₹250–₹450/L)",
            "condition_fit": "Botanical/Bio-control for early buildup & flowering stage (bee-safe); Chemical only for acute outbreaks",
            "reason": "Preventive Neem + traps eliminate 70–80% of early infestations without harming bees or leaving toxic residue, preserving expensive chemicals as an effective emergency tool.",
            "risks": "Blind repeated chemical spraying causes whitefly/mite resurgence, pollinator death, and export/mandi residue issues.",
            "when_alternative": "If severe leaf blight, wilt, or borer crosses Economic Threshold Level (ETL), confirm exact registered molecule and dose with KVK and follow Pre-Harvest Interval (PHI).",
        }

    return {
        "overall": options[0]["name"],
        "budget": options[-1]["name"],
        "condition_fit": "Depends on specific field constraints",
        "reason": "Selected based on agronomic balance and resource efficiency.",
        "risks": "Verify local soil, climate, and KVK recommendations before investment.",
        "when_alternative": f"Consider {options[1]['name']} if budget or local water constraints differ.",
    }


def _build_crop_comparison(
    crops: List[Dict[str, Any]],
    query: str,
    farmer: Optional[Dict[str, Any]],
    language: str,
    market_lookup_fn: Optional[Any],
) -> Dict[str, Any]:
    """Dynamically compare 2 to 4 crops from crop_catalog.json + live/benchmark market prices."""
    options_names = [c.get("name", "Crop") for c in crops]
    prices: Dict[str, Optional[Dict[str, Any]]] = {}
    for c in crops:
        cname = c.get("name", "")
        prices[cname] = market_lookup_fn(cname) if market_lookup_fn else None

    rows: List[Dict[str, Any]] = []
    criteria_defs = [
        ("Season", lambda c, p: c.get("season", "Seasonal")),
        ("Duration", lambda c, p: c.get("duration", "90–120 days")),
        ("Ideal Soil & pH", lambda c, p: f"{c.get('soil', 'Fertile loam')} (pH {c.get('ph_range', '6.0–7.5')})"),
        ("Water Requirement", lambda c, p: c.get("irrigation", "Moderate")),
        ("Typical Yield", lambda c, p: c.get("expected_yield", "Varies by management")),
        (
            "Market Price Reference",
            lambda c, p: f"₹{p['avg']:,}/q (~₹{p['avg']/100:.1f}/kg) [{p['source_label']}]"
            if p else "Confirm today's APMC mandi rate",
        ),
        ("Key Pest/Disease Watch", lambda c, p: (c.get("pest_disease", {}).get("major_diseases") or [{"name": "Follow IPM"}])[0].get("name", "Follow IPM")
         if isinstance(c.get("pest_disease", {}), dict) and c.get("pest_disease", {}).get("major_diseases")
         else (c.get("pest_disease", {}).get("diseases") or [{"name": "Follow IPM"}])[0].get("name", "Follow IPM")
         if isinstance(c.get("pest_disease", {}), dict) and c.get("pest_disease", {}).get("diseases")
         else "Monitor pests regularly"),
    ]
    for label, extractor in criteria_defs:
        values = {}
        for c in crops:
            cname = c.get("name", "Crop")
            values[cname] = str(extractor(c, prices.get(cname)))
        rows.append({"criteria": label, "values": values})

    # Smart contextual scoring for crop winner selection
    q = (query or "").lower()
    farmer = farmer or {}
    user_water = (farmer.get("waterSource") or q).lower()
    user_season = (farmer.get("season") or q).lower()

    best_crop = crops[0]
    best_budget = crops[0]
    best_score = -999
    low_input_score = -999

    pros_cons = []
    for c in crops:
        cname = c.get("name", "")
        p = prices.get(cname)
        avg_p = p["avg"] if p else 2200
        season_str = str(c.get("season", "")).lower()
        water_str = str(c.get("irrigation", "")).lower()
        dur_str = str(c.get("duration", "")).lower()

        score = 0
        if "kharif" in user_season and "kharif" in season_str:
            score += 3
        if "rabi" in user_season and "rabi" in season_str:
            score += 3
        if any(w in user_water for w in ["rainfed", "low", "scarce"]):
            if any(w in water_str for w in ["low", "drought", "light", "rainfed"]):
                score += 4
            elif any(w in water_str for w in ["high", "heavy", "frequent"]):
                score -= 3
        if any(w in q for w in ["profit", "income", "more money", "मुनाफा", "फायदा", "फायदेशीर"]):
            score += min(4, avg_p // 1800)

        # Low-input / low-risk budget score (pulses/millets/short duration win on lower cash risk)
        b_score = 0
        if any(w in cname.lower() for w in ["gram", "tur", "moong", "urad", "jowar", "bajra", "soybean", "mustard"]):
            b_score += 4
        if "75" in dur_str or "80" in dur_str or "90" in dur_str or "100" in dur_str:
            b_score += 2
        if b_score > low_input_score:
            low_input_score = b_score
            best_budget = c

        if score > best_score:
            best_score = score
            best_crop = c

        pros = [
            f"Ideal season fit: {c.get('season', 'Seasonal')}",
            f"Recommended varieties: {', '.join(c.get('varieties', [])[:3]) or 'SAU certified varieties'}",
        ]
        if p:
            pros.append(f"Benchmark/Mandi rate ~₹{p['avg']:,}/quintal")
        cons = [
            f"Requires: {c.get('irrigation', 'Timely moisture')}",
            f"Harvest/storage attention: {str(c.get('harvest', 'Grade before selling'))[:80]}",
        ]
        pros_cons.append({"option": cname, "pros": pros, "cons": cons})

    alt_names = [n for n in options_names if n != best_crop.get("name")]
    winner = {
        "overall": f"{best_crop.get('name')} (Best Contextual Fit)" if best_score > 0 else f"{options_names[0]} / {options_names[1]} (Choose by Water & Storage)",
        "budget": f"{best_budget.get('name')} (Lower Input & Water Risk)",
        "condition_fit": f"Best for your current season/water cue: {best_crop.get('name')} ({best_crop.get('season')})",
        "reason": f"{best_crop.get('name')} aligns well with {best_crop.get('soil')} soil and your stated seasonal/market priority ({best_crop.get('expected_yield', '')}).",
        "risks": "Perishable vegetables (Tomato, Onion, Fruits) earn higher gross returns when prices peak, but suffer sharp price drops and rot if cold/cured storage or nearby mandi access is missing.",
        "when_alternative": f"Choose **{', '.join(alt_names)}** if your field is rainfed, lacks storage/cold chain, or if your soil pH and local district mandi buyers favour those crops.",
    }

    missing = _missing_context_questions("crops", query, farmer, language)
    return {
        "category": "crops",
        "title": f"Crop Comparison: {' vs '.join(options_names)}",
        "options": options_names,
        "rows": rows,
        "pros_cons": pros_cons,
        "winner": winner,
        "missing_questions": missing,
        "sources": [
            "AgroTech Verified Crop Catalog (ICAR/KVK Data)",
            *[f"Mandi Price Reference ({prices[n]['source_label']})" for n in options_names if prices.get(n)],
        ],
    }


def _build_domain_comparison(
    category: str,
    options: List[Dict[str, Any]],
    query: str,
    farmer: Optional[Dict[str, Any]],
    language: str,
    matched_crops: List[Dict[str, Any]],
) -> Dict[str, Any]:
    options_names = [o["name"] for o in options]
    all_keys: List[str] = []
    for o in options:
        for k in o["attrs"].keys():
            if k not in all_keys:
                all_keys.append(k)

    rows = []
    for key in all_keys:
        vals = {o["name"]: o["attrs"].get(key, "—") for o in options}
        rows.append({"criteria": key, "values": vals})

    pros_cons = [{"option": o["name"], "pros": o["pros"], "cons": o["cons"]} for o in options]
    crop_names = [c.get("name", "") for c in matched_crops]
    winner = _pick_domain_winner(category, options, query, farmer, crop_names)
    missing = _missing_context_questions(category, query, farmer, language)

    title_map = {
        "fertilizers": "Fertilizer Comparison",
        "irrigation": "Irrigation System Comparison",
        "farming_methods": "Farming Method Comparison",
        "seeds": "Seed & Variety Comparison",
        "machinery": "Farm Machinery Comparison",
        "pest_control": "Crop Protection & Pest Control Comparison",
    }
    return {
        "category": category,
        "title": f"{title_map.get(category, 'Agricultural Comparison')}: {' vs '.join(options_names)}",
        "options": options_names,
        "rows": rows,
        "pros_cons": pros_cons,
        "winner": winner,
        "missing_questions": missing,
        "sources": ["ICAR Agronomic Standards", "Ministry of Agriculture / FCO / PMKSY Guidelines"],
    }


def format_comparison_markdown(comp: Dict[str, Any], language: str = "English") -> str:
    """
    Format structured comparison into the 8-part response format:
    1. Short introduction
    2. Comparison table
    3. Advantages and disadvantages
    4. Cost and performance analysis (already captured in rows/winner)
    5. Best overall recommendation
    6. Explanation of why it is better (+ risks)
    7. Situations where another option may be preferable
    8. Additional farming advice (+ follow-up questions if context missing)
    """
    opts = comp["options"]
    rows = comp["rows"]
    winner = comp["winner"]
    missing = comp.get("missing_questions", [])

    # Headings localized
    if language == "Marathi":
        h_intro = f"⚖️ **{comp['title']} — सविस्तर तुलना व योग्य निवड**\nखाली आपल्या शेताच्या गरजेनुसार {' आणि '.join(opts)} यांची सविस्तर तुलना दिली आहे."
        h_table = "### १. तुलनात्मक तक्ता (Comparison Table)"
        h_pc = "### २. फायदे आणि तोटे (Pros & Cons)"
        h_win = "### ३. सर्वोत्तम निवड (Smart Recommendation)"
        h_why = "### ४. हे का निवडावे आणि धोके (Why Recommended & Risks)"
        h_alt = "### ५. पर्याय कधी निवडावा (When Alternative Fits Better)"
        h_adv = "### ६. अतिरिक्त शेती सल्ला"
    elif language == "Hindi":
        h_intro = f"⚖️ **{comp['title']} — विस्तृत तुलना और स्मार्ट सिफारिश**\nनीचे आपकी खेती की जरूरतों के अनुसार {' बनाम '.join(opts)} की तथ्य-आधारित तुलना दी गई है।"
        h_table = "### 1. तुलनात्मक तालिका (Comparison Table)"
        h_pc = "### 2. फायदे और नुकसान (Pros & Cons)"
        h_win = "### 3. सर्वश्रेष्ठ विकल्प (Smart Winner Selection)"
        h_why = "### 4. यह क्यों बेहतर है और संभावित जोखिम"
        h_alt = "### 5. दूसरा विकल्प कब चुनें (When to Choose Alternatives)"
        h_adv = "### 6. अतिरिक्त कृषि सलाह"
    else:
        h_intro = f"⚖️ **{comp['title']}**\nHere is an evidence-based side-by-side comparison of **{' vs '.join(opts)}** to help you pick the right fit for your farm."
        h_table = "### 1. Dynamic Comparison Table"
        h_pc = "### 2. Advantages & Disadvantages"
        h_win = "### 3. Smart Recommendation & Cost/Performance Winner"
        h_why = "### 4. Why This Is Recommended & Key Risks"
        h_alt = "### 5. When to Choose Another Option"
        h_adv = "### 6. Practical Farming Advice"

    # Markdown Table
    header_row = "| Parameter | " + " | ".join(opts) + " |"
    sep_row = "|---|" + "|".join(["---"] * len(opts)) + "|"
    body_rows = [
        "| **" + r["criteria"] + "** | " + " | ".join(str(r["values"].get(o, "—")).replace("|", "/") for o in opts) + " |"
        for r in rows
    ]
    table_md = "\n".join([header_row, sep_row, *body_rows])

    # Pros & Cons
    pc_lines = []
    for pc in comp["pros_cons"]:
        pc_lines.append(f"**{pc['option']}**")
        pc_lines.append("- *Pros*: " + "; ".join(pc["pros"]))
        pc_lines.append("- *Cons*: " + "; ".join(pc["cons"]))

    # Winner Block
    win_lines = [
        f"- 🏆 **Best Overall**: {winner['overall']}",
        f"- 💰 **Best Budget-Friendly**: {winner['budget']}",
        f"- 🌱 **Best Condition / Crop Fit**: {winner['condition_fit']}",
    ]

    why_lines = [
        f"- **Why Recommended**: {winner['reason']}",
        f"- ⚠️ **Possible Risks**: {winner['risks']}",
    ]

    alt_lines = [f"- {winner['when_alternative']}"]

    adv_lines = [
        "- Always confirm local soil test (Soil Health Card), water availability, and seasonal market demand at your district **KVK / APMC** before large input investments."
    ]
    if missing:
        adv_lines.append("\n**To personalize this recommendation further, tell me:**")
        for q in missing:
            adv_lines.append(f"- {q}")

    return "\n\n".join([
        h_intro,
        f"{h_table}\n\n{table_md}",
        f"{h_pc}\n\n" + "\n".join(pc_lines),
        f"{h_win}\n\n" + "\n".join(win_lines),
        f"{h_why}\n\n" + "\n".join(why_lines),
        f"{h_alt}\n\n" + "\n".join(alt_lines),
        f"{h_adv}\n\n" + "\n".join(adv_lines),
    ])


def _build_variety_comparison(
    crop: Dict[str, Any],
    language: str,
) -> Optional[Dict[str, Any]]:
    varieties = crop.get("varieties", [])
    if len(varieties) < 2:
        return None
    picked = varieties[:4]
    cname = crop.get("name", "Crop")
    rows = [
        {
            "criteria": "Recommended Season",
            "values": {v: crop.get("season", "Seasonal") for v in picked},
        },
        {
            "criteria": "Crop Duration",
            "values": {v: crop.get("duration", "90–120 days") for v in picked},
        },
        {
            "criteria": "Soil & pH Fit",
            "values": {v: f"{crop.get('soil', 'Fertile loam')} (pH {crop.get('ph_range', '6.0–7.5')})" for v in picked},
        },
        {
            "criteria": "Typical Yield Range",
            "values": {v: crop.get("expected_yield", "Varies by season & care") for v in picked},
        },
        {
            "criteria": "Selection Priority",
            "values": {
                v: (
                    "Balanced market preference & wide adaptability"
                    if idx == 0 else
                    "Good disease tolerance / seasonal fit (verify district KVK trial)"
                    if idx == 1 else
                    "Regional popular commercial choice — confirm seed lot germination"
                )
                for idx, v in enumerate(picked)
            },
        },
    ]
    pros_cons = [
        {
            "option": v,
            "pros": [f"Catalog-listed commercial {cname} variety", f"Adapted for {crop.get('season', 'Indian seasons')}"],
            "cons": ["Exact maturity days & local disease tolerance depend on district climate; confirm certified seed tag"],
        }
        for v in picked
    ]
    winner = {
        "overall": f"{picked[0]} or {picked[1]} (Confirm locally adapted release with district KVK)",
        "budget": "Certified Open-Pollinated / SAU variety where available (allows seed saving vs F1 hybrid)",
        "condition_fit": f"Choose disease-tolerant {cname} variety matched to your sowing season ({crop.get('season', '')})",
        "reason": f"In {cname}, variety performance depends heavily on local rainfall, soil pH ({crop.get('ph_range', '6.0-7.5')}), and market colour/shelf-life demand.",
        "risks": "Detailed side-by-side head-to-head trial scores for every sub-variety depend on your state agricultural university's current season trials; do not rely on uncertified loose seed.",
        "when_alternative": "Ask your nearby Krishi Vigyan Kendra (KVK) which of these varieties resists this year's dominant regional pest/virus.",
    }
    return {
        "category": "varieties",
        "title": f"{cname} Variety Comparison: {' vs '.join(picked)}",
        "options": picked,
        "rows": rows,
        "pros_cons": pros_cons,
        "winner": winner,
        "missing_questions": [
            f"Are you growing {cname} in Kharif, Rabi, or Summer?",
            "Do you prefer longer storage/shelf life or early market harvest?",
        ],
        "sources": [f"AgroTech Verified Crop Catalog ({cname} Varieties)"],
    }


def run_comparison_engine(
    query: str,
    farmer: Optional[Dict[str, Any]] = None,
    language: str = "auto",
    market_lookup_fn: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """
    Detect whether `query` is a comparison / "which is better" request.
    If yes, generate a dynamic multi-option comparison object + formatted response.
    Returns None if not a comparison query.
    """
    if not is_comparison_query(query):
        return None

    resolved_lang = detect_language(query, language)
    crops = _find_crops_for_comparison(query)
    cat, domain_opts = _find_domain_options(query)
    q_lower = (query or "").lower()

    comp_obj: Optional[Dict[str, Any]] = None
    # Variety comparison for a single crop (e.g., "Compare three tomato varieties")
    if len(crops) == 1 and any(w in q_lower for w in ["variety", "varieties", "hybrid", "किस्म", "किस्में", "वाण"]):
        comp_obj = _build_variety_comparison(crops[0], resolved_lang)

    # If >=2 crops are explicitly compared and no stronger domain option set dominates:
    if not comp_obj and len(crops) >= 2 and not (cat and len(domain_opts) >= 2 and cat in {"fertilizers", "irrigation", "farming_methods", "machinery", "pest_control", "seeds"}):
        comp_obj = _build_crop_comparison(crops, query, farmer, resolved_lang, market_lookup_fn)
    elif not comp_obj and cat and len(domain_opts) >= 2:
        comp_obj = _build_domain_comparison(cat, domain_opts, query, farmer, resolved_lang, crops)
    elif not comp_obj and len(crops) >= 2:
        comp_obj = _build_crop_comparison(crops, query, farmer, resolved_lang, market_lookup_fn)

    if not comp_obj:
        return None

    reply_md = format_comparison_markdown(comp_obj, resolved_lang)
    return {
        "language": resolved_lang,
        "comparison": comp_obj,
        "reply": reply_md,
        "sources": comp_obj.get("sources", ["ICAR / AgroTech AI Comparison Engine"]),
        "suggestions": [
            f"Compare budget & ROI for {comp_obj['options'][0]}",
            "Which option works best in Black cotton soil?",
            "Show government subsidy available for this",
        ],
    }
