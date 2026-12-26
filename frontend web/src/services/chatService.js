import apiClient, { API_BASE_URL, clearAuthSession, refreshAccessToken } from './api.js'
import { getCurrentWeather, getForecast } from './weatherService.js'

const CLIENT_ID_STORAGE_KEY = 'agrotech_chat_client_id'

export function getChatClientId() {
  try {
    let cid = localStorage.getItem(CLIENT_ID_STORAGE_KEY)
    if (!cid || cid.length < 16) {
      const rand =
        typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID().replace(/-/g, '')
          : `${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 14)}${Math.random().toString(36).slice(2, 10)}`
      cid = `guest_${rand}`
      localStorage.setItem(CLIENT_ID_STORAGE_KEY, cid)
    }
    return cid
  } catch {
    return 'guest_ephemeral_session_01'
  }
}

function getChatHeaders(extra = {}) {
  return {
    'X-Chat-Client-Id': getChatClientId(),
    ...extra,
  }
}

export function extractChatErrorMessage(error, fallback = 'Could not reach the AI assistant right now.') {
  if (!error) return fallback
  if (error?.name === 'AbortError' || error?.code === 'ERR_CANCELED') {
    return 'Generation stopped.'
  }
  const detail = error?.response?.data?.detail ?? error?.detail
  if (detail && typeof detail === 'object') {
    return detail.message || fallback
  }
  if (typeof detail === 'string' && detail.trim()) {
    return detail.trim()
  }
  return error?.message || fallback
}

export async function transcribeVoice(blob, language = 'auto') {
  const form = new FormData()
  const extension = blob.type.includes('mp4') ? 'mp4' : blob.type.includes('ogg') ? 'ogg' : blob.type.includes('wav') ? 'wav' : 'webm'
  form.append('file', blob, `recording.${extension}`)
  form.append('language', language)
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

export async function getChatEngineStatus() {
  try {
    const res = await apiClient.get('/api/chat/status', { timeout: 8000 })
    return res.data
  } catch {
    return {
      configured: false,
      active_primary_provider: null,
      active_default_model: null,
      providers: {
        ollama: { enabled: false, configured: false, reachable: false, default_model: 'llama3.2:3b' },
        cloudflare: { configured: false, default_model: '@cf/meta/llama-3.2-3b-instruct' },
        gemini: { configured: false, default_model: 'gemini-3.5-flash-lite' },
        openai: { configured: false, default_model: 'gpt-4o-mini' },
        huggingface: { configured: false, default_model: 'Qwen/Qwen2.5-7B-Instruct' },
      },
      models: [],
      available_models: [],
      selectable_models: [],
      image_search: { configured: false, providers: {} },
      rag: { crops_indexed: 55, topics_indexed: 16 },
      comparison_engine: { available: true },
      status_error: true,
    }
  }
}

export async function listConversations(query = '') {
  const res = await apiClient.get('/api/chat/conversations', {
    params: query ? { q: query } : undefined,
    headers: getChatHeaders(),
    timeout: 12000,
  })
  return res.data?.conversations || []
}

export async function createConversation({ title = 'New Chat', model = null, language = 'auto' } = {}) {
  const res = await apiClient.post(
    '/api/chat/conversations',
    { title, model, language },
    { headers: getChatHeaders(), timeout: 12000 }
  )
  return res.data
}

export async function getConversation(conversationId) {
  const res = await apiClient.get(`/api/chat/conversations/${encodeURIComponent(conversationId)}`, {
    headers: getChatHeaders(),
    timeout: 12000,
  })
  return res.data
}

export async function renameConversation(conversationId, title) {
  const res = await apiClient.patch(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}`,
    { title },
    { headers: getChatHeaders(), timeout: 12000 }
  )
  return res.data
}

export async function deleteConversation(conversationId) {
  const res = await apiClient.delete(`/api/chat/conversations/${encodeURIComponent(conversationId)}`, {
    headers: getChatHeaders(),
    timeout: 12000,
  })
  return res.data
}

export async function clearAllConversations() {
  const res = await apiClient.delete('/api/chat/conversations', {
    headers: getChatHeaders(),
    timeout: 12000,
  })
  return res.data
}

export async function submitMessageFeedback(conversationId, messageId, rating) {
  const res = await apiClient.post(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/feedback`,
    { message_id: messageId, rating },
    { headers: getChatHeaders(), timeout: 10000 }
  )
  return res.data
}

