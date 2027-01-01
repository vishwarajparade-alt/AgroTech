import apiClient from './api.js'

export async function getGeneralHarvestGuide() {
  const res = await apiClient.get('/api/harvest/guide', { timeout: 10000 })
  return res.data
}

export async function getHarvestPlanners(referenceDate = null, mode = null) {
  const res = await apiClient.get('/api/harvest/planners', {
    params: {
      ...(referenceDate ? { reference_date: referenceDate } : {}),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 15000,
  })
  return res.data
}

export async function updateHarvestPlanner(allocationId, payload, mode = null) {
  const res = await apiClient.put(
    `/api/harvest/planners/${encodeURIComponent(allocationId)}`,
    { ...payload, ...(mode ? { mode } : {}) },
    {
      headers: mode ? { 'X-App-Mode': mode } : undefined,
      timeout: 15000,
    }
  )
  return res.data
}

export async function getHarvestRecords({ allocationId = null, plotId = null, crop = null, mode = null } = {}) {
  const res = await apiClient.get('/api/harvest/records', {
    params: {
      ...(allocationId ? { allocation_id: allocationId } : {}),
      ...(plotId ? { plot_id: plotId } : {}),
      ...(crop ? { crop } : {}),
      ...(mode ? { mode } : {}),
    },
    headers: mode ? { 'X-App-Mode': mode } : undefined,
    timeout: 12000,
  })
  return res.data
}

export async function createHarvestRecord(payload, mode = null) {
  const res = await apiClient.post(
    '/api/harvest/records',
    { ...payload, ...(mode ? { mode } : {}) },
    { headers: mode ? { 'X-App-Mode': mode } : undefined, timeout: 15000 }
  )
  return res.data
}

export async function updateHarvestRecord(recordId, payload, mode = null) {
  const res = await apiClient.put(
    `/api/harvest/records/${encodeURIComponent(recordId)}`,
    { ...payload, ...(mode ? { mode } : {}) },
    {
      headers: mode ? { 'X-App-Mode': mode } : undefined,
      timeout: 15000,
    }
  )
  return res.data
}

// Standard APMC Mandi Modal Prices / Minimum Support Prices (MSP) reference table (in ₹/quintal)
export const CROP_MARKET_BENCHMARKS = {
  wheat: { price: 2425, msp: 2275, unit: 'quintal', mandiName: 'Nashik APMC', distanceKm: 12 },
  rice: { price: 2320, msp: 2300, unit: 'quintal', mandiName: 'Gondia APMC', distanceKm: 15 },
  maize: { price: 2180, msp: 2090, unit: 'quintal', mandiName: 'Malegaon Mandi', distanceKm: 18 },
  soybean: { price: 4892, msp: 4892, unit: 'quintal', mandiName: 'Latur APMC', distanceKm: 14 },
  cotton: { price: 7121, msp: 7121, unit: 'quintal', mandiName: 'Jalgaon Cotton Yard', distanceKm: 20 },
  sugarcane: { price: 340, msp: 340, unit: 'quintal', mandiName: 'Sahakari Sakhar Karkhana', distanceKm: 8 },
  chickpea: { price: 5440, msp: 5440, unit: 'quintal', mandiName: 'Akola Grain Mandi', distanceKm: 16 },
  pigeon_pea: { price: 7550, msp: 7550, unit: 'quintal', mandiName: 'Gulbarga Tur Mandi', distanceKm: 22 },
  groundnut: { price: 6783, msp: 6783, unit: 'quintal', mandiName: 'Rajkot APMC', distanceKm: 18 },
  mustard: { price: 5650, msp: 5650, unit: 'quintal', mandiName: 'Bharatpur Mandi', distanceKm: 15 },
  black_gram: { price: 7400, msp: 7400, unit: 'quintal', mandiName: 'Latur APMC', distanceKm: 14 },
  lentil: { price: 6700, msp: 6700, unit: 'quintal', mandiName: 'Katni Pulse Yard', distanceKm: 19 },
  finger_millet: { price: 4290, msp: 4290, unit: 'quintal', mandiName: 'Mandya Ragi Market', distanceKm: 11 },
  sorghum: { price: 3371, msp: 3371, unit: 'quintal', mandiName: 'Solapur APMC', distanceKm: 16 },
  pearl_millet: { price: 2625, msp: 2625, unit: 'quintal', mandiName: 'Jaipur Mandi', distanceKm: 17 },
  barley: { price: 1920, msp: 1850, unit: 'quintal', mandiName: 'Alwar Grain Yard', distanceKm: 14 },
  sesame: { price: 9267, msp: 9267, unit: 'quintal', mandiName: 'Unjha APMC', distanceKm: 25 },
  jute: { price: 5050, msp: 5050, unit: 'quintal', mandiName: 'Nadia Jute Market', distanceKm: 10 },
  tomato: { price: 2200, msp: null, unit: 'quintal', mandiName: 'Pimpalgaon APMC', distanceKm: 16 },
  onion: { price: 2650, msp: null, unit: 'quintal', mandiName: 'Lasalgaon Onion Mandi', distanceKm: 24 },
  potato: { price: 1680, msp: null, unit: 'quintal', mandiName: 'Agra Potato Yard', distanceKm: 15 },
  green_chilli: { price: 6200, msp: null, unit: 'quintal', mandiName: 'Nagpur Vegetable Yard', distanceKm: 14 },
  brinjal: { price: 1850, msp: null, unit: 'quintal', mandiName: 'Nashik Fruit & Veg Yard', distanceKm: 11 },
  cabbage: { price: 1400, msp: null, unit: 'quintal', mandiName: 'Pune Gultekdi Mandi', distanceKm: 18 },
  cauliflower: { price: 1950, msp: null, unit: 'quintal', mandiName: 'Pune Gultekdi Mandi', distanceKm: 18 },
  okra: { price: 3200, msp: null, unit: 'quintal', mandiName: 'Mumbai Vashi APMC', distanceKm: 28 },
  garlic: { price: 12500, msp: null, unit: 'quintal', mandiName: 'Mandsaur Garlic Mandi', distanceKm: 20 },
  cucumber: { price: 1750, msp: null, unit: 'quintal', mandiName: 'Nashik APMC', distanceKm: 11 },
  spinach: { price: 1600, msp: null, unit: 'quintal', mandiName: 'Local Subji Mandi', distanceKm: 6 },
  green_peas: { price: 4200, msp: null, unit: 'quintal', mandiName: 'Jabalpur Pea Market', distanceKm: 17 },
  bottle_gourd: { price: 1500, msp: null, unit: 'quintal', mandiName: 'Sinnar Subji Yard', distanceKm: 7 },
  bitter_gourd: { price: 3800, msp: null, unit: 'quintal', mandiName: 'Pune Market Yard', distanceKm: 20 },
  capsicum: { price: 4800, msp: null, unit: 'quintal', mandiName: 'Narayangaon Veg Market', distanceKm: 22 },
  mango: { price: 5200, msp: null, unit: 'quintal', mandiName: 'Ratnagiri Mango Yard', distanceKm: 18 },
  banana: { price: 1850, msp: null, unit: 'quintal', mandiName: 'Jalgaon Banana Mandi', distanceKm: 15 },
  pomegranate: { price: 8900, msp: null, unit: 'quintal', mandiName: 'Sangola Anar Mandi', distanceKm: 26 },
  grapes: { price: 6200, msp: null, unit: 'quintal', mandiName: 'Nashik Grape Yard', distanceKm: 14 },
  watermelon: { price: 1200, msp: null, unit: 'quintal', mandiName: 'Solapur Market', distanceKm: 16 },
  guava: { price: 2900, msp: null, unit: 'quintal', mandiName: 'Rahata Fruit Mandi', distanceKm: 18 },
  papaya: { price: 1750, msp: null, unit: 'quintal', mandiName: 'Nandurbar Mandi', distanceKm: 21 },
  citrus_orange: { price: 4400, msp: null, unit: 'quintal', mandiName: 'Nagpur Orange Market', distanceKm: 15 },
  custard_apple: { price: 4800, msp: null, unit: 'quintal', mandiName: 'Saswad Sitaphal Yard', distanceKm: 22 },
  dragon_fruit: { price: 14000, msp: null, unit: 'quintal', mandiName: 'Kutch Horticulture Hub', distanceKm: 30 },
  apple: { price: 9200, msp: null, unit: 'quintal', mandiName: 'Shimla Dhalli Mandi', distanceKm: 25 },
  coconut: { price: 3200, msp: null, unit: 'quintal', mandiName: 'Tiptur Coconut Market', distanceKm: 16 },
  cashew: { price: 12800, msp: null, unit: 'quintal', mandiName: 'Vengurla Cashew Hub', distanceKm: 20 },
  ginger: { price: 7400, msp: null, unit: 'quintal', mandiName: 'Wayanad Ginger Yard', distanceKm: 18 },
  cardamom: { price: 195000, msp: null, unit: 'quintal', mandiName: 'Spices Board Bodinayakanur', distanceKm: 35 },
  black_pepper: { price: 58000, msp: null, unit: 'quintal', mandiName: 'Kochi Pepper Exchange', distanceKm: 28 },
  cumin: { price: 28400, msp: null, unit: 'quintal', mandiName: 'Unjha Cumin Capital', distanceKm: 20 },
  coriander: { price: 8100, msp: null, unit: 'quintal', mandiName: 'Ramganj Mandi', distanceKm: 24 },
  turmeric: { price: 13500, msp: null, unit: 'quintal', mandiName: 'Sangli Turmeric Mandi', distanceKm: 18 },
  tea: { price: 18000, msp: null, unit: 'quintal', mandiName: 'Kolkata Tea Auction', distanceKm: 30 },
  coffee: { price: 32000, msp: null, unit: 'quintal', mandiName: 'Coffee Board Kushalnagar', distanceKm: 22 },
}

/** Parse duration string from crop catalog into numerical days */
export function parseCropDurationDays(text = '') {
  const str = String(text).toLowerCase()

  // Match pattern like "110 – 130 days" or "100-120 days"
  const daysRange = str.match(/(\d+)\s*(?:–|—|-|to)\s*(\d+)\s*days?/i)
  if (daysRange) {
    const min = Number(daysRange[1])
    const max = Number(daysRange[2])
    return { minDays: min, maxDays: max, avgDays: Math.round((min + max) / 2) }
  }

  // Single days: "90 days"
  const singleDays = str.match(/(\d+)\s*days?/i)
  if (singleDays) {
    const days = Number(singleDays[1])
    return { minDays: Math.round(days * 0.95), maxDays: Math.round(days * 1.05), avgDays: days }
  }

  // Months range: "8 – 10 months"
  const monthsRange = str.match(/(\d+)\s*(?:–|—|-|to)\s*(\d+)\s*months?/i)
  if (monthsRange) {
    const min = Math.round(Number(monthsRange[1]) * 30.4)
    const max = Math.round(Number(monthsRange[2]) * 30.4)
    return { minDays: min, maxDays: max, avgDays: Math.round((min + max) / 2) }
  }

  // Single months: "6 months"
  const singleMonths = str.match(/(\d+)\s*months?/i)
  if (singleMonths) {
    const days = Math.round(Number(singleMonths[1]) * 30.4)
    return { minDays: Math.round(days * 0.95), maxDays: Math.round(days * 1.05), avgDays: days }
  }

  // Default fallback
  return { minDays: 100, maxDays: 125, avgDays: 115 }
}

/** Parse expected yield text into numerical quintals per acre */
export function parseYieldQuintalsPerAcre(yieldText = '', category = 'field_crop') {
  const str = String(yieldText).toLowerCase()

  // Case 1: Tonnes per acre (e.g. "12 – 18 tonnes per acre" or "8 – 14 tonnes")
  const tonnesRange = str.match(/(\d+(?:\.\d+)?)\s*(?:–|—|-|to)\s*(\d+(?:\.\d+)?)\s*tonnes?/i)
  if (tonnesRange) {
    const minT = Number(tonnesRange[1])
    const maxT = Number(tonnesRange[2])
    const avgT = (minT + maxT) / 2
    return { min: minT * 10, max: maxT * 10, avg: Math.round(avgT * 10 * 10) / 10, isTonnes: true }
  }

  // Case 2: Quintals per acre (e.g. "18 – 24 quintals per acre" or "5 – 8 quintals")
  const qRange = str.match(/(\d+(?:\.\d+)?)\s*(?:–|—|-|to)\s*(\d+(?:\.\d+)?)\s*quintals?/i)
  if (qRange) {
    const minQ = Number(qRange[1])
    const maxQ = Number(qRange[2])
    const avgQ = (minQ + maxQ) / 2
    return { min: minQ, max: maxQ, avg: Math.round(avgQ * 10) / 10, isTonnes: false }
  }

  // Case 3: Kilograms (e.g. "800 – 1,200 kg" or "150 – 350 kg")
  const kgRange = str.match(/(\d+(?:,\d+)?)\s*(?:–|—|-|to)\s*(\d+(?:,\d+)?)\s*kg/i)
  if (kgRange) {
    const minKg = Number(kgRange[1].replace(/,/g, ''))
    const maxKg = Number(kgRange[2].replace(/,/g, ''))
    const avgKg = (minKg + maxKg) / 2
    return { min: minKg / 100, max: maxKg / 100, avg: Math.round((avgKg / 100) * 10) / 10, isTonnes: false }
  }

  // Fallback defaults by category
  if (category === 'vegetable') return { min: 80, max: 120, avg: 100, isTonnes: true }
  if (category === 'fruit') return { min: 60, max: 110, avg: 85, isTonnes: true }
  return { min: 16, max: 22, avg: 19, isTonnes: false }
}

/** Parse farm area in acres from text like "6.4 acres" or "2.5" */
export function parseFarmAreaAcres(areaInput) {
  if (typeof areaInput === 'number' && Number.isFinite(areaInput) && areaInput > 0) {
    return Math.max(0.2, Math.min(200, areaInput))
  }
  const str = String(areaInput || '').replace(/,/g, '')
  const match = str.match(/(\d+(?:\.\d+)?)/)
  if (match) {
    const val = Number(match[1])
    if (val > 0) return Math.max(0.2, Math.min(200, val))
  }
  return 5.0 // sensible fallback
}

/** Format Indian Rupees with commas */
export function formatINR(amount) {
  if (!Number.isFinite(amount)) return '₹0'
  const rounded = Math.round(amount)
  return '₹' + rounded.toLocaleString('en-IN')
}

/** Check if combine harvester is standard for this crop */
export function isCombineHarvesterSuitable(cropId = '') {
  const id = cropId.toLowerCase()
  return ['wheat', 'rice', 'paddy', 'soybean', 'chickpea', 'barley', 'maize'].includes(id)
}

/** Calculate complete end-to-end harvest projection */
export function calculateEndToEndHarvestPlan({
  crop,
  farmAreaAcres = 5,
  sowingDateIso,
}) {
  if (!crop) return null

  const cropId = crop.id || 'crop'
  const cropName = crop.name || 'Crop'
  const category = crop.category || 'field_crop'
  const duration = parseCropDurationDays(crop.duration)
  const yieldPerAcre = parseYieldQuintalsPerAcre(crop.harvesting?.expected_yield, category)
  const area = parseFarmAreaAcres(farmAreaAcres)

  // 1. Total Harvest Projection
  const totalQuintals = Math.round(yieldPerAcre.avg * area * 10) / 10
  const totalTonnes = Math.round((totalQuintals / 10) * 10) / 10
  const bagCount50kg = Math.round(totalQuintals * 2) // 50kg standard jute bags
  const crateCount20kg = Math.round(totalQuintals * 5) // 20kg plastic crates for veg/fruit

  // 2. Timeline and Readiness
  const today = new Date()
  let sowDate = sowingDateIso ? new Date(sowingDateIso) : null

  // If no sowing date provided or invalid, compute a realistic sowing date
  if (!sowDate || isNaN(sowDate.getTime())) {
    sowDate = new Date(today)
    sowDate.setDate(sowDate.getDate() - Math.round(duration.avgDays * 0.75))
  }

  const daysElapsed = Math.max(0, Math.round((today - sowDate) / (1000 * 60 * 60 * 24)))
  const harvestStartDate = new Date(sowDate)
  harvestStartDate.setDate(harvestStartDate.getDate() + duration.minDays)

  const harvestEndDate = new Date(sowDate)
  harvestEndDate.setDate(harvestEndDate.getDate() + duration.maxDays)

  const daysRemaining = Math.max(0, Math.round((harvestStartDate - today) / (1000 * 60 * 60 * 24)))
  const readinessPct = Math.min(100, Math.max(5, Math.round((daysElapsed / duration.avgDays) * 100)))

  // 3. Labor & Machinery Planning
  const useMachine = isCombineHarvesterSuitable(cropId, category) && area >= 1.5
  let laborPlan = {}

  if (useMachine) {
    const machineHours = Math.max(1.5, Math.round(area * 1.2 * 10) / 10)
    const machineRatePerHour = 2200 // ₹2,200/hr combine rate in India
    const machineCost = Math.round(machineHours * machineRatePerHour)
    const supportWorkers = Math.max(2, Math.round(area * 1.5))
    const supportDays = 1
    const supportLaborCost = supportWorkers * supportDays * 400
    const totalHarvestCost = machineCost + supportLaborCost

    laborPlan = {
      methodType: 'Combine Harvester + Support Crew',
      iconType: 'tractor',
      summary: `Book 1 Combine Harvester (${machineHours} hrs) plus ${supportWorkers} crew members for bagging & field unloading.`,
      crewSize: supportWorkers,
      operationDays: 1,
      machineHours,
      estimatedCost: totalHarvestCost,
      costBreakdown: `Machinery: ${formatINR(machineCost)} (${machineHours} hrs @ ₹${machineRatePerHour}/hr) + Labor: ${formatINR(supportLaborCost)}`,
      actionWindow: daysRemaining <= 7 ? 'Urgent — Reserve Harvester Slot Now' : 'Reserve Harvester 7–10 days before harvest date',
    }
  } else {
    // Manual harvesting (Fruits, Vegetables, Cotton, Turmeric, Sugarcane)
    let workersPerAcre = 6
    let days = 2

    if (category === 'vegetable') {
      workersPerAcre = 8
      days = Math.max(2, Math.round(area * 1.2))
    } else if (category === 'fruit') {
      workersPerAcre = 6
      days = Math.max(2, Math.round(area * 1.0))
    } else if (['cotton', 'sugarcane'].includes(cropId)) {
      workersPerAcre = 8
      days = Math.max(3, Math.round(area * 1.5))
    }

    const totalCrew = Math.max(4, Math.round(workersPerAcre * Math.min(area, 3)))
    const workerDays = Math.round(workersPerAcre * area * 2)
    const wagePerDay = 380
    const totalLaborCost = workerDays * wagePerDay

    laborPlan = {
      methodType: 'Manual Picking / Sickle Harvesting Crew',
      iconType: 'users',
      summary: `${totalCrew} experienced harvesters needed across ${days} days for careful picking and stacking.`,
      crewSize: totalCrew,
      operationDays: days,
      machineHours: 0,
      estimatedCost: totalLaborCost,
      costBreakdown: `${workerDays} worker-days @ ₹${wagePerDay}/day = ${formatINR(totalLaborCost)}`,
      actionWindow: daysRemaining <= 7 ? 'Urgent — Confirm Labor Contractor Crew' : 'Book Local Harvest Crew 10 days in advance',
    }
  }

  // 4. Storage & Curing Planning
  const isGrainOrPulse = ['field_crop'].includes(category) && !['sugarcane', 'cotton'].includes(cropId)
  const isPerishable = category === 'vegetable' || category === 'fruit'

  const storageSpaceSqFt = Math.round(totalQuintals * 1.2) // ~1.2 sq. ft. per bagged quintal with aisle space
  const storagePlan = {
    targetMoisture: isGrainOrPulse ? '10% – 12%' : isPerishable ? '85%–90% RH (Cool Shed)' : '8% – 10%',
    curingInstructions: crop.storage?.curing_drying || 'Sun-dry produce on clean tarpaulins for 2–3 days until recommended moisture is reached.',
    conditions: crop.storage?.conditions || 'Store in clean, fumigated bags stacked on raised wooden dunnage; ensure rodent and damp protection.',
    shelfLife: crop.storage?.shelf_life || '6–12 months in airtight fumigated storage',
    capacityNeededQuintals: totalQuintals,
    storageSpaceSqFt: Math.max(80, storageSpaceSqFt),
    containersNeeded: isPerishable
      ? `${crateCount20kg} plastic crates (20 kg each)`
      : `${bagCount50kg} gunny/polypropylene bags (50 kg each)`,
  }

  // 5. Logistics & Transport Planning
  let recommendedVehicle = ''
  let estimatedTrips = 1

  if (totalQuintals <= 15) {
    recommendedVehicle = '3-Wheeler Cargo Auto / Piaggio Ape (Capacity ~15 q)'
    estimatedTrips = 1
  } else if (totalQuintals <= 50) {
    recommendedVehicle = 'Tractor-Trolley (Standard 2-Wheel, Capacity 40–50 q)'
    estimatedTrips = 1
  } else if (totalQuintals <= 100) {
    recommendedVehicle = 'Tractor-Trolley (2 Trips) or Light Commercial Vehicle (Eicher / Tata 407)'
    estimatedTrips = 2
  } else {
    recommendedVehicle = 'Heavy Commercial Truck (10-Wheel) or Multiple Tractor Trips'
    estimatedTrips = Math.ceil(totalQuintals / 50)
  }

  const marketRef = CROP_MARKET_BENCHMARKS[cropId] || {
    price: 3500,
    msp: null,
    unit: 'quintal',
    mandiName: 'Nearest District APMC',
    distanceKm: 14,
  }

  const transportCostPerTrip = 800 + (marketRef.distanceKm * 40)
  const totalTransportCost = transportCostPerTrip * estimatedTrips

  const transportPlan = {
    vehicleType: recommendedVehicle,
    trips: estimatedTrips,
    distanceKm: marketRef.distanceKm,
    destinationMandi: marketRef.mandiName,
    estimatedCost: totalTransportCost,
    checklistNotice: 'Ensure clean heavy-duty waterproof tarpaulin is strapped on open trolleys to safeguard against sudden rainfall.',
  }

  // 6. Market, Revenue & Profit Projection
  const benchmarkPrice = marketRef.price
  const grossRevenue = Math.round(totalQuintals * benchmarkPrice)
  const totalHarvestExpenses = laborPlan.estimatedCost + transportPlan.estimatedCost + Math.round(totalQuintals * 40) // bags & handling
  const netHarvestProfit = Math.max(0, grossRevenue - totalHarvestExpenses)

  const marketPlan = {
    modalPricePerQuintal: benchmarkPrice,
    mspPricePerQuintal: marketRef.msp,
    grossRevenue,
    estimatedHarvestExpenses: totalHarvestExpenses,
    netHarvestProfit,
    nearbyMandi: marketRef.mandiName,
    distanceKm: marketRef.distanceKm,
    marketTips: crop.market_tips || 'Sell at authorized APMC Mandis or register on e-NAM portal to compare real-time buyer bids.',
    marketScope: crop.market_scope || 'Strong domestic and local mandis demand with reliable daily liquidity.',
  }

  return {
    crop,
    cropId,
    cropName,
    category,
    farmAreaAcres: area,
    sowingDate: sowDate.toISOString().split('T')[0],
    daysElapsed,
    durationDays: duration.avgDays,
    daysRemaining,
    readinessPct,
    harvestWindow: {
      startDate: harvestStartDate.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }),
      endDate: harvestEndDate.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }),
    },
    yield: {
      perAcre: yieldPerAcre.avg,
      totalQuintals,
      totalTonnes,
      bagCount50kg,
      crateCount20kg,
      rawExpectedText: crop.harvesting?.expected_yield,
    },
    indicators: crop.harvesting?.indicators || 'Stalks turn golden, pods snap cleanly, and moisture drops to standard levels.',
    method: crop.harvesting?.method || 'Careful manual cutting or combine harvester operation during dry sunny hours.',
    laborPlan,
    storagePlan,
    transportPlan,
    marketPlan,
  }
}
