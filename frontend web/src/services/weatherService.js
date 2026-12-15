import apiClient from './api.js'

const weatherRequests = new Map()

export function getFarmerLocation(profile) {
  if (typeof profile === 'string') return profile.trim()
  if (profile?.weatherLocation?.trim()) return profile.weatherLocation.trim()
  const savedParts = [profile?.village, profile?.district, profile?.state]
    .filter((part) => typeof part === 'string' && part.trim())
    .map((part) => part.trim())
  return savedParts.length ? savedParts.join(', ') : (profile?.location || profile?.city || '').trim()
}

async function getWeather(profile) {
  const location = getFarmerLocation(profile)
  if (!location) throw new Error('Add your village, district, or state in your farmer profile to see local weather.')
  const cached = weatherRequests.get(location)
  if (cached && cached.expiresAt > Date.now()) return cached.promise
  const request = apiClient.get('/api/weather', { params: { location }, timeout: 30000 }).then((response) => response.data)
  weatherRequests.set(location, { promise: request, expiresAt: Date.now() + 10 * 60 * 1000 })
  try {
    return await request
  } catch (error) {
    weatherRequests.delete(location)
    throw error
  }
}

export async function getWeatherSnapshot(profile) {
  return getWeather(profile)
}

export async function getCurrentWeather(profile) {
  const data = await getWeather(profile)
  return { ...data.current, location: data.location, source: data.source }
}

export async function getForecast(profile) {
  return (await getWeather(profile)).forecast
}

export async function getFarmingAdvisory(profile) {
  const data = await getWeather(profile)
  const today = data.forecast[0]
  const advisories = []

  if (today?.rain >= 60) {
    advisories.push({
      title: 'Rain planning',
      detail: `Rain probability is ${today.rain}% today. Check field drainage and protect harvested produce; follow product-label rain-free intervals before spraying.`,
      tone: 'sky',
    })
  } else if (today?.rain != null && today.rain <= 20) {
    advisories.push({
      title: 'Check soil moisture',
      detail: `Rain probability is ${today.rain}% today. Check moisture in the root zone before deciding whether irrigation is needed.`,
      tone: 'wheat',
    })
  }

  advisories.push({
    title: 'Use local field conditions',
    detail: 'Forecasts can change. Check soil moisture, crop stage, and the latest local advisories before irrigation or spraying.',
    tone: 'earth',
  })
  return advisories
}
