import apiClient, { mockResponse } from './api.js'
import { getFarmerCropGuide } from './knowledgeService.js'
import { getWeatherSnapshot } from './weatherService.js'

const soil = {
  ph: 6.7,
  nitrogen: 62,
  phosphorus: 38,
  potassium: 71,
  moisture: 54,
  organicCarbon: 0.8,
  soilType: 'Black Cotton Soil',
  waterAvailability: 'Moderate (borewell + canal)',
  healthScore: 79,
}

export async function getSoilAnalysis() {
  const res = await mockResponse(soil)
  return res.data
}

export async function getCropRecommendations(formValues) {
  const res = await apiClient.post('/api/crop/recommend', formValues || {}, { timeout: 15000 })
  return res.data
}

function optionalNumber(value) {
  const number = Number(value)
  return value === undefined || value === null || value === '' || !Number.isFinite(number) ? null : number
}

function areaInAcres(value) {
  const text = String(value || '').trim()
  const match = text.match(/[\d,]+(?:\.\d+)?/)
  if (!match) return null
  const area = Number(match[0].replace(/,/g, ''))
  if (!Number.isFinite(area) || area <= 0) return null
  const unit = text.slice(match.index + match[0].length).toLowerCase()
  if (/\b(ha|hectare|hectares)\b/.test(unit)) return area * 2.47105
  if (!unit || /\b(ac|acre|acres)\b/.test(unit)) return area
  return null
}

function forecastSummary(days = []) {
  const highs = days.map((day) => optionalNumber(day.temp)).filter((value) => value !== null)
  const lows = days.map((day) => optionalNumber(day.low)).filter((value) => value !== null)
  const rain = days.map((day) => optionalNumber(day.rainfallMm)).filter((value) => value !== null)
  return {
    forecast_temperature: highs.length || lows.length ? {
      min: lows.length ? Math.min(...lows) : Math.min(...highs),
      max: highs.length ? Math.max(...highs) : Math.max(...lows),
    } : null,
    forecast_rainfall: rain.length === days.length && rain.length ? rain.reduce((sum, value) => sum + value, 0) : null,
    forecast_period: days.length ? `${days[0].day} to ${days[days.length - 1].day}` : null,
  }
}

function parseScore(value) {
  const match = String(value ?? '').match(/(\d+(?:\.\d+)?)/)
  return match ? Math.max(0, Math.min(100, Number(match[1]))) : null
}

function normalizeCropName(value = '') {
  return value.toLocaleLowerCase().replace(/[^\p{L}\p{N}]/gu, '')
}

function temperatureScore(climateRange, forecast = []) {
  const match = String(climateRange || '').match(/(-?\d+(?:\.\d+)?)\s*°?\s*C?\s*(?:–|—|-|to)\s*(-?\d+(?:\.\d+)?)\s*°?\s*C/i)
  if (!match) return null
  const lower = Number(match[1])
  const upper = Number(match[2])
  const dailyTemperatures = forecast.map((day) => {
    const high = optionalNumber(day.temp)
    const low = optionalNumber(day.low)
    if (high === null && low === null) return null
    const center = high !== null && low !== null ? (high + low) / 2 : high ?? low
    const distance = Math.max(lower - center, center - upper, 0)
    return Math.max(0, Math.round(100 - distance * 12))
  }).filter((score) => score !== null)
  if (!dailyTemperatures.length) return null
  return Math.round(dailyTemperatures.reduce((sum, score) => sum + score, 0) / dailyTemperatures.length)
}

function waterAvailabilityScore(available, cropNeed) {
  const level = (value) => {
    const text = String(value || '').toLowerCase()
    if (/\blow\b|limited|scarce|rain[- ]?fed|very low/.test(text)) return 'low'
    if (/\bhigh\b|abundant|assured|plentiful/.test(text)) return 'high'
    if (/moderate|medium|borewell|canal|drip|regular/.test(text)) return 'moderate'
    return null
  }
  const supply = level(available)
  const need = level(cropNeed)
  if (!supply || !need) return null
  const scores = {
    low: { low: 100, moderate: 55, high: 0 },
    moderate: { low: 90, moderate: 100, high: 55 },
    high: { low: 90, moderate: 100, high: 100 },
  }
  return scores[supply][need]
}

