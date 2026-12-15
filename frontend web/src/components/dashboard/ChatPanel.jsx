import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { useSearchParams } from 'react-router-dom'
import {
  Bot, Send, Mic, MicOff, MapPin, User, Cpu, Sparkles, CheckCircle2,
  AlertCircle, ChevronDown, RefreshCw, Zap, ImagePlus, X
} from 'lucide-react'
import { sendMessage, getChatEngineStatus, getVoiceStatus, transcribeVoice } from '../../services/chatService.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'

const DiseaseDetectionWorkspace = lazy(() => import('../../pages/dashboard/DiseaseDetectionPage.jsx'))

const CHAT_COPY = {
  English: {
    welcome: "Namaste! I'm AgroTech AI. Ask me in English, Marathi, or Hindi about crops, pests, weather, prices, or government schemes. I use your farm details when they help.",
    title: 'AgroTech AI Assistant', subtitle: 'Ask about crops, plant health, weather, markets, or government schemes.',
    language: 'Reply language', model: 'Model', listening: 'Listening…', voice: 'Voice input', stop: 'Stop listening',
    voiceNotice: 'Listening… speak now', heard: (text) => `Heard: "${text}"`, voiceError: 'Could not recognize voice. Please try typing.',
    placeholder: 'Ask your farming question…', sendError: 'I could not reach the farm assistant just now. Please try again in a moment.',
    prompts: ["What's the weather this week for spraying?", 'How can I manage yellow mosaic in soybean?', 'What should I know about fertilizer for wheat?', 'How do I check today’s mandi price?'],
    mandi: 'Mandi price', disease: 'Plant health', engine: 'AI engine', online: 'Ollama is ready', offline: 'Ollama is offline', engineHelp: 'Local Ollama model is answering your farming questions.', offlineHelp: 'Ollama must be running and reachable by the backend at its configured URL.', thinking: (model) => `AgroTech AI (${model || 'model'}) is thinking…`, marketQuestion: 'What are today’s mandi prices?'
  },
  Marathi: {
    welcome: 'नमस्कार! मी AgroTech AI आहे. पीक, कीड-रोग, हवामान, बाजारभाव किंवा सरकारी योजनांबद्दल मराठीत विचारा. गरजेनुसार तुमच्या शेतीची माहिती वापरेन.',
    title: 'AgroTech AI शेती सहाय्यक', subtitle: 'पीक, कीड-रोग, हवामान, बाजारपेठ किंवा सरकारी योजनांबद्दल विचारा.',
    language: 'उत्तराची भाषा', model: 'मॉडेल', listening: 'ऐकत आहे…', voice: 'बोलून विचारा', stop: 'ऐकणे थांबवा',
    voiceNotice: 'ऐकत आहे… आता बोला', heard: (text) => `ऐकले: “${text}”`, voiceError: 'आवाज समजला नाही. कृपया प्रश्न टाइप करा.',
    placeholder: 'शेतीबद्दल तुमचा प्रश्न विचारा…', sendError: 'शेती सहाय्यकाशी संपर्क झाला नाही. कृपया थोड्या वेळाने पुन्हा प्रयत्न करा.',
    prompts: ['फवारणीसाठी या आठवड्यातील हवामान कसे आहे?', 'सोयाबीनवरील पिवळ्या मोझॅकचे व्यवस्थापन कसे करू?', 'गव्हासाठी खताबद्दल काय लक्षात ठेवावे?', 'आजचा बाजारभाव कुठे तपासू?'],
    mandi: 'बाजारभाव', disease: 'पीक आरोग्य', engine: 'AI प्रणाली', online: 'Ollama सुरू आहे', offline: 'Ollama बंद आहे', engineHelp: 'स्थानिक Ollama मॉडेल तुमच्या शेतीविषयक प्रश्नांची उत्तरे देत आहे.', offlineHelp: 'Ollama सुरू असणे आणि backend ला त्याच्या URL वरून जोडता येणे आवश्यक आहे.', thinking: (model) => `AgroTech AI (${model || 'मॉडेल'}) विचार करत आहे…`, marketQuestion: 'आजचा बाजारभाव किती आहे?'
  },
  Hindi: {
    welcome: 'नमस्ते! मैं AgroTech AI हूँ। फसल, कीट-रोग, मौसम, मंडी भाव या सरकारी योजनाओं के बारे में हिंदी में पूछें। ज़रूरत पड़ने पर आपकी खेती की जानकारी का उपयोग करूँगा।',
    title: 'AgroTech AI खेती सहायक', subtitle: 'फसल, पौधों की सेहत, मौसम, बाज़ार या सरकारी योजनाओं के बारे में पूछें।',
    language: 'जवाब की भाषा', model: 'मॉडल', listening: 'सुन रहा हूँ…', voice: 'बोलकर पूछें', stop: 'सुनना बंद करें',
    voiceNotice: 'सुन रहा हूँ… अब बोलें', heard: (text) => `सुना: “${text}”`, voiceError: 'आवाज़ समझ नहीं आई। कृपया सवाल टाइप करें।',
    placeholder: 'खेती से जुड़ा सवाल पूछें…', sendError: 'खेती सहायक से संपर्क नहीं हो पाया। कृपया थोड़ी देर बाद फिर कोशिश करें।',
    prompts: ['इस हफ़्ते छिड़काव के लिए मौसम कैसा है?', 'सोयाबीन में पीले मोज़ेक का प्रबंधन कैसे करें?', 'गेहूँ के लिए खाद के बारे में क्या ध्यान रखें?', 'आज का मंडी भाव कहाँ देखें?'],
    mandi: 'मंडी भाव', disease: 'फसल की सेहत', engine: 'AI सिस्टम', online: 'Ollama तैयार है', offline: 'Ollama बंद है', engineHelp: 'स्थानीय Ollama मॉडल खेती के सवालों का जवाब दे रहा है।', offlineHelp: 'Ollama चालू हो और backend उसके URL से जुड़ सके, यह ज़रूरी है।', thinking: (model) => `AgroTech AI (${model || 'मॉडल'}) सोच रहा है…`, marketQuestion: 'आज का मंडी भाव क्या है?'
  },
}

