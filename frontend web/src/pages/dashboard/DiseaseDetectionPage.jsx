import { useEffect, useRef, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  UploadCloud,
  Camera,
  Image as ImageIcon,
  Bug,
  CheckCircle2,
  Pill,
  Leaf,
  Play,
  AlertTriangle,
  Sparkles,
  Search,
  FileText,
  ExternalLink,
  ShieldAlert,
  HelpCircle,
  RefreshCw,
  ArrowRight,
  ShieldCheck,
  MessageCircle,
  Send,
  Bot
} from 'lucide-react'

import SectionHeader from '../../components/shared/SectionHeader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { sendMessage } from '../../services/chatService.js'
import {
  analyzeLeafImage,
  diagnoseBySymptoms,
  searchDiseaseDirectly,
  getCommonDiseasesList
} from '../../services/diseaseService.js'

// Authentic SVG Platform Icons
const YoutubeIcon = (props) => (
  <svg viewBox="0 0 24 24" fill="var(--app-danger)" className="h-5 w-5 shrink-0" {...props}>
    <path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z" />
  </svg>
)

const InstagramIcon = (props) => (
  <svg viewBox="0 0 24 24" fill="none" className="h-5 w-5 shrink-0" {...props}>
    <rect width="24" height="24" rx="6" fill="url(#ig-grad)" />
    <path
      d="M12 6.865a5.135 5.135 0 1 0 0 10.27 5.135 5.135 0 0 0 0-10.27zm0 8.468a3.333 3.333 0 1 1 0-6.666 3.333 3.333 0 0 1 0 6.666zm5.338-8.87a1.2 1.2 0 1 1-2.4 0 1.2 1.2 0 0 1 2.4 0z"
      fill="var(--app-surface)"
    />
    <defs>
      <radialGradient id="ig-grad" cx="20%" cy="100%" r="150%">
        <stop offset="0%" stopColor="#fdf497" />
        <stop offset="5%" stopColor="#fdf497" />
        <stop offset="45%" stopColor="var(--app-danger)" />
        <stop offset="60%" stopColor="#d6249f" />
        <stop offset="90%" stopColor="#285AEB" />
      </radialGradient>
    </defs>
  </svg>
)

const FacebookIcon = (props) => (
  <svg viewBox="0 0 24 24" fill="#1877F2" className="h-5 w-5 shrink-0" {...props}>
    <path d="M24 12.073c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.99 4.388 10.954 10.125 11.854v-8.385H7.078v-3.47h3.047V9.43c0-3.007 1.792-4.669 4.533-4.669 1.312 0 2.686.235 2.686.235v2.953H15.83c-1.491 0-1.956.925-1.956 1.874v2.25h3.328l-.532 3.47h-2.796v8.385C19.612 23.027 24 18.062 24 12.073z" />
  </svg>
)

const SAMPLES = [
  {
    name: 'Tomato Early Blight',
    crop: 'Tomato',
    disease: 'Early Blight (Alternaria solani)',
    img: 'https://images.unsplash.com/photo-1592841200221-a6898f307baa?w=400&auto=format&fit=crop&q=80',
    type: 'early_blight'
  },
  {
    name: 'Tomato Late Blight',
    crop: 'Tomato',
    disease: 'Late Blight (Phytophthora infestans)',
    img: 'https://images.unsplash.com/photo-1598512752271-33f913a5af13?w=400&auto=format&fit=crop&q=80',
    type: 'late_blight'
  },
  {
    name: 'Healthy Tomato Leaf',
    crop: 'Tomato',
    disease: 'Healthy Plant (No Disease)',
    img: 'https://images.unsplash.com/photo-1518531933037-91b2f5f229cc?w=400&auto=format&fit=crop&q=80',
    type: 'healthy'
  }
]

const SAMPLE_IMAGE_FALLBACK = 'https://images.unsplash.com/photo-1592924357228-91a4daadcfea?w=400&auto=format&fit=crop&q=80'

function preferredDiagnosisLanguage(value) {
  const language = String(value || '').toLowerCase()
  if (language.includes('marathi') || language.includes('मराठी')) return 'Marathi'
  if (language.includes('hindi') || language.includes('हिंदी') || language.includes('हिन्दी')) return 'Hindi'
  return 'English'
}