function fieldFitScore(recommendation, cropName) {
  const assessment = recommendation?.crop_interest_assessment
  const assessedName = normalizeCropName(assessment?.crop_name || '')
  if (assessment?.field_fit && (!cropName || assessedName === normalizeCropName(cropName))) {
    return parseScore(assessment.field_fit.suitability_score)
  }
  const match = recommendation?.recommended_crops?.find((crop) => normalizeCropName(crop.crop_name) === normalizeCropName(cropName))
  return parseScore(match?.suitability_score)
}

/** Compose current profile, Soil & Water Analysis, crop recommendation, and online weather into an explainable compatibility score. */
export async function getCropSuccessScore(profile = {}) {
  const warnings = []
  const savedInputs = profile?.cropRecommendationInputs || {}
  const savedInputsForRecommendation = Object.fromEntries(Object.entries(savedInputs).filter(([key]) => key !== 'total_budget'))
  const weatherProfile = savedInputs.location
    ? { ...profile, weatherLocation: savedInputs.location }
    : profile
  const [soilResult, weatherResult, cropGuideResult] = await Promise.allSettled([
    getSoilAnalysis(),
    getWeatherSnapshot(weatherProfile),
    profile?.currentCrop ? getFarmerCropGuide(profile.currentCropId, profile.currentCrop) : Promise.resolve(null),
  ])
  const soilData = soilResult.status === 'fulfilled' ? soilResult.value : null
  const displayedSoilData = soilData ? {
    ...soilData,
    soilType: savedInputs.soil_type || profile.soilType || soilData.soilType,
    ph: optionalNumber(savedInputs.soil_ph ?? profile.soilPh) ?? soilData.ph,
    nitrogen: savedInputs.nitrogen ?? profile.nitrogen ?? soilData.nitrogen,
    phosphorus: savedInputs.phosphorus ?? profile.phosphorus ?? soilData.phosphorus,
    potassium: savedInputs.potassium ?? profile.potassium ?? soilData.potassium,
    waterAvailability: savedInputs.water_availability || profile.waterAvailability || soilData.waterAvailability,
  } : null
  const weather = weatherResult.status === 'fulfilled' ? weatherResult.value : null
  const cropGuide = cropGuideResult.status === 'fulfilled' ? cropGuideResult.value : null

  if (soilResult.status === 'rejected') warnings.push('Soil & Water Analysis data could not be loaded.')
  if (soilResult.status === 'fulfilled') warnings.push('Soil & Water Analysis currently returns sample readings; replace them with a current farm soil test for a field-specific risk score.')
  if (weatherResult.status === 'rejected') warnings.push(weatherResult.reason?.message || 'Live local weather is unavailable.')
  if (cropGuideResult.status === 'rejected' || (profile?.currentCrop && !cropGuide)) warnings.push('A detailed guide for the selected crop is unavailable; crop-specific weather and water fit may be missing.')
  if (!profile?.currentCrop) warnings.push('Choose a crop in AI Crop Recommendation to calculate a crop-specific score.')

  const forecast = weather?.forecast || []
  const forecastData = forecastSummary(forecast)
  let recommendation = null
  if (profile?.currentCrop) {
    try {
      recommendation = await getCropRecommendations({
        ...savedInputsForRecommendation,
        location: weather?.location || savedInputs.location || [profile.village, profile.district, profile.state].filter(Boolean).join(', ') || null,
        latitude: weather?.latitude ?? savedInputs.latitude ?? null,
        longitude: weather?.longitude ?? savedInputs.longitude ?? null,
        state_country: weather?.stateCountry || savedInputs.state_country || (profile.state ? `${profile.state}, India` : null),
        district: weather?.district || savedInputs.district || profile.district || null,
        crop_interest: profile.currentCrop,
        season: savedInputs.season || profile.season || null,
        soil_type: savedInputs.soil_type || profile.soilType || soilData?.soilType || null,
        soil_ph: optionalNumber(savedInputs.soil_ph ?? profile.soilPh ?? soilData?.ph),
        nitrogen: savedInputs.nitrogen ?? profile.nitrogen ?? null,
        phosphorus: savedInputs.phosphorus ?? profile.phosphorus ?? null,
        potassium: savedInputs.potassium ?? profile.potassium ?? null,
        water_availability: savedInputs.water_availability || profile.waterAvailability || soilData?.waterAvailability || null,
        farm_area: profile.farmArea || savedInputs.farm_area || null,
        temperature: optionalNumber(weather?.current?.temperature),
        humidity: optionalNumber(weather?.current?.humidity),
        rainfall: optionalNumber(weather?.current?.rainfall),
        wind_speed: optionalNumber(weather?.current?.wind),
        weather_condition: weather?.current?.condition || null,
        forecast_rainfall: forecastData.forecast_rainfall,
        forecast_temperature: forecastData.forecast_temperature,
        forecast_period: forecastData.forecast_period,
      })
    } catch (error) {
      warnings.push(error.response?.data?.detail || 'AI Crop Recommendation could not be refreshed; crop-fit data is missing.')
    }
  }
  if (Array.isArray(recommendation?.warnings)) warnings.push(...recommendation.warnings)

  const weights = { crop: 0.4, weather: 0.3, soil: 0.2, water: 0.1 }
  const factors = []
  const cropFit = fieldFitScore(recommendation, profile?.currentCrop)
  if (cropFit !== null) factors.push({ label: 'AI Crop Recommendation fit', value: cropFit, weight: weights.crop, detail: 'Field fit for your selected crop from the recommendation engine, using season, soil, pH, and irrigation inputs.' })
  else warnings.push('The selected crop does not have a crop-fit score in the connected recommendation profiles.')

  const weatherFit = temperatureScore(cropGuide?.climate?.temperature, forecast)
  if (weatherFit !== null) factors.push({ label: '7-day weather fit', value: weatherFit, weight: weights.weather, detail: `Forecast daily temperatures compared with the crop guide range (${cropGuide.climate.temperature}).` })
  else warnings.push('A crop temperature range or usable live forecast was unavailable, so weather was not scored.')

  const soilHealth = parseScore(soilData?.healthScore)
  if (soilHealth !== null) factors.push({ label: 'Soil health', value: soilHealth, weight: weights.soil, detail: 'Current Soil & Water Analysis health score; crop-specific soil fit is included in the recommendation factor when available.' })

  const availableWater = savedInputs.water_availability || profile?.waterAvailability || soilData?.waterAvailability
  const waterFit = waterAvailabilityScore(availableWater, cropGuide?.water_need || cropGuide?.water?.requirement)
  if (waterFit !== null) factors.push({ label: 'Water availability', value: waterFit, weight: weights.water, detail: `Farm irrigation availability compared with the selected crop’s ${cropGuide.water_need || 'guide'} water need.` })
  else warnings.push('Water availability or crop water demand was unavailable, so water was not scored.')

  const totalWeight = factors.reduce((sum, factor) => sum + factor.weight, 0)
  const score = totalWeight ? Math.round(factors.reduce((sum, factor) => sum + factor.value * factor.weight, 0) / totalWeight) : null
  const breakdown = factors.map((factor) => ({ ...factor, weightPercent: Math.round(factor.weight / totalWeight * 100) }))
  const localContext = recommendation?.local_crop_context
  const localProduction = localContext?.available
    ? localContext.crops?.find((crop) => normalizeCropName(crop.crop_name) === normalizeCropName(profile?.currentCrop)) || null
    : null
  const suggestions = []
  if ((factors.find((factor) => factor.label === 'AI Crop Recommendation fit')?.value ?? 100) < 60) {
    const alternative = recommendation?.best_crop?.crop_name
    suggestions.push(alternative && normalizeCropName(alternative) !== normalizeCropName(profile?.currentCrop)
      ? `Your recommendation currently ranks ${alternative} as a stronger match. Compare its water, soil, and budget needs before changing crops.`
      : 'Review the selected crop against your season, soil test, pH, and irrigation details with your local KVK.')
  }
  if ((factors.find((factor) => factor.label === '7-day weather fit')?.value ?? 100) < 60) {
    suggestions.push('The next 7-day temperatures differ from the crop guide range; confirm the sowing window and check your local forecast again before field operations.')
  }
  if ((factors.find((factor) => factor.label === 'Soil health')?.value ?? 100) < 60) {
    suggestions.push('Review a recent soil test with an agricultural officer before deciding on soil amendments or fertilizer doses.')
  }
  if ((factors.find((factor) => factor.label === 'Water availability')?.value ?? 100) < 60) {
    suggestions.push('Plan water for critical crop stages or compare crops that better fit your available irrigation.')
  }
  if (!suggestions.length && score !== null) suggestions.push('Keep checking local weather and soil moisture through the crop season; this score uses only the data currently available.')

  return {
    score,
    breakdown,
    dataCoverage: Math.round(totalWeight * 100),
    cropName: profile?.currentCrop || 'Crop not selected',
    location: weather?.location || savedInputs.location || [profile?.village, profile?.district, profile?.state].filter(Boolean).join(', ') || 'Location not provided',
    weatherSource: weather?.source || null,
    observedAt: weather?.current?.observedAt || null,
    forecastPeriod: forecastData.forecast_period,
    currentWeather: weather?.current || null,
    forecast,
    soilData: displayedSoilData,
    recommendation,
    selectedRecommendation: recommendation?.recommended_crops?.find((crop) => normalizeCropName(crop.crop_name) === normalizeCropName(profile?.currentCrop)) || null,
    localProduction: localProduction ? { ...localProduction, district: localContext.district, year: localContext.latest_year, sourceUrl: localContext.source_url } : null,
    suggestions,
    warnings: [...new Set(warnings)],
  }
}