export async function uploadChatAttachment(file) {
  const form = new FormData()
  form.append('file', file)
  const res = await apiClient.post('/api/chat/attachments', form, {
    headers: getChatHeaders({ 'Content-Type': 'multipart/form-data' }),
    timeout: 45000,
  })
  return res.data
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
 * Progressive SSE streaming chat endpoint.
 * Never invents fake AI output: throws structured error if unconfigured or provider fails.
 */
export async function sendMessageStream(
  message,
  farmer = null,
  selectedModel = null,
  language = 'auto',
  history = [],
  onDelta = null,
  options = {}
) {
  const {
    conversationId = null,
    attachments = [],
    regenerate = false,
    signal = null,
  } = options || {}

  const weather = await resolveOptionalWeather(message, farmer)
  const bodyPayload = {
    message,
    language: language || farmer?.language || 'auto',
    history: history.slice(-16),
    model: selectedModel || undefined,
    farmer: buildFarmerPayload(farmer),
    weather,
    conversation_id: conversationId || undefined,
    attachments: attachments.map((att) => ({
      id: att.id,
      kind: att.kind,
      filename: att.filename,
      mime_type: att.mime_type,
      size_bytes: att.size_bytes,
      base64: att.base64 || undefined,
      extracted_text: att.extracted_text || undefined,
    })),
    regenerate: Boolean(regenerate),
  }

  const controller = new AbortController()
  const onExternalAbort = () => controller.abort()
  if (signal) {
    if (signal.aborted) controller.abort()
    else signal.addEventListener('abort', onExternalAbort, { once: true })
  }
  const timer = setTimeout(() => controller.abort(), 110000)

  try {
    let token = localStorage.getItem('agrotech_token')
    const base = API_BASE_URL ? API_BASE_URL.replace(/\/$/, '') : ''

    const doFetch = (bearerToken) => {
      const headers = getChatHeaders({ 'Content-Type': 'application/json' })
      if (bearerToken) headers.Authorization = `Bearer ${bearerToken}`
      return fetch(`${base}/api/chat/stream`, {
        method: 'POST',
        headers,
        body: JSON.stringify(bodyPayload),
        signal: controller.signal,
      })
    }

    let res = await doFetch(token)
    if (res.status === 401 && token) {
      const refreshedToken = await refreshAccessToken()
      if (refreshedToken) {
        token = refreshedToken
        res = await doFetch(token)
      }
      if (res.status === 401) {
        clearAuthSession(true)
        const authErr = new Error('Your session expired. Please log in again.')
        authErr.code = 'SESSION_EXPIRED'
        authErr.status = 401
        throw authErr
      }
    }

    if (!res.ok || !res.body) {
      let detail = null
      try {
        detail = (await res.json())?.detail
      } catch { /* ignore */ }
      const err = new Error((typeof detail === 'object' ? detail?.message : detail) || `Chat request failed (HTTP ${res.status})`)
      err.code = typeof detail === 'object' ? detail?.code : 'HTTP_ERROR'
      err.status = res.status
      throw err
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
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() || ''

      for (const block of blocks) {
        const line = block.trim()
        if (!line.startsWith('data:')) continue
        let parsed = null
        try {
          parsed = JSON.parse(line.slice(5).trim())
        } catch {
          continue
        }
        if (parsed.error) {
          const err = new Error(parsed.error.message || 'AI provider could not answer right now.')
          err.code = parsed.error.code || 'PROVIDER_ERROR'
          err.status = parsed.error.status || 502
          err.provider = parsed.error.provider
          throw err
        }
        if (parsed.delta) {
          accumulated += parsed.delta
          if (typeof onDelta === 'function') {
            onDelta(accumulated, {
              source: parsed.provider,
              model: parsed.model,
              model_id: parsed.model_id,
            })
          }
        } else if (parsed.done && parsed.payload) {
          finalPayload = parsed.payload
        }
      }
    }

    if (finalPayload) return finalPayload
    if (accumulated) {
      return { type: 'text', content: accumulated, source: 'ai', model: selectedModel || 'cloud-llm' }
    }
    const emptyErr = new Error('The AI provider ended the stream without returning text.')
    emptyErr.code = 'EMPTY_STREAM'
    throw emptyErr
  } finally {
    clearTimeout(timer)
    if (signal) signal.removeEventListener('abort', onExternalAbort)
  }
}

/**
 * Standard request/response endpoint used by DiseaseAdvisorChat and synchronous callers.
 */
export async function sendMessage(
  message,
  farmer = null,
  selectedModel = null,
  language = null,
  history = [],
  preloadedWeather = null
) {
  const weather = preloadedWeather || (await resolveOptionalWeather(message, farmer))
  const res = await apiClient.post(
    '/api/chat',
    {
      message,
      language: language || farmer?.language || 'auto',
      history: history.slice(-16),
      model: selectedModel || undefined,
      farmer: buildFarmerPayload(farmer),
      weather,
    },
    { headers: getChatHeaders(), timeout: 110000 }
  )
  return res.data
}
