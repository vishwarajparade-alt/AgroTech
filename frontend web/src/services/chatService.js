import apiClient, { API_BASE_URL, mockResponse } from './api.js'
import { getCurrentWeather, getForecast } from './weatherService.js'

export async function transcribeVoice(blob, language = 'auto') {
  const form = new FormData()
  const extension = blob.type.includes('mp4') ? 'mp4' : blob.type.includes('ogg') ? 'ogg' : blob.type.includes('wav') ? 'wav' : 'webm'
  form.append('file', blob, `recording.${extension}`)
  form.append('language', language)
  // Do not set multipart Content-Type manually. Axios adds the required boundary;
  // a missing boundary causes Brave/Safari recordings to reach FastAPI as no file.
  const response = await apiClient.post('/api/voice/transcribe', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 95000,
  })
  return response.data
}

export async function getVoiceStatus() {
  const response = await apiClient.get('/api/voice/status', { timeout: 5000 })
  return response.data
}

/**
 * Check backend LLM, RAG, Comparison, and Ollama status
 */
export async function getChatEngineStatus() {
  try {
    const res = await apiClient.get('/api/chat/status', { timeout: 4000 })
    return res.data
  } catch {
    return {
      ollama: { available: false, default_model: 'llama3.1:8b', models: [] },
      gemini: { configured: false },
      huggingface: { configured: false },
      rag: { crops_indexed: 55, topics_indexed: 11 },
      comparison_engine: { available: true },
      active_primary_llm: 'offline_rule_engine',
    }
  }
}

function buildFarmerPayload(farmer) {
  if (!farmer) return null
  return {
    name: farmer.name,
    state: farmer.state,
    district: farmer.district,
    location: farmer.location,
    village: farmer.village,
    farmArea: farmer.farmArea,
    soilType: farmer.soilType,
    waterAvailability: farmer.waterAvailability || farmer.water,
    waterSource: farmer.waterSource || farmer.waterAvailability || farmer.water,
    currentCrop: farmer.currentCrop || farmer.primaryCrop,
    primaryCrop: farmer.primaryCrop || farmer.currentCrop,
    season: farmer.season,
    language: farmer.language,
  }
}

async function resolveOptionalWeather(message, farmer) {
  if (!/weather|rain|forecast|climate|spray|heat|frost|हवामान|पाऊस|मौसम|बारिश/i.test(message)) {
    return null
  }
  try {
    const [current, forecast] = await Promise.all([getCurrentWeather(farmer), getForecast(farmer)])
    return { ...current, forecast }
  } catch {
    return null
  }
}

/**
 * Upload and analyze a plant leaf image inside the chat stream
 */
export async function analyzePlantImageInChat(file, crop = '', language = 'auto', question = '') {
  const form = new FormData()
  form.append('file', file)
  if (crop) form.append('crop', crop)
  form.append('language', language || 'auto')
  if (question) form.append('question', question)

  const response = await apiClient.post('/api/chat/analyze-image', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 90000,
  })
  return response.data
}

/**
 * Progressive SSE streaming chat endpoint with graceful fallback to /api/chat
 */
export async function sendMessageStream(message, farmer = null, selectedModel = null, language = 'auto', history = [], onDelta = null) {
  const weather = await resolveOptionalWeather(message, farmer)
  const bodyPayload = {
    message,
    language: language || farmer?.language || 'auto',
    history: history.slice(-12),
    model: selectedModel || undefined,
    farmer: buildFarmerPayload(farmer),
    weather,
  }

  try {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 50000)
    const token = localStorage.getItem('agrotech_token')
    const headers = { 'Content-Type': 'application/json' }
    if (token) headers.Authorization = `Bearer ${token}`

    const base = API_BASE_URL ? API_BASE_URL.replace(/\/$/, '') : ''
    const res = await fetch(`${base}/api/chat/stream`, {
      method: 'POST',
      headers,
      body: JSON.stringify(bodyPayload),
      signal: controller.signal,
    })
    clearTimeout(timer)

    if (!res.ok || !res.body) {
      throw new Error(`Stream unavailable (${res.status})`)
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''
    let accumulated = ''
    let finalPayload = null

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n\n')
      buffer = lines.pop() || ''

      for (const block of lines) {
        const line = block.trim()
        if (!line.startsWith('data:')) continue
        try {
          const parsed = JSON.parse(line.slice(5).trim())
          if (parsed.delta) {
            accumulated += parsed.delta
            if (typeof onDelta === 'function') onDelta(accumulated)
          } else if (parsed.done && parsed.payload) {
            finalPayload = parsed.payload
          }
        } catch {
          // Ignore malformed chunk and continue reading stream
        }
      }
    }

    if (finalPayload) return finalPayload
    if (accumulated) {
      return { type: 'text', content: accumulated, source: 'agrotech-rag-engine', model: selectedModel || 'verified-agri-knowledge' }
    }
    throw new Error('Empty stream payload')
  } catch {
    return sendMessage(message, farmer, selectedModel, language, history, weather)
  }
}

/**
 * Standard request/response endpoint with local intent fallback if backend unreachable
 */
export async function sendMessage(message, farmer = null, selectedModel = null, language = null, history = [], preloadedWeather = null) {
  let weather = preloadedWeather
  try {
    if (!weather) {
      weather = await resolveOptionalWeather(message, farmer)
    }
    const res = await apiClient.post('/api/chat', {
      message,
      language: language || farmer?.language || 'auto',
      history: history.slice(-12),
      model: selectedModel || undefined,
      farmer: buildFarmerPayload(farmer),
      weather,
    }, { timeout: 50000 })
    return res.data
  } catch (error) {
    console.warn('Backend chat unreachable, utilizing local intent engine:', error)
    const text = message.toLowerCase()
    const lang = language && language !== 'auto' ? language : (farmer?.language || 'English')
    let type = 'text'
    let content = lang === 'Marathi'
      ? 'बॅकएंड सर्व्हरशी संपर्क होऊ शकला नाही. कृपया सर्व्हर सुरू असल्याची खात्री करा आणि पुन्हा प्रयत्न करा.'
      : lang === 'Hindi'
        ? 'बैकएंड सर्वर से संपर्क नहीं हो पाया। कृपया सर्वर चालू होने की पुष्टि करें और दोबारा प्रयास करें।'
        : 'I could not reach the AgroTech backend right now. Please verify the backend server is running and try again.'

    if (/weather|rain|forecast|climate|हवामान|पाऊस|मौसम|बारिश/.test(text) && weather) {
      type = 'weather'
      const today = weather?.forecast?.[0]
      content = `For ${weather.location}: ${weather.condition}, ${weather.temperature}°C now, humidity ${weather.humidity}%, rain probability ${today?.rain ?? '—'}%.`
    }

    const res = await mockResponse({
      type,
      content,
      source: 'offline',
      model: 'local-fallback',
      sources: [],
      suggestions: [],
    }, 400)
    return res.data
  }
}