function normalizeLanguage(value) {
  const language = String(value || '').trim().toLowerCase()
  if (language.startsWith('mar') || language.includes('marathi') || language === 'mr' || language.startsWith('मराठी')) return 'Marathi'
  if (language.startsWith('hin') || language.includes('hindi') || language === 'hi' || language.startsWith('हिन्दी') || language.startsWith('हिंदी')) return 'Hindi'
  return 'English'
}

function TypingIndicator({ model, language }) {
  return (
    <div className="flex items-center gap-2 rounded-2xl bg-white px-4 py-3 shadow-card border border-[var(--app-border)]">
      <div className="flex items-center gap-1">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            className="h-2 w-2 animate-bounce rounded-full bg-emerald"
            style={{ animationDelay: `${i * 0.15}s` }}
          />
        ))}
      </div>
      <span className="text-xs font-medium text-ink-soft italic">
        {CHAT_COPY[language].thinking(model)}
      </span>
    </div>
  )
}

function Bubble({ role, content, source, model }) {
  const isUser = role === 'user'

  const getSourceBadge = () => {
    if (isUser) return null
    if (source === 'ollama') {
      return (
        <span className="inline-flex items-center gap-1 rounded-md bg-emerald/10 px-2 py-0.5 text-[10px] font-bold text-agri">
          <Cpu className="h-3 w-3" /> Ollama LLM ({model || 'Llama 3'})
        </span>
      )
    }
    if (source === 'gemini') {
      return (
        <span className="inline-flex items-center gap-1 rounded-md bg-blue-50 px-2 py-0.5 text-[10px] font-bold text-blue-700">
          <Sparkles className="h-3 w-3 text-blue-600" /> Gemini AI
        </span>
      )
    }
    if (source === 'huggingface') {
      return (
        <span className="inline-flex items-center gap-1 rounded-md bg-purple-50 px-2 py-0.5 text-[10px] font-bold text-purple-700">
          <Zap className="h-3 w-3 text-purple-600" /> Qwen LLM
        </span>
      )
    }
    return (
      <span className="inline-flex items-center gap-1 rounded-md bg-[var(--app-bg)] px-2 py-0.5 text-[10px] font-semibold text-ink-soft">
        <Bot className="h-3 w-3" /> Agronomic Expert Engine
      </span>
    )
  }

  return (
    <div className={`flex items-start gap-3 ${isUser ? 'flex-row-reverse' : ''}`}>
      <span
        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full shadow-sm ${
          isUser
            ? 'bg-ink text-white'
            : 'bg-gradient-to-br from-emerald to-forest text-white'
        }`}
      >
        {isUser ? <User className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
      </span>
      <div className={`flex max-w-[85%] flex-col ${isUser ? 'items-end' : 'items-start'}`}>
        <div
          className={`rounded-2xl px-4 py-3 text-sm leading-relaxed shadow-card ${
            isUser ? 'bg-ink text-white' : 'glass bg-white text-ink border border-[var(--app-border)]'
          }`}
          style={{ whiteSpace: 'pre-line' }}
        >
          {content}
        </div>
        {!isUser && (
          <div className="mt-1 flex items-center gap-2 pl-1">
            {getSourceBadge()}
          </div>
        )}
      </div>
    </div>
  )
}

export default function ChatPanel() {
  const { user } = useAuth()
  const { lang, setLanguage } = useLanguage()
  const [searchParams, setSearchParams] = useSearchParams()
  const [diagnosisOpen, setDiagnosisOpen] = useState(() => searchParams.get('mode') === 'diagnosis')

  const activeLangKey = lang === 'mr' ? 'Marathi' : lang === 'hi' ? 'Hindi' : 'English'
  const [selectedLanguage, setSelectedLanguage] = useState(activeLangKey)

  // Sync when global lang changes
  useEffect(() => {
    const matched = lang === 'mr' ? 'Marathi' : lang === 'hi' ? 'Hindi' : 'English'
    setSelectedLanguage(matched)
  }, [lang])

  const copy = CHAT_COPY[selectedLanguage] || CHAT_COPY.English
  const [messages, setMessages] = useState(() => [{
    role: 'assistant', content: (CHAT_COPY[activeLangKey] || CHAT_COPY.English).welcome, isGreeting: true,
    source: 'offline', model: 'AgroTech AI',
  }])
  const [input, setInput] = useState('')
  const [typing, setTyping] = useState(false)
  const [isListening, setIsListening] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [recordSeconds, setRecordSeconds] = useState(0)
  const [voiceNotice, setVoiceNotice] = useState('')
  const [engineStatus, setEngineStatus] = useState(null)
  const [selectedModel, setSelectedModel] = useState('llama3.1:8b')
  const [checkingEngine, setCheckingEngine] = useState(false)
  const [voiceServiceReady, setVoiceServiceReady] = useState(null)

  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)
  const recorderRef = useRef(null)
  const micStreamRef = useRef(null)
  const silenceMonitorRef = useRef(null)
  const handleSendRef = useRef(null)

  useEffect(() => { handleSendRef.current = handleSend })

  useEffect(() => {
    try { localStorage.setItem('agrotech_chat_language', selectedLanguage) } catch { /* private browsing can disable storage */ }
    setMessages((current) => current.length === 1 && current[0].isGreeting
      ? [{ ...current[0], content: CHAT_COPY[selectedLanguage].welcome }]
      : current)
  }, [selectedLanguage])

  // Fetch LLM & Ollama status on mount
  const checkStatus = async () => {
    setCheckingEngine(true)
    try {
      const status = await getChatEngineStatus()
      setEngineStatus(status)
      if (status.ollama?.available && status.ollama.models?.length > 0) {
        setSelectedModel(status.ollama.models.find((model) => /qwen3|qwen2\.?5|gemma3/i.test(model)) || status.ollama.models[0])
      } else if (status.ollama?.default_model) {
        setSelectedModel(status.ollama.default_model)
      }
    } catch (e) {
      console.warn('Failed to load chat status', e)
    } finally {
      setCheckingEngine(false)
    }
  }

  useEffect(() => {
    checkStatus()
    getVoiceStatus().then((status) => setVoiceServiceReady(Boolean(status.transcription_configured))).catch(() => setVoiceServiceReady(null))
  }, [])

  useEffect(() => {
    if (messages.length > 1) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
    }
  }, [messages, typing])

  const handleSend = async (text) => {
    const value = (text ?? input).trim()
    if (!value) return
    setMessages((current) => [...current, { role: 'user', content: value }])
    setInput('')
    setTyping(true)
    try {
      const history = messages
        .filter((message) => !message.isGreeting && ['user', 'assistant'].includes(message.role))
        .slice(-10)
        .map(({ role, content }) => ({ role, content }))
      const response = await sendMessage(value, user, selectedModel, selectedLanguage, history)
      setMessages((current) => [
        ...current,
        {
          role: 'assistant',
          content: response.content,
          source: response.source,
          model: response.model || selectedModel,
        },
      ])
    } catch {
      setMessages((current) => [
        ...current,
        {
          role: 'assistant',
          content: copy.sendError,
          source: 'offline',
        },
      ])
    } finally {
      setTyping(false)
    }
  }

  useEffect(() => {
    if (!isListening) return undefined
    const timer = setInterval(() => setRecordSeconds((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [isListening])
  const cleanupSilenceMonitor = () => {
    if (silenceMonitorRef.current) {
      silenceMonitorRef.current()
      silenceMonitorRef.current = null
    }
  }
  const stopRecording = (cancel = false) => {
    cleanupSilenceMonitor()
    if (!recorderRef.current || recorderRef.current.state === 'inactive') return
    recorderRef.current.cancelRecording = cancel
    recorderRef.current.stop()
  }
  useEffect(() => () => {
    cleanupSilenceMonitor()
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
    micStreamRef.current?.getTracks().forEach((track) => track.stop())
  }, [])

  const startSilenceMonitor = (stream, onSilence) => {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext
      if (!AudioCtx) return () => {}
      const audioCtx = new AudioCtx()
      const source = audioCtx.createMediaStreamSource(stream)
      const analyser = audioCtx.createAnalyser()
      analyser.fftSize = 1024
      source.connect(analyser)
      const samples = new Uint8Array(analyser.fftSize)
      const startedAt = Date.now()
      let ambientSum = 0
      let ambientCount = 0
      let hasSpoken = false
      let lastSpeechAt = 0
      let triggered = false

      const intervalId = setInterval(() => {
        if (triggered) return
        analyser.getByteTimeDomainData(samples)
        let sq = 0
        for (let i = 0; i < samples.length; i += 1) {
          const norm = (samples[i] - 128) / 128
          sq += norm * norm
        }
        const rms = Math.sqrt(sq / samples.length)
        const now = Date.now()
        if (now - startedAt < 400) {
          ambientSum += rms
          ambientCount += 1
          return
        }
        const ambient = ambientCount ? ambientSum / ambientCount : 0.005
        const threshold = Math.min(0.06, Math.max(0.015, ambient * 2.5))
        if (rms > threshold) {
          hasSpoken = true
          lastSpeechAt = now
        } else if (hasSpoken && now - lastSpeechAt >= 1500) {
          triggered = true
          onSilence()
        }
      }, 100)

      return () => {
        clearInterval(intervalId)
        try { source.disconnect() } catch { /* ignore */ }
        audioCtx.close().catch(() => {})
      }
    } catch {
      return () => {}
    }
  }

  const toggleVoice = async () => {
    if (isListening) {
      stopRecording()
    } else {
      try {
        // Recheck on every attempt so a newly configured backend works without
        // forcing the farmer to reload the page.
        const status = await getVoiceStatus()
        const serviceReady = Boolean(status.transcription_configured)
        setVoiceServiceReady(serviceReady)
        if (!serviceReady) throw new Error('Voice transcription is not configured by the administrator. Add OPENAI_API_KEY to the backend and restart AgroTech AI.')
        if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone access requires HTTPS or a supported browser.')
        if (!window.MediaRecorder) throw new Error('Audio recording is not supported in this browser.')
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
        micStreamRef.current = stream
        const types = ['audio/webm;codecs=opus','audio/webm','audio/mp4','audio/ogg;codecs=opus']
        const type = types.find((t) => MediaRecorder.isTypeSupported?.(t))
        const recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined)
        const chunks = []
        recorder.ondataavailable = (event) => { if (event.data?.size) chunks.push(event.data) }
        recorder.onstart = () => {
          setIsListening(true); setRecordSeconds(0); setVoiceNotice(copy.voiceNotice)
          cleanupSilenceMonitor()
          silenceMonitorRef.current = startSilenceMonitor(stream, () => stopRecording(false))
        }
        recorder.onstop = async () => {
          cleanupSilenceMonitor()
          setIsListening(false); stream.getTracks().forEach((track) => track.stop()); micStreamRef.current = null; recorderRef.current = null
          if (recorder.cancelRecording) { setVoiceNotice('Recording cancelled.'); return }
          const audio = new Blob(chunks, { type: recorder.mimeType || type || 'audio/webm' })
          if (audio.size < 800) { setVoiceNotice('No usable audio was recorded. Speak for a moment, then retry.'); return }
          setTranscribing(true); setVoiceNotice('Transcribing audio…')
          try {
            const { text } = await transcribeVoice(audio, selectedLanguage)
            if (!text?.trim()) throw new Error('No speech recognized. Try again.')
            setInput((current) => current ? `${current} ${text.trim()}` : text.trim())
            setVoiceNotice(copy.heard(text.trim()))
            inputRef.current?.focus()
          } catch (error) { setVoiceNotice(error.response?.data?.detail || error.message || copy.voiceError) }
          finally { setTranscribing(false) }
        }
        recorder.onerror = () => { cleanupSilenceMonitor(); stream.getTracks().forEach((track) => track.stop()); micStreamRef.current = null; recorderRef.current = null; setIsListening(false); setVoiceNotice('Audio recording was interrupted. Check microphone permission and retry.') }
        recorderRef.current = recorder; recorder.start(250)
      } catch (error) {
        cleanupSilenceMonitor()
        micStreamRef.current?.getTracks().forEach((track) => track.stop())
        micStreamRef.current = null
        setIsListening(false)
        setVoiceNotice(error.name === 'NotAllowedError' ? 'Microphone permission denied. Allow access in browser settings and retry.' : error.message || copy.voiceError)
      }
    }
  }

  const isOllamaOnline = engineStatus?.ollama?.available

  const toggleDiagnosis = () => {
    const next = !diagnosisOpen
    setDiagnosisOpen(next)
    setSearchParams(next ? { mode: 'diagnosis' } : {}, { replace: true })
  }

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col pb-8">
      {/* ── LLM Status & Model Selection Header Bar ── */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--app-border)] bg-white p-3 shadow-xs">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald/10 text-agri">
            <Cpu className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-ink">{copy.engine}:</span>
              {isOllamaOnline ? (
                <span className="inline-flex items-center gap-1 text-xs font-bold text-emerald-600">
                  <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
                  {copy.online}
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-xs font-bold text-amber-600">
                  <span className="h-2 w-2 rounded-full bg-amber-500" />
                  {copy.offline}
                </span>
              )}
            </div>
            <p className="text-[10px] text-ink-soft">
              {isOllamaOnline
                ? copy.engineHelp : copy.offlineHelp}
            </p>
          </div>
        </div>

        {/* Response language and local model selection */}
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-2.5 py-1 text-xs">
            <span className="text-[10px] font-bold text-ink-soft">{copy.language}:</span>
            <select aria-label={copy.language} value={selectedLanguage} onChange={(event) => setSelectedLanguage(event.target.value)} className="bg-transparent font-bold text-ink focus:outline-none cursor-pointer">
              <option value="English">English</option><option value="Marathi">मराठी</option><option value="Hindi">हिन्दी</option>
            </select>
          </label>
          <div className="flex items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-2.5 py-1 text-xs">
            <span className="text-[10px] font-bold uppercase tracking-wider text-ink-soft">{copy.model}:</span>
            <select
              value={selectedModel}
              onChange={(e) => setSelectedModel(e.target.value)}
              className="bg-transparent font-bold text-ink focus:outline-none cursor-pointer"
            >
              {engineStatus?.ollama?.models?.length > 0 ? (
                engineStatus.ollama.models.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))
              ) : (
                <>
                  <option value="llama3">Llama 3 (Default)</option>
                  <option value="mistral">Mistral 7B</option>
                  <option value="phi3">Phi-3 Mini</option>
                  <option value="qwen2.5:7b">Qwen 2.5 (Multilingual)</option>
                </>
              )}
            </select>
          </div>

          <button
            type="button"
            onClick={checkStatus}
            disabled={checkingEngine}
            title="Refresh AI Engine Status"
            className="flex h-8 w-8 items-center justify-center rounded-xl border border-[var(--app-border)] bg-white text-ink-soft hover:text-agri hover:border-agri transition-colors"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${checkingEngine ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      <div className="flex min-h-0 flex-col">
        {messages.length <= 1 && (
          <div className="mb-3 shrink-0 text-center">
            <h1 className="font-display text-xl font-bold text-ink sm:text-2xl">
              {copy.title}
            </h1>
            <p className="mt-1 text-sm text-ink-soft">
              {copy.subtitle}
            </p>
          </div>
        )}

        <div className="min-h-32 space-y-4 rounded-2xl px-1 py-2">
          {messages.map((message, index) => (
            <motion.div
              key={index}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.3 }}
            >
              <Bubble
                role={message.role}
                content={message.content}
                source={message.source}
                model={message.model}
              />
            </motion.div>
          ))}
          {typing && (
            <div className="flex items-start gap-3">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-emerald to-forest text-white shadow-sm">
                <Bot className="h-4 w-4" />
              </span>
              <TypingIndicator model={selectedModel} language={selectedLanguage} />
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {messages.length <= 1 && (
          <div className="mb-3 mt-4 flex shrink-0 flex-wrap gap-2">
            {[
              { icon: MapPin, label: copy.prompts[0] }, { icon: Bot, label: copy.prompts[1] },
              { icon: Sparkles, label: copy.prompts[2] }, { icon: Cpu, label: copy.prompts[3] },
            ].map((prompt) => (
              <button
                key={prompt.label}
                type="button"
                onClick={() => handleSend(prompt.label)}
                className="glass flex items-center gap-2 rounded-full border border-[var(--app-border)] bg-white px-3.5 py-2 text-xs font-medium text-ink-soft shadow-xs hover:border-agri hover:text-agri transition-all"
              >
                <prompt.icon className="h-3.5 w-3.5 text-agri" /> {prompt.label}
              </button>
            ))}
          </div>
        )}

        {voiceNotice && (
          <div className={`mb-2 shrink-0 text-center text-xs font-semibold text-agri ${(isListening || transcribing) ? 'animate-pulse' : ''}`}>
            {voiceNotice}
          </div>
        )}

        <div className="gradient-border glass-strong mt-3 shrink-0 rounded-2xl p-2.5 shadow-pop">
          <div className="flex items-center gap-1.5 px-1 pb-2">
            <button type="button" onClick={toggleDiagnosis} aria-expanded={diagnosisOpen} className={`flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold transition-colors ${diagnosisOpen ? 'bg-emerald text-white' : 'bg-emerald/10 text-agri hover:bg-emerald/20'}`}>
              {diagnosisOpen ? <X className="h-4 w-4" /> : <ImagePlus className="h-4 w-4" />}
              <span>{diagnosisOpen ? 'Close image diagnosis' : 'Upload / scan plant image'}</span>
            </button>
            <button
              type="button"
              onClick={toggleVoice}
              title={isListening ? copy.stop : copy.voice}
              className={`flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold transition-colors ${
                isListening
                  ? 'animate-pulse bg-[var(--app-primary)] text-white'
                  : 'bg-emerald/10 text-agri hover:bg-emerald/20'
              }`}
            >
              {isListening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              <span>{isListening ? 'Stop & transcribe' : transcribing ? 'Transcribing…' : copy.voice}</span>
            </button>
            {isListening && <><span className="px-1 text-xs tabular-nums text-danger">● {Math.floor(recordSeconds / 60)}:{String(recordSeconds % 60).padStart(2, '0')}</span><button type="button" onClick={() => stopRecording(true)} className="flex h-8 items-center rounded-lg px-2 text-xs text-ink-soft hover:bg-red-50 hover:text-red-700">Cancel</button></>}
            <button
              type="button"
              onClick={() => handleSend(copy.marketQuestion)}
              title="Mandi Price"
              className="flex h-8 items-center gap-1 rounded-lg px-2 text-xs text-ink-soft transition-colors hover:bg-emerald/10 hover:text-agri"
            >
              <MapPin className="h-3.5 w-3.5 text-agri" />
              <span>{copy.mandi}</span>
            </button>
            <button
              type="button"
              onClick={() => handleSend('What are the symptoms and cure of leaf curl virus in tomatoes?')}
              title="Disease Doctor"
              className="hidden sm:flex h-8 items-center gap-1 rounded-lg px-2 text-xs text-ink-soft transition-colors hover:bg-emerald/10 hover:text-agri"
            >
              <Sparkles className="h-3.5 w-3.5 text-agri" />
              <span>{copy.disease}</span>
            </button>
          </div>
          <form
            onSubmit={(event) => {
              event.preventDefault()
              handleSend()
            }}
            className="flex items-center gap-2"
          >
            <input
              ref={inputRef}
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder={
                isListening
                  ? copy.voiceNotice : copy.placeholder
              }
              className="w-full rounded-xl bg-[var(--app-surface)] px-4 py-3 text-sm text-ink placeholder:text-ink-soft/60 focus:outline-none border border-transparent focus:border-agri/30"
            />
            <button
              type="submit"
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-r from-emerald to-forest text-white shadow-glow transition-colors btn-primary"
              aria-label="Send"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </div>
        <AnimatePresence initial={false}>
          {diagnosisOpen && (
            <motion.section initial={{ opacity: 0, filter: 'blur(5px)' }} animate={{ opacity: 1, filter: 'blur(0px)' }} exit={{ opacity: 0, filter: 'blur(4px)' }} transition={{ duration: 0.25 }} className="mt-5 rounded-2xl border border-[var(--app-border)] bg-white/80 p-4 shadow-sm backdrop-blur-sm sm:p-6" aria-label="Plant image diagnosis workspace">
              <Suspense fallback={<div className="py-8 text-center text-sm text-ink-soft">Loading image diagnosis…</div>}>
                <DiseaseDetectionWorkspace />
              </Suspense>
            </motion.section>
          )}
        </AnimatePresence>
      </div>
    </div>
  )
}