/** Build the Risk Index from Crop Success factors plus the available crop-budget reference. */
export async function getRiskIndex(profile = {}) {
  const cropFit = await getCropSuccessScore(profile)
  const baseRiskFactors = cropFit.breakdown.map((factor) => ({
    label: factor.label === 'AI Crop Recommendation fit'
      ? 'Crop recommendation mismatch'
      : factor.label === '7-day weather fit'
        ? 'Weather forecast exposure'
        : factor.label === 'Soil health'
          ? 'Soil health exposure'
          : factor.label === 'Water availability'
            ? 'Water availability exposure'
            : `${factor.label} risk`,
    value: 100 - factor.value,
    weight: factor.weight * 0.9,
    detail: factor.detail,
  }))
  const totalBudget = optionalNumber(profile?.totalBudget ?? cropFit.recommendation?.budget_context?.total_budget)
  const farmAreaAcres = areaInAcres(profile?.farmArea || cropFit.recommendation?.budget_context?.farm_area_acres)
  const budgetPerAcre = optionalNumber(cropFit.recommendation?.budget_context?.budget_per_acre) ?? (totalBudget && farmAreaAcres ? totalBudget / farmAreaAcres : null)
  const referenceCostPerAcre = optionalNumber(cropFit.selectedRecommendation?.estimated_cost_per_acre)
  const budgetFit = budgetPerAcre > 0 && referenceCostPerAcre > 0
    ? Math.min(100, Math.round(budgetPerAcre / referenceCostPerAcre * 100))
    : null
  const breakdown = [...baseRiskFactors]
  if (budgetFit !== null) {
    breakdown.push({
      label: 'Budget affordability risk',
      value: 100 - budgetFit,
      weight: 0.1,
      detail: `Compares your saved Budget Optimizer amount per acre with the ${cropFit.selectedRecommendation.cost_reference_year || cropFit.recommendation?.budget_context?.reference_year || 'historical'} published cultivation-cost reference. This is not a current local quote.`,
    })
  }
  const totalWeight = breakdown.reduce((sum, factor) => sum + factor.weight, 0)
  const score = totalWeight
    ? Math.round(breakdown.reduce((sum, factor) => sum + factor.value * factor.weight, 0) / totalWeight)
    : null
  const normalizedBreakdown = breakdown.map(({ weight, ...factor }) => ({ ...factor, weightPercent: Math.round(weight / totalWeight * 100) }))
  const dataCoverage = Math.round(totalWeight * 100)
  const level = score == null ? 'Unavailable' : score > 60 ? 'High Risk' : score > 30 ? 'Medium Risk' : 'Low Risk'
  const suggestions = []

  if (cropFit.score == null) {
    suggestions.push(profile?.currentCrop
      ? 'Confirm your farm location, crop season, soil, and water details in AI Crop Recommendation, then refresh this index.'
      : 'Choose a crop in AI Crop Recommendation and add your farm location, then refresh this index.')
  }
  for (const factor of normalizedBreakdown) {
    if (factor.value < 40) continue
    if (factor.label.startsWith('Crop recommendation')) {
      const alternative = cropFit.recommendation?.best_crop?.crop_name
      suggestions.push(alternative && normalizeCropName(alternative) !== normalizeCropName(cropFit.cropName)
        ? `${alternative} currently has a stronger recommendation fit. Compare its water, soil, and budget needs before changing your crop.`
        : 'Review the selected crop against the recommendation details and your latest field conditions before planting.')
    } else if (factor.label.startsWith('Weather')) {
      suggestions.push('Check the local forecast again before sowing or spraying, and adjust field operations if the forecast changes.')
    } else if (factor.label.startsWith('Soil')) {
      suggestions.push('Use a recent soil test to confirm pH and nutrient levels before making fertilizer or amendment decisions.')
    } else if (factor.label.startsWith('Water')) {
      suggestions.push('Plan irrigation around the crop’s critical growth stages and the water available on your farm.')
    } else if (factor.label.startsWith('Budget')) {
      suggestions.push('Your entered budget is below a historical cultivation-cost reference. Confirm current seed, labour, irrigation, and input costs locally before committing funds.')
    }
  }
  if (totalBudget && budgetFit === null) {
    suggestions.push('Your saved budget was not compared because a published crop-cost reference or convertible farm area was unavailable.')
  }
  if (!suggestions.length && score != null) {
    suggestions.push('Continue monitoring local weather and field moisture; refresh the index when your crop, soil, or water information changes.')
  }

  return {
    score,
    level,
    successScore: cropFit.score,
    breakdown: normalizedBreakdown,
    dataCoverage,
    cropName: cropFit.cropName,
    location: cropFit.location,
    currentWeather: cropFit.currentWeather,
    weatherSource: cropFit.weatherSource,
    observedAt: cropFit.observedAt,
    forecastPeriod: cropFit.forecastPeriod,
    forecast: cropFit.forecast,
    soilData: cropFit.soilData,
    recommendation: cropFit.recommendation,
    selectedRecommendation: cropFit.selectedRecommendation,
    budgetContext: {
      ...(cropFit.recommendation?.budget_context || {}),
      total_budget: totalBudget,
      farm_area_acres: farmAreaAcres,
      budget_per_acre: budgetPerAcre,
    },
    localProduction: cropFit.localProduction,
    suggestions: [...new Set(suggestions)],
    warnings: cropFit.warnings,
  }
}