function DiseaseAdvisorChat({ result, user }) {
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content: 'Ask me about this screening result, the symptoms, prevention, or the treatment notes shown above. I’ll distinguish confirmed information from possibilities; please verify any pesticide choice and label with a local agriculture expert.'
    }
  ])
  const [question, setQuestion] = useState('')
  const [sending, setSending] = useState(false)
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, sending])

  const ask = async (event) => {
    event.preventDefault()
    const text = question.trim()
    if (!text || sending) return

    const nextMessages = [...messages, { role: 'user', content: text }]
    setMessages(nextMessages)
    setQuestion('')
    setSending(true)

    const context = [
      `Crop: ${result.crop || 'not identified'}`,
      `Visible plant part: ${result.plant_part || 'not identified'}`,
      `Image quality: ${result.image_quality_status || 'not provided'}`,
      `Disease screening: ${result.disease || result.message || 'uncertain'}`,
      `Confidence: ${result.confidence == null ? 'not provided' : `${result.confidence}%`}`,
      `Explanation: ${result.explanation || 'not provided'}`,
      `Symptoms/observations: ${(result.observations || result.symptoms || []).join('; ') || 'not provided'}`,
      `Listed chemical treatment: ${result.treatment?.chemical || 'none listed'}`,
      `Listed organic treatment: ${result.treatment?.organic || 'none listed'}`,
      `Safety note: ${result.treatment?.safety_note || 'Confirm diagnosis and any product use with a local KVK/agriculture officer and follow the registered product label.'}`
    ].join('\n')
    const prompt = [
      'You are the AgroTech AI plant disease follow-up assistant. Answer the farmer clearly and practically, using the screening details below as uncertain evidence, not as a confirmed diagnosis. Do not invent disease facts, pesticide products, application rates, or waiting periods. If crop, symptoms, location, or disease details are missing, say what is missing and ask a focused follow-up. For medicine questions, only explain products explicitly listed in the result; otherwise advise confirmation with a local KVK/agriculture officer and the registered label. Mention urgent expert review when the plant is severely affected or the diagnosis is uncertain.',
      `SCREENING DETAILS:\n${context}`,
      `FARMER QUESTION: ${text}`
    ].join('\n\n')

    try {
      const history = nextMessages.slice(-10).map(({ role, content }) => ({ role, content }))
      const response = await sendMessage(
        prompt,
        user,
        null,
        preferredDiagnosisLanguage(user?.language),
        history.slice(0, -1)
      )
      const answer = typeof response?.content === 'string'
        ? response.content
        : typeof response?.message === 'string'
          ? response.message
          : 'I could not get a reliable answer right now. Please try again or consult your local KVK.'
      setMessages((current) => [...current, { role: 'assistant', content: answer }])
    } catch {
      setMessages((current) => [...current, {
        role: 'assistant',
        content: 'I could not reach the advisory service right now. Please try again. For treatment decisions, confirm the diagnosis with your local KVK or agriculture officer.'
      }])
    } finally {
      setSending(false)
    }
  }

  return (
    <GlassCard className="mt-6 overflow-hidden p-0">
      <div className="flex items-center gap-3 border-b border-[var(--app-border)] px-5 py-4">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald/10 text-agri">
          <MessageCircle className="h-5 w-5" />
        </span>
        <div>
          <h3 className="font-display font-bold text-ink">Ask about this diagnosis</h3>
          <p className="text-xs text-ink-soft">Follow up about symptoms, prevention, or the treatment notes above</p>
        </div>
      </div>

      <div className="space-y-3 px-4 py-4 sm:px-5" aria-live="polite">
        {messages.map((message, index) => (
          <div key={`${message.role}-${index}`} className={`flex gap-2.5 ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            {message.role === 'assistant' && <Bot className="mt-2 h-4 w-4 shrink-0 text-agri" />}
            <p className={`max-w-[88%] whitespace-pre-line rounded-2xl px-4 py-3 text-sm leading-relaxed ${message.role === 'user' ? 'bg-emerald text-white' : 'bg-[var(--app-bg)] text-ink'}`}>
              {message.content}
            </p>
          </div>
        ))}
        {sending && <p className="ml-7 text-xs text-ink-soft" role="status">Checking the diagnosis context…</p>}
        <div ref={endRef} />
      </div>

      <form onSubmit={ask} className="flex gap-2 border-t border-[var(--app-border)] p-3 sm:p-4">
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          disabled={sending}
          aria-label="Ask a question about this diagnosis"
          placeholder="Ask a question about this crop or diagnosis…"
          className="min-w-0 flex-1 rounded-xl border border-[var(--app-border)] bg-white px-4 py-3 text-sm text-ink placeholder:text-ink-soft/70 focus:border-emerald focus:outline-none focus:ring-2 focus:ring-emerald/20"
        />
        <button
          type="submit"
          disabled={!question.trim() || sending}
          aria-label="Send question"
          className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
          <span className="hidden sm:inline">Ask</span>
        </button>
      </form>
    </GlassCard>
  )
}

const POPULAR_CROPS = [
  'Tomato', 'Potato', 'Cotton', 'Wheat', 'Rice (Paddy)',
  'Sugarcane', 'Soybean', 'Onion', 'Chilli', 'Grapes', 'Mango', 'Banana'
]

const SAMPLE_SYMPTOMS = [
  { label: 'Tomato leaf brown circular rings', crop: 'Tomato', text: 'Dark brown concentric ring spots on older leaves with yellow halo surrounding them' },
  { label: 'Cotton bollworm bore holes', crop: 'Cotton', text: 'Small holes in green bolls with caterpillars feeding inside and flared squares' },
  { label: 'Wheat yellow stripe rust', crop: 'Wheat', text: 'Yellow powdery pustules aligned in linear stripes along the leaf veins' },
  { label: 'Grape white powdery dust', crop: 'Grapes', text: 'White powdery coating covering leaves and young bunches causing berry cracking' }
]

export default function DiseaseDetectionPage() {
  const { user } = useAuth()
  const [activeTab, setActiveTab] = useState('photo') // 'photo' | 'symptoms' | 'search'

  // Photo Scan State
  const [photoCrop, setPhotoCrop] = useState('')
  const [isConfirmingCrop, setIsConfirmingCrop] = useState(false)
  const [pendingFile, setPendingFile] = useState(null)
  const [symptomAnswers, setSymptomAnswers] = useState({ plantPart: '', onset: '', spread: '', stage: '', priorSpray: '' })
  const [preview, setPreview] = useState(null)
  const [cameraOpen, setCameraOpen] = useState(false)
  const [cameraError, setCameraError] = useState('')
  const [capturedPhoto, setCapturedPhoto] = useState(null)
  const [dragOver, setDragOver] = useState(false)
  const inputRef = useRef(null)
  const captureInputRef = useRef(null)
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const canvasRef = useRef(null)
  const [cameraIds, setCameraIds] = useState([])
  const [cameraIndex, setCameraIndex] = useState(0)

  const stopCamera = () => {
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
  }
  useEffect(() => () => stopCamera(), [])
  const startCamera = async (deviceId = null) => {
    setCameraError('')
    try {
      stopCamera()
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Live camera is unavailable in this browser. Use the camera file option instead.')
      const stream = await navigator.mediaDevices.getUserMedia({ video: deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: 'environment' }, width: { ideal: 1600 }, height: { ideal: 1200 } }, audio: false })
      streamRef.current = stream
      setCameraOpen(true)
      const devices = await navigator.mediaDevices.enumerateDevices()
      const cameras = devices.filter((device) => device.kind === 'videoinput')
      setCameraIds(cameras.map((device) => device.deviceId))
      const activeId = stream.getVideoTracks()[0]?.getSettings()?.deviceId
      setCameraIndex(Math.max(0, cameras.findIndex((device) => device.deviceId === activeId)))
      requestAnimationFrame(() => { if (videoRef.current) { videoRef.current.srcObject = stream; videoRef.current.play().catch(() => {}) } })
    } catch (error) {
      stopCamera()
      setCameraError(error.name === 'NotAllowedError' ? 'Camera permission was denied. Allow camera access in your browser settings, or choose a photo instead.' : error.message || 'Could not open a camera. Choose a photo instead.')
      setCameraOpen(false)
    }
  }
  const capturePhoto = () => {
    const video = videoRef.current
    const canvas = canvasRef.current
    if (!video?.videoWidth || !canvas) { setCameraError('Camera is still starting. Please wait a moment and try again.'); return }
    const scale = Math.min(1, 1920 / video.videoWidth, 1920 / video.videoHeight)
    canvas.width = Math.round(video.videoWidth * scale)
    canvas.height = Math.round(video.videoHeight * scale)
    canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height)
    canvas.toBlob((blob) => {
      if (!blob) { setCameraError('Could not capture this photo. Please try again.'); return }
      const file = new File([blob], `leaf-${Date.now()}.jpg`, { type: 'image/jpeg' })
      if (file.size > 10 * 1024 * 1024) { setCameraError('This photo is over the 10 MB limit. Retake it at a lower camera resolution.'); return }
      setCapturedPhoto(file)
      setPreview((old) => { if (old?.startsWith('blob:')) URL.revokeObjectURL(old); return URL.createObjectURL(file) })
      stopCamera()
    }, 'image/jpeg', 0.9)
  }

  // Symptom Description State
  const [symptomCrop, setSymptomCrop] = useState('')
  const [symptomText, setSymptomText] = useState('')

  // Direct Search State
  const [searchQuery, setSearchQuery] = useState('')

  // Shared Diagnostic State
  const [loading, setLoading] = useState(false)
  const [loaderLabel, setLoaderLabel] = useState('')
  const [result, setResult] = useState(null)
  const [scanStep, setScanStep] = useState(0)
  const scanSteps = [
    'Checking image clarity, lighting & focus…',
    'Identifying the crop and visible plant part…',
    'Reviewing visible spots, lesions & discoloration…',
    'Comparing signs with the crop disease guide…',
  ]

  useEffect(() => {
    if (!loading || activeTab !== 'photo') { setScanStep(0); return undefined }
    const timer = window.setInterval(() => setScanStep((step) => Math.min(step + 1, scanSteps.length - 1)), 1800)
    return () => window.clearInterval(timer)
  }, [loading, activeTab])

  // Handle Image Upload
  const handleFile = async (file) => {
    if (!file) return
    if (file.type && !file.type.startsWith('image/')) {
      setResult({ found: false, status: 'invalid_image', message: 'Please choose an image file.', guidance: ['Use a JPEG, PNG, or WebP photo of one crop leaf.'] })
      return
    }
    if (file.size > 10 * 1024 * 1024) {
      setResult({ found: false, status: 'image_too_large', message: 'This image is larger than 10 MB.', guidance: ['Choose a smaller image or reduce its size, then try again.'] })
      return
    }
    setPreview((current) => { if (current?.startsWith('blob:')) URL.revokeObjectURL(current); return URL.createObjectURL(file) })
    setResult(null)
    setPendingFile(file)
    setIsConfirmingCrop(true)
  }

  const confirmAndAnalyze = async () => {
    const confirmedCrop = photoCrop === 'Other' ? symptomCrop.trim() : photoCrop
    if (!pendingFile || !confirmedCrop) return
    
    setIsConfirmingCrop(false)
    setLoading(true)
    setLoaderLabel('Confirmed crop. Analyzing the leaf image with AgroTech Plant Vision…')
    setResult(null)

    const res = await analyzeLeafImage(pendingFile, confirmedCrop, preferredDiagnosisLanguage(user?.language), symptomAnswers)
    setLoading(false)
    setResult(res)
    setPendingFile(null)
  }


  // Handle Demo Sample Click
  const handleSampleClick = async (sample) => {
    setPreview(sample.img)
    setPhotoCrop(sample.crop)
    setLoading(true)
    setLoaderLabel(`Scanning demo sample: ${sample.name}…`)
    setResult(null)

    try {
      const response = await fetch(sample.img)
      const blob = await response.blob()
      const file = new File([blob], 'sample-leaf.jpg', { type: 'image/jpeg' })
      const res = await analyzeLeafImage(file, sample.crop, preferredDiagnosisLanguage(user?.language))
      setLoading(false)
      setResult(res)
    } catch {
      // Fallback
      const res = await analyzeLeafImage(new File([], 'sample-leaf.jpg'), sample.crop)
      setLoading(false)
      setResult(res)
    }
  }

  // Handle Symptom Diagnosis Submission
  const handleSymptomSubmit = async (e) => {
    e?.preventDefault()
    if (!symptomText.trim()) return

    setLoading(true)
    setLoaderLabel('Analyzing symptom patterns across 190+ crop disease profiles…')
    setResult(null)

    const res = await diagnoseBySymptoms({
      crop: symptomCrop,
      description: symptomText,
      language: preferredDiagnosisLanguage(user?.language),
    })
    setLoading(false)
    setResult(res)
  }

  // Handle Direct Disease Search
  const handleSearchSubmit = async (e) => {
    e?.preventDefault()
    if (!searchQuery.trim()) return

    setLoading(true)
    setLoaderLabel(`Searching disease database for '${searchQuery}'…`)
    setResult(null)

    const res = await searchDiseaseDirectly(searchQuery)
    setLoading(false)
    setResult(res)
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="AI Crop Doctor"
        title="Plant Disease Detection & Treatment Guide"
        description="Analyze a leaf photo with AgroTech AI Plant Vision, describe symptoms for AI-assisted comparison, or search the crop disease guide. Confirm uncertain results with a local KVK before treatment."
      />
      <p className="-mt-4 rounded-xl border border-emerald/10 bg-emerald/5 px-4 py-2.5 text-xs text-ink-soft">Photo tip: capture one affected leaf, fruit, or stem in natural daylight, in focus, against a plain background.</p>

      {/* Mode Selection Tabs */}
      <div className="flex flex-wrap gap-2 rounded-2xl bg-[var(--app-border)]/40 p-1.5">
        <button
          type="button"
          onClick={() => { setActiveTab('photo'); setResult(null) }}
          className={`flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition-all sm:text-sm ${
            activeTab === 'photo'
              ? 'bg-white text-ink shadow-sm'
              : 'text-ink-soft hover:text-ink'
          }`}
        >
          <Camera className="h-4 w-4 text-emerald" /> Scan Leaf Photo
        </button>

        <button
          type="button"
          onClick={() => { setActiveTab('symptoms'); setResult(null) }}
          className={`flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition-all sm:text-sm ${
            activeTab === 'symptoms'
              ? 'bg-white text-ink shadow-sm'
              : 'text-ink-soft hover:text-ink'
          }`}
        >
          <FileText className="h-4 w-4 text-emerald" /> Describe Symptoms
        </button>

        <button
          type="button"
          onClick={() => { setActiveTab('search'); setResult(null) }}
          className={`flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition-all sm:text-sm ${
            activeTab === 'search'
              ? 'bg-white text-ink shadow-sm'
              : 'text-ink-soft hover:text-ink'
          }`}
        >
          <Search className="h-4 w-4 text-emerald" /> Search Disease Directly
        </button>
      </div>

      {/* TAB 1: PHOTO SCAN */}
      {activeTab === 'photo' && (
        <div className="space-y-4">
          {/* Quick Test Demo Samples */}
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-soft">
              Quick Test Demo: Click a sample leaf to test instantly
            </p>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {SAMPLES.map((s) => (
                <button
                  key={s.name}
                  type="button"
                  onClick={() => handleSampleClick(s)}
                  className="glass flex items-center gap-3 rounded-xl p-2.5 text-left transition-all hover:scale-[1.02] hover:border-emerald"
                >
                  <img
                    src={s.img}
                    alt={s.name}
                    loading="lazy"
                    referrerPolicy="no-referrer"
                    onError={(event) => {
                      if (event.currentTarget.src !== SAMPLE_IMAGE_FALLBACK) {
                        event.currentTarget.src = SAMPLE_IMAGE_FALLBACK
                      }
                    }}
                    className="h-12 w-12 rounded-lg object-cover shadow-sm"
                  />
                  <div>
                    <p className="text-xs font-bold text-ink">{s.name}</p>
                    <p className="mt-0.5 flex items-center gap-1 text-[11px] text-agri">
                      <Sparkles className="h-3 w-3" /> Click to scan
                    </p>
                  </div>
                </button>
              ))}
            </div>
          </div>

          <GlassCard className="p-6">
            <div className="mb-4">
              <label className="block text-xs font-bold uppercase tracking-wider text-ink-soft">
                Confirm the crop before analysis
              </label>
              <select
                value={photoCrop}
                onChange={(e) => setPhotoCrop(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[var(--app-border)] bg-white px-3.5 py-2.5 text-sm text-ink focus:border-emerald focus:outline-none"
              >
                <option value="">Choose the crop in this photo</option>
                {POPULAR_CROPS.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>

            <div
              onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault()
                setDragOver(false)
                handleFile(e.dataTransfer.files?.[0])
              }}
              className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
                dragOver ? 'border-emerald bg-emerald/5' : 'border-[var(--app-border)] bg-[var(--app-surface)]'
              }`}
            >
              {preview ? (
                <img src={preview} alt="Uploaded leaf" className="mb-4 h-40 w-40 rounded-2xl object-cover shadow-card" />
              ) : (
                <span className="mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest shadow-glow">
                  <UploadCloud className="h-7 w-7 text-white" />
                </span>
              )}
              <p className="font-display text-sm font-bold text-ink">Drag & drop your crop leaf image here</p>
              <p className="mt-1 text-xs text-ink-soft">Supports JPG, PNG up to 10MB</p>

              <div className="mt-5 flex flex-wrap justify-center gap-3">
                <button
                  type="button"
                  onClick={() => inputRef.current?.click()}
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow btn-primary"
                >
                  <ImageIcon className="h-4 w-4" /> Upload Image
                </button>
                <button
                  type="button"
                  onClick={() => { setCapturedPhoto(null); setCameraError(''); startCamera() }}
                  className="inline-flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-5 py-2.5 text-sm font-semibold text-ink shadow-sm"
                >
                <Camera className="h-4 w-4" /> Take Photo
                </button>
              </div>
              <input
                ref={inputRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => handleFile(e.target.files?.[0])}
              />
              <input ref={captureInputRef} type="file" accept="image/*" capture="environment" className="hidden" onChange={(e) => { const file = e.target.files?.[0]; if (file) { setCapturedPhoto(file); handleFile(file) } e.target.value = '' }} />
            </div>
          </GlassCard>
          {isConfirmingCrop && pendingFile && (
            <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}>
              <GlassCard className="mt-4 space-y-4 p-5">
                <div><h3 className="font-display text-lg font-bold text-ink">Please confirm your crop</h3><p className="mt-1 text-sm text-ink-soft">Crop confirmation helps narrow the disease guide. If it is not listed, choose Other and enter the name below.</p></div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="text-xs font-semibold text-ink-soft">Crop
                    <select value={photoCrop} onChange={(e) => setPhotoCrop(e.target.value)} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2.5 text-sm text-ink"><option value="">Select crop</option>{POPULAR_CROPS.map((crop) => <option key={crop}>{crop}</option>)}<option value="Other">Other</option></select>
                  </label>
                  {photoCrop === 'Other' && <label className="text-xs font-semibold text-ink-soft">Crop name<input value={symptomCrop} onChange={(e) => setSymptomCrop(e.target.value)} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] px-3 py-2.5 text-sm text-ink" placeholder="Enter crop name" /></label>}
                  <label className="text-xs font-semibold text-ink-soft">Affected part<select value={symptomAnswers.plantPart} onChange={(e) => setSymptomAnswers((a) => ({ ...a, plantPart: e.target.value }))} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2.5 text-sm text-ink"><option value="">Choose if known</option>{['Leaves','Stem','Roots','Fruits','Entire plant'].map((p) => <option key={p}>{p}</option>)}</select></label>
                  <label className="text-xs font-semibold text-ink-soft">When did symptoms begin?<select value={symptomAnswers.onset} onChange={(e) => setSymptomAnswers((a) => ({ ...a, onset: e.target.value }))} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2.5 text-sm text-ink"><option value="">Choose if known</option>{['Today','2–3 days ago','About a week ago','More than a week ago'].map((v) => <option key={v}>{v}</option>)}</select></label>
                  <label className="text-xs font-semibold text-ink-soft">How much of the crop is affected?<select value={symptomAnswers.spread} onChange={(e) => setSymptomAnswers((a) => ({ ...a, spread: e.target.value }))} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2.5 text-sm text-ink"><option value="">Choose if known</option>{['A few plants','Less than 25%','25–50%','More than 50%'].map((v) => <option key={v}>{v}</option>)}</select></label>
                </div>
                <button type="button" disabled={!photoCrop || (photoCrop === 'Other' && !symptomCrop.trim())} onClick={() => { if (photoCrop === 'Other') setPhotoCrop(symptomCrop.trim()); confirmAndAnalyze() }} className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50">Confirm crop & analyze</button>
              </GlassCard>
            </motion.div>
          )}
          {cameraError && <p role="alert" className="mt-3 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">{cameraError}</p>}
          {cameraError && <button type="button" onClick={() => captureInputRef.current?.click()} className="mt-2 rounded-xl border border-emerald/30 px-4 py-2 text-sm font-semibold text-agri">Use device camera / choose photo</button>}
          {capturedPhoto && !loading && !result && !isConfirmingCrop && <div className="mt-3 flex gap-3"><button type="button" onClick={() => startCamera()} className="rounded-xl border px-4 py-2 text-sm font-semibold">Retake Photo</button><button type="button" onClick={() => { setPendingFile(capturedPhoto); setIsConfirmingCrop(true) }} className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-sm font-semibold text-white">Use This Photo</button></div>}
          <video ref={videoRef} muted playsInline className={cameraOpen && !capturedPhoto ? 'mt-4 max-h-[60vh] w-full rounded-2xl bg-black object-contain' : 'hidden'} />
          <canvas ref={canvasRef} className="hidden" />
          {cameraOpen && <div className="mt-3 flex flex-wrap gap-2"><button type="button" onClick={capturePhoto} className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-sm font-semibold text-white">Capture Photo</button>{cameraIds.length > 1 && <button type="button" onClick={() => startCamera(cameraIds[(cameraIndex + 1) % cameraIds.length])} className="rounded-xl border px-4 py-2 text-sm font-semibold">Switch Camera</button>}<button type="button" onClick={() => { stopCamera(); setCameraOpen(false) }} className="rounded-xl border px-4 py-2 text-sm font-semibold">Close Camera</button></div>}
        </div>
      )}

      {/* TAB 2: DESCRIBE SYMPTOMS */}
      {activeTab === 'symptoms' && (
        <GlassCard className="p-6">
          <form onSubmit={handleSymptomSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-ink-soft">
                Select Your Crop (Optional)
              </label>
              <select
                value={symptomCrop}
                onChange={(e) => setSymptomCrop(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[var(--app-border)] bg-white px-3.5 py-2.5 text-sm text-ink focus:border-emerald focus:outline-none"
              >
                <option value="">-- All Crops / Not Sure --</option>
                {POPULAR_CROPS.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-ink-soft">
                Describe the Symptoms in Your Words
              </label>
              <textarea
                rows={4}
                value={symptomText}
                onChange={(e) => setSymptomText(e.target.value)}
                placeholder="E.g., Lower leaves have brown spots with yellow borders, wilting stems, or white powdery spots on leaf surface..."
                className="mt-1.5 w-full rounded-xl border border-[var(--app-border)] bg-white p-3.5 text-sm text-ink placeholder:text-ink-soft/60 focus:border-emerald focus:outline-none"
              />
            </div>

            {/* Quick Symptom Chips */}
            <div>
              <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-ink-soft">Or click a sample symptom:</p>
              <div className="flex flex-wrap gap-2">
                {SAMPLE_SYMPTOMS.map((s) => (
                  <button
                    key={s.label}
                    type="button"
                    onClick={() => {
                      setSymptomCrop(s.crop)
                      setSymptomText(s.text)
                    }}
                    className="rounded-lg border border-[var(--app-border)] bg-[var(--app-bg)] px-2.5 py-1 text-xs text-ink transition hover:border-emerald hover:bg-emerald/5"
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>

            <button
              type="submit"
              disabled={!symptomText.trim()}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-6 py-2.5 text-sm font-semibold text-white shadow-glow disabled:opacity-50"
            >
              <Sparkles className="h-4 w-4" /> Diagnose Symptoms
            </button>
          </form>
        </GlassCard>
      )}

      {/* TAB 3: DIRECT DISEASE SEARCH */}
      {activeTab === 'search' && (
        <GlassCard className="p-6">
          <form onSubmit={handleSearchSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-ink-soft">
                Enter Disease or Pest Name
              </label>
              <div className="mt-1.5 flex gap-2">
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="E.g. Early Blight, Late Blight, Pink Bollworm, Rust, Blast, Powdery Mildew, Tikka..."
                  className="flex-1 rounded-xl border border-[var(--app-border)] bg-white px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-soft/60 focus:border-emerald focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={!searchQuery.trim()}
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white shadow-glow disabled:opacity-50"
                >
                  <Search className="h-4 w-4" /> Search
                </button>
              </div>
            </div>

            {/* Quick Disease Tags */}
            <div>
              <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-ink-soft">Common Diseases in India:</p>
              <div className="flex flex-wrap gap-2">
                {[
                  'Tomato Early Blight', 'Potato Late Blight', 'Cotton Bollworm',
                  'Wheat Rust', 'Rice Blast', 'Grapes Powdery Mildew', 'Banana Sigatoka',
                  'Soybean Mosaic', 'Sugarcane Red Rot', 'Onion Purple Blotch'
                ].map((name) => (
                  <button
                    key={name}
                    type="button"
                    onClick={() => {
                      setSearchQuery(name)
                    }}
                    className="rounded-lg border border-[var(--app-border)] bg-[var(--app-bg)] px-2.5 py-1 text-xs text-ink transition hover:border-emerald hover:bg-emerald/5"
                  >
                    {name}
                  </button>
                ))}
              </div>
            </div>
          </form>
        </GlassCard>
      )}

      {/* LOADING STATE */}
      {loading && (
        <div className="mt-6">
          {activeTab === 'photo' && preview ? (
            <GlassCard className="flex flex-col gap-5 p-5 sm:flex-row sm:items-center">
              <div className="relative h-40 w-40 shrink-0 self-center overflow-hidden rounded-2xl bg-[var(--app-bg)] sm:self-auto">
                <img src={preview} alt="Image being analyzed" className="h-full w-full object-cover" />
                <motion.span aria-hidden="true" className="absolute inset-0 bg-white/10 backdrop-blur-[2px]" initial={{ opacity: 0.5, backdropFilter: 'blur(5px)' }} animate={{ opacity: 0, backdropFilter: 'blur(0px)' }} transition={{ duration: 0.65, ease: 'easeOut' }} />
              </div>
              <div className="min-w-0 flex-1">
                <p className="font-display text-lg font-bold text-ink">Examining your image</p>
                <AnimatePresence mode="wait">
                  <motion.p key={scanStep} initial={{ opacity: 0, filter: 'blur(4px)' }} animate={{ opacity: 1, filter: 'blur(0px)' }} exit={{ opacity: 0, filter: 'blur(3px)' }} transition={{ duration: 0.25 }} className="mt-2 text-sm text-ink-soft" role="status">{scanSteps[scanStep]}</motion.p>
                </AnimatePresence>
                <div className="mt-4 flex flex-wrap gap-2">
                  {scanSteps.map((step, index) => <span key={step} className={`rounded-full px-2.5 py-1 text-[10px] font-semibold ${index <= scanStep ? 'bg-emerald/10 text-agri' : 'bg-[var(--app-bg)] text-ink-soft'}`}>{index < scanStep ? '✓ ' : ''}{step.replace('…', '')}</span>)}
                </div>
              </div>
            </GlassCard>
          ) : <PageLoader label={loaderLabel || 'Analyzing disease diagnostic data…'} />}
        </div>
      )}

      {/* RESULTS DISPLAY */}
      {result && !loading && (
        <AnimatePresence mode="wait">
          {/* CASE A: DISEASE NOT FOUND */}
          {result.found === false && (
            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              className="mt-6 space-y-4"
            >
              <div className="rounded-2xl border border-amber-300 bg-amber-50 p-6 shadow-sm">
                <div className="flex items-start gap-4">
                  <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-amber-100 text-amber-600">
                    <ShieldAlert className="h-7 w-7" />
                  </span>
                  <div className="space-y-2">
                    <h3 className="font-display text-lg font-bold text-amber-900">
                      {result.message || 'We could not identify the disease'}
                    </h3>
                    <p className="text-sm leading-relaxed text-amber-800">
                      {result.explanation || (
                        'The provided leaf image or symptom description does not match any documented disease in our database with high confidence.'
                      )}
                    </p>

                    {/* Guidance / Tips */}
                    <div className="mt-3 rounded-xl bg-white/70 p-4">
                      <p className="mb-2 text-xs font-bold uppercase tracking-wider text-amber-900">
                        What you can do next:
                      </p>
                      <ul className="space-y-1.5 text-xs text-amber-900">
                        {(result.guidance || result.suggestions || [
                          'Take a clear, close-up photograph of the affected leaf in bright natural daylight.',
                          'Check both upper and lower leaf surfaces for spot patterns or insect colonies.',
                          'Try describing the symptoms using the "Describe Symptoms" tab above.',
                          'Consult your nearest Krishi Vigyan Kendra (KVK) officer for physical leaf sample analysis.'
                        ]).map((tip, idx) => (
                          <li key={idx} className="flex items-start gap-2">
                            <span className="font-bold">•</span>
                            <span>{tip}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <div className="mt-4 flex flex-wrap gap-3 pt-2">
                      <button
                        type="button"
                        onClick={() => { setActiveTab('symptoms'); setResult(null) }}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 px-4 py-2 text-xs font-bold text-white shadow-sm transition hover:bg-amber-700"
                      >
                        <FileText className="h-3.5 w-3.5" /> Try Describing Symptoms Instead
                      </button>
                      <button
                        type="button"
                        onClick={() => { setActiveTab('photo'); setResult(null) }}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-amber-300 bg-white px-4 py-2 text-xs font-bold text-amber-900 transition hover:bg-amber-100"
                      >
                        <RefreshCw className="h-3.5 w-3.5" /> Retake Photo
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </motion.div>
          )}

          {/* CASE B: DISEASE CONFIDENTLY IDENTIFIED */}
          {result.found === true && (
            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              className="mt-6 space-y-6"
            >
              {/* Disclaimer Notice */}
              <div className="flex items-start gap-2 rounded-2xl bg-wheat/12 px-4 py-3 text-xs font-medium text-lime">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>AI diagnostic recommendations are for farm advisory guidance. {!photoCrop && "Note: Crop was auto-detected; please verify the crop type for better accuracy."} Always follow local agricultural university spray schedules and product packaging labels.</span>
              </div>

              {/* Disease Summary Card */}
              <GlassCard className="p-6">
                <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--app-border)] pb-4">
                  <div className="flex items-center gap-3">
                    <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest shadow-glow">
                      <Bug className="h-6 w-6 text-white" />
                    </span>
                    <div>
                      <p className="font-display text-xl font-bold text-ink">{result.disease}</p>
                      <p className="text-xs text-ink-soft">
                        Crop: 
<strong className="text-agri">{result.crop}</strong>
{(!photoCrop && result.found) && (
  <span className="ml-2 inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-700">
    <AlertTriangle className="h-3 w-3" /> Auto-detected
  </span>
)}
 · Model estimate: <strong className="text-emerald">{result.confidence}%</strong>
                        {result.detectedVia && ` · ${result.detectedVia}`}
                      </p>
                    </div>
                  </div>
                  {result.severity && (
                    <span className={`rounded-xl px-3 py-1.5 text-xs font-bold ${
                      result.severity === 'High'
                        ? 'bg-red-100 text-red-700'
                        : result.severity === 'None'
                        ? 'bg-emerald-100 text-emerald-700'
                        : 'bg-amber-100 text-amber-800'
                    }`}>
                      Severity: {result.severity}
                    </span>
                  )}
                </div>

                {result.explanation && <p className="mt-4 rounded-xl bg-[var(--app-bg)] p-3 text-sm leading-relaxed text-ink">{result.explanation}</p>}
                {result.alternatives?.length > 0 && <p className="mt-3 text-xs text-ink-soft">Other possibilities to check: {result.alternatives.join(', ')}</p>}

                {/* Symptoms Observed */}
                <div className="mt-5">
                  <p className="mb-2.5 text-xs font-bold uppercase tracking-wide text-ink-soft">
                    Observed Symptoms & Identification Marks
                  </p>
                  <ul className="space-y-2">
                    {(result.observations?.length ? result.observations : result.symptoms || []).map((s, idx) => (
                      <li key={idx} className="flex items-start gap-2 text-sm text-ink">
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-agri" />
                        <span>{s}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </GlassCard>

              {/* Medicines & Remedies Cards */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                {/* Chemical Medicine */}
                <GlassCard className="p-6">
                  <div className="mb-3 flex items-center gap-2">
                    <Pill className="h-5 w-5 text-agri" />
                    <h4 className="font-display text-base font-bold text-ink">Chemical Medicine & Dosage</h4>
                  </div>
                  <div className="rounded-xl border border-emerald/20 bg-emerald/5 p-4 text-sm leading-relaxed text-ink">
                    <strong className="block text-xs uppercase tracking-wider text-agri mb-1">Recommended Spray Formulation:</strong>
                    {result.treatment?.chemical || 'No crop-specific medicine is listed. Confirm the diagnosis with your local KVK before choosing a product.'}
                  </div>
                  <p className="mt-3 text-xs italic text-ink-soft">
                    ⚠️ Wear protective gloves and face mask during spray application. Adhere strictly to the pre-harvest interval (PHI).
                  </p>
                </GlassCard>

                {/* Organic Alternative */}
                <GlassCard className="p-6">
                  <div className="mb-3 flex items-center gap-2">
                    <Leaf className="h-5 w-5 text-agri" />
                    <h4 className="font-display text-base font-bold text-ink">Organic / Biological Remedy</h4>
                  </div>
                  <div className="rounded-xl border border-lime/20 bg-lime/5 p-4 text-sm leading-relaxed text-ink">
                    <strong className="block text-xs uppercase tracking-wider text-lime mb-1">Eco-Friendly Management:</strong>
                    {result.treatment?.organic || 'No crop-specific organic treatment is listed. Use sanitation and monitoring while seeking local advice.'}
                  </div>
                  <p className="mt-3 text-xs text-ink-soft">
                    Safe for beneficial pollinators, soil microbes, and organic certification standards.
                  </p>
                </GlassCard>
              </div>

              {/* Prevention Practices */}
              {result.treatment?.prevention && result.treatment.prevention.length > 0 && (
                <GlassCard className="p-6">
                  <div className="mb-3 flex items-center gap-2">
                    <ShieldCheck className="h-5 w-5 text-agri" />
                    <h4 className="font-display text-base font-bold text-ink">Preventive Cultural Actions</h4>
                  </div>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    {result.treatment.prevention.map((p, idx) => (
                      <div key={idx} className="flex items-start gap-2 rounded-xl bg-[var(--app-bg)] p-3 text-xs leading-relaxed text-ink">
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />
                        <span>{p}</span>
                      </div>
                    ))}
                  </div>
                </GlassCard>
              )}

              {/* RECOMMENDED VIDEOS (YouTube, Instagram, Facebook) */}
              {result.videos && result.videos.length > 0 && (
                <div>
                  <div className="mb-3.5 flex items-center gap-2">
                    <Play className="h-5 w-5 text-[var(--app-danger)]" />
                    <h4 className="font-display text-base font-bold text-ink">
                      Recommended Video Tutorials & Reels (YouTube · Instagram · Facebook)
                    </h4>
                  </div>

                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                    {result.videos.map((v, idx) => (
                      <GlassCard key={idx} className="flex flex-col justify-between overflow-hidden p-0 shadow-sm transition hover:shadow-card">
                        {/* Video Card Header with Platform Styling */}
                        <div className={`p-4 text-white ${
                          v.platform === 'youtube'
                            ? 'bg-gradient-to-r from-red-600 to-red-700'
                            : v.platform === 'instagram'
                            ? 'bg-gradient-to-r from-pink-600 via-purple-600 to-indigo-600'
                            : 'bg-gradient-to-r from-blue-600 to-blue-700'
                        }`}>
                          <div className="flex items-center justify-between">
                            <span className="flex items-center gap-1.5 rounded-full bg-black/20 px-2.5 py-0.5 text-[10px] font-bold tracking-wider uppercase backdrop-blur-sm">
                              {v.platform === 'youtube' && <YoutubeIcon className="h-3 w-3" />}
                              {v.platform === 'instagram' && <InstagramIcon className="h-3 w-3" />}
                              {v.platform === 'facebook' && <FacebookIcon className="h-3 w-3" />}
                              {v.badge}
                            </span>
                            <span className="text-[11px] font-medium opacity-90">{v.duration}</span>
                          </div>
                          <p className="mt-3 line-clamp-2 font-display text-sm font-bold text-white">
                            {v.title}
                          </p>
                        </div>

                        {/* Video Card Body */}
                        <div className="p-4">
                          <p className="text-xs text-ink-soft">
                            Source: <strong className="text-ink">{v.channel}</strong>
                          </p>

                          <a
                            href={v.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className={`mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl py-2.5 text-xs font-bold text-white shadow-sm transition hover:brightness-110 ${
                              v.platform === 'youtube'
                                ? 'bg-red-600'
                                : v.platform === 'instagram'
                                ? 'bg-gradient-to-r from-purple-600 to-pink-600'
                                : 'bg-blue-600'
                            }`}
                          >
                            Watch on {v.platform === 'youtube' ? 'YouTube' : v.platform === 'instagram' ? 'Instagram' : 'Facebook'}
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        </div>
                      </GlassCard>
                    ))}
                  </div>
                </div>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      )}
      {result && !loading && <DiseaseAdvisorChat result={result} user={user} />}
    </div>
  )
}
