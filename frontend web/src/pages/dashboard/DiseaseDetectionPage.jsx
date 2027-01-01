import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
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
  RefreshCw,
  ShieldCheck,
  MessageCircle,
  Send,
  Bot,
  History,
  BookOpen,
  MapPin,
  Save,
  ArrowUpRight,
  Lock,
  CalendarPlus,
} from 'lucide-react'

import SectionHeader from '../../components/shared/SectionHeader.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { PageLoader } from '../../components/shared/Loader.jsx'
import { sendMessage } from '../../services/chatService.js'
import { getFarmDashboardSummary } from '../../services/farmerService.js'
import {
  analyzeLeafImage,
  createDiseaseFollowupTask,
  diagnoseBySymptoms,
  fetchPrivateDiseaseImageUrl,
  getDiseaseHistory,
  searchDiseaseDirectly,
  updateDiseaseNotes,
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
    type: 'early_blight',
  },
  {
    name: 'Tomato Late Blight',
    crop: 'Tomato',
    disease: 'Late Blight (Phytophthora infestans)',
    img: 'https://images.unsplash.com/photo-1598512752271-33f913a5af13?w=400&auto=format&fit=crop&q=80',
    type: 'late_blight',
  },
  {
    name: 'Tomato Leaf Reference',
    crop: 'Tomato',
    disease: 'Foliar Inspection Reference',
    img: 'https://images.unsplash.com/photo-1518531933037-91b2f5f229cc?w=400&auto=format&fit=crop&q=80',
    type: 'healthy',
  },
]

const SAMPLE_IMAGE_FALLBACK = 'https://images.unsplash.com/photo-1592924357228-91a4daadcfea?w=400&auto=format&fit=crop&q=80'

const POPULAR_CROPS = [
  'Tomato', 'Potato', 'Cotton', 'Wheat', 'Rice (Paddy)',
  'Sugarcane', 'Soybean', 'Onion', 'Chilli', 'Grapes', 'Mango', 'Banana',
]

const SAMPLE_SYMPTOMS = [
  { label: 'Tomato leaf brown circular rings', crop: 'Tomato', text: 'Dark brown concentric ring spots on older leaves with yellow halo surrounding them' },
  { label: 'Cotton bollworm bore holes', crop: 'Cotton', text: 'Small holes in green bolls with caterpillars feeding inside and flared squares' },
  { label: 'Wheat yellow stripe rust', crop: 'Wheat', text: 'Yellow powdery pustules aligned in linear stripes along the leaf veins' },
  { label: 'Grape white powdery dust', crop: 'Grapes', text: 'White powdery coating covering leaves and young bunches causing berry cracking' },
]

const SYMPTOM_FOCUS_OPTIONS = [
  'Leaf colour changes',
  'Spots',
  'Wilting',
  'Stem damage',
  'Root damage',
  'Fruit damage',
  'Pest activity',
]

const FOLLOW_UP_STATUS_OPTIONS = [
  { id: 'open', label: 'Open' },
  { id: 'monitoring', label: 'Monitoring' },
  { id: 'kvk_consulted', label: 'KVK Consulted' },
  { id: 'resolved', label: 'Resolved' },
]

function preferredDiagnosisLanguage(value) {
  const language = String(value || '').toLowerCase()
  if (language.includes('marathi') || language.includes('मराठी')) return 'Marathi'
  if (language.includes('hindi') || language.includes('हिंदी') || language.includes('हिन्दी')) return 'Hindi'
  return 'English'
}

function PrivateDiseaseThumbnail({ imageId, alt }) {
  const [url, setUrl] = useState(null)

  useEffect(() => {
    let active = true
    let createdUrl = null
    if (!imageId) {
      setUrl(null)
      return undefined
    }
    fetchPrivateDiseaseImageUrl(imageId)
      .then((objUrl) => {
        if (!active) {
          if (objUrl) URL.revokeObjectURL(objUrl)
          return
        }
        createdUrl = objUrl
        setUrl(objUrl)
      })
      .catch(() => {
        if (active) setUrl(null)
      })
    return () => {
      active = false
      if (createdUrl) URL.revokeObjectURL(createdUrl)
    }
  }, [imageId])

  if (!url) return null
  return <img src={url} alt={alt} className="h-20 w-20 shrink-0 rounded-xl border border-[var(--app-border)] object-cover" />
}

function UnifiedDiseaseFollowUp({ result, user, onOpenMainChat }) {
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content: 'Ask a follow-up question about this crop health assessment—symptoms, spread prevention, alternative causes, or next safe actions. This thread connects directly to your main AgroTech AI Chat.',
    },
  ])
  const [question, setQuestion] = useState('')
  const [sending, setSending] = useState(false)
  const [conversationId, setConversationId] = useState(null)
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, sending])

  const sendQuestion = async (textToAsk) => {
    const text = String(textToAsk || '').trim()
    if (!text || sending) return

    const nextMessages = [...messages, { role: 'user', content: text }]
    setMessages(nextMessages)
    setQuestion('')
    setSending(true)

    try {
      const history = nextMessages.slice(1, -1).slice(-10).map(({ role, content }) => ({ role, content }))
      const response = await sendMessage(
        text,
        user,
        null,
        preferredDiagnosisLanguage(user?.language),
        history,
        null,
        {
          conversationId,
          allocationId: result.allocation_id || null,
          plotId: result.plot_id || null,
          diseaseRecordId: result.record_id || null,
          healthContext: result,
        }
      )
      if (response?.conversation_id) setConversationId(response.conversation_id)
      const answer = typeof response?.content === 'string'
        ? response.content
        : typeof response?.message === 'string'
          ? response.message
          : 'Could not get a reliable answer right now. Please try again or consult your local KVK.'
      setMessages((current) => [...current, { role: 'assistant', content: answer }])
    } catch {
      setMessages((current) => [
        ...current,
        {
          role: 'assistant',
          content: 'Could not reach the main AI chat service right now. Please retry or confirm with your local KVK or agriculture officer.',
        },
      ])
    } finally {
      setSending(false)
    }
  }

  return (
    <GlassCard className="mt-6 overflow-hidden p-0">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] px-5 py-4">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald/10 text-agri">
            <MessageCircle className="h-5 w-5" />
          </span>
          <div>
            <h3 className="font-display font-bold text-ink">Follow-Up in AgroTech AI Chat</h3>
            <p className="text-xs text-ink-soft">Uses your crop, plot, and assessment context inside your unified chat history</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => onOpenMainChat(result, conversationId)}
          className="inline-flex items-center gap-1.5 rounded-xl border border-emerald/30 bg-emerald/10 px-3.5 py-2 text-xs font-semibold text-agri transition hover:bg-emerald/15"
        >
          Open in Main AI Chat <ArrowUpRight className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-[var(--app-border)]/60 bg-[var(--app-bg)]/50 px-4 py-2.5 sm:px-5">
        {[
          'How do I prevent this from spreading to nearby plants?',
          'What is the next recommended field step right now?',
          'Could this be nutrient deficiency or pest injury instead?',
        ].map((chip) => (
          <button
            key={chip}
            type="button"
            disabled={sending}
            onClick={() => sendQuestion(chip)}
            className="rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-1 text-[11px] font-medium text-ink transition hover:border-emerald hover:text-agri disabled:opacity-50"
          >
            {chip}
          </button>
        ))}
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
        {sending && <p className="ml-7 text-xs text-ink-soft" role="status">Asking AgroTech AI with crop health context…</p>}
        <div ref={endRef} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault()
          sendQuestion(question)
        }}
        className="flex gap-2 border-t border-[var(--app-border)] p-3 sm:p-4"
      >
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          disabled={sending}
          aria-label="Ask a question about this assessment"
          placeholder="Ask about prevention, alternative causes, or next steps…"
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

export default function DiseaseDetectionPage() {
  const { user } = useAuth()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState('photo') // 'photo' | 'symptoms' | 'search' | 'history'

  // Farm crop & plot associations
  const [allocations, setAllocations] = useState([])
  const [plots, setPlots] = useState([])
  const [selectedAllocationId, setSelectedAllocationId] = useState('')
  const [selectedPlotId, setSelectedPlotId] = useState('')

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

  // Symptom Description & Direct Search State
  const [symptomCrop, setSymptomCrop] = useState('')
  const [symptomText, setSymptomText] = useState('')
  const [symptomTags, setSymptomTags] = useState([])
  const [searchQuery, setSearchQuery] = useState('')

  // Diagnostic Result State
  const [loading, setLoading] = useState(false)
  const [loaderLabel, setLoaderLabel] = useState('')
  const [result, setResult] = useState(null)
  const [scanStep, setScanStep] = useState(0)

  // Crop Health History State
  const [historyRecords, setHistoryRecords] = useState([])
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [historyFilterCrop, setHistoryFilterCrop] = useState('')
  const [editingNotesId, setEditingNotesId] = useState(null)
  const [notesDraft, setNotesDraft] = useState('')
  const [statusDraft, setStatusDraft] = useState('monitoring')
  const [savingNotes, setSavingNotes] = useState(false)
  const [creatingTaskId, setCreatingTaskId] = useState(null)

  const scanSteps = [
    'Validating image format, size & clarity…',
    'Identifying the crop, plant part & affected area…',
    'Checking disease, pest, nutrient & stress differentials…',
    'Matching verified AgroTech crop catalog guidance…',
  ]

  const loadFarmAndHistory = useCallback(async () => {
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (isDailyUse || (!user && !hasToken)) {
      setAllocations([])
      setPlots([])
      setSelectedAllocationId('')
      setSelectedPlotId('')
      setHistoryRecords([])
      return
    }
    try {
      const summary = await getFarmDashboardSummary()
      setAllocations(Array.isArray(summary?.allocations) ? summary.allocations : [])
      setPlots(Array.isArray(summary?.plots) ? summary.plots : [])
    } catch {
      setAllocations(Array.isArray(user?.allocations) ? user.allocations : [])
      setPlots(Array.isArray(user?.plots) ? user.plots : [])
    }

    setLoadingHistory(true)
    try {
      const hist = await getDiseaseHistory({ limit: 30, mode: appMode })
      setHistoryRecords(Array.isArray(hist?.records) ? hist.records : [])
    } catch {
      setHistoryRecords([])
    } finally {
      setLoadingHistory(false)
    }
  }, [user, isDailyUse, appMode])

  useEffect(() => {
    loadFarmAndHistory()
  }, [loadFarmAndHistory])

  const handleAllocationPick = (aid) => {
    setSelectedAllocationId(aid)
    const alloc = allocations.find((a) => a.id === aid)
    if (alloc) {
      setPhotoCrop(alloc.cropName || '')
      setSymptomCrop(alloc.cropName || '')
      if (alloc.plotId) setSelectedPlotId(alloc.plotId)
    }
  }

  const stopCamera = () => {
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
  }
  useEffect(() => () => stopCamera(), [])

  const startCamera = async (deviceId = null) => {
    setCameraError('')
    try {
      stopCamera()
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Live camera is unavailable in this browser. Use the mobile camera input below.')
      const stream = await navigator.mediaDevices.getUserMedia({
        video: deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: 'environment' }, width: { ideal: 1600 }, height: { ideal: 1200 } },
        audio: false,
      })
      streamRef.current = stream
      setCameraOpen(true)
      const devices = await navigator.mediaDevices.enumerateDevices()
      const cameras = devices.filter((device) => device.kind === 'videoinput')
      setCameraIds(cameras.map((device) => device.deviceId))
      const activeId = stream.getVideoTracks()[0]?.getSettings()?.deviceId
      setCameraIndex(Math.max(0, cameras.findIndex((device) => device.deviceId === activeId)))
      requestAnimationFrame(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream
          videoRef.current.play().catch(() => {})
        }
      })
    } catch (error) {
      stopCamera()
      setCameraError(error.name === 'NotAllowedError' ? 'Camera permission was denied. Allow camera access or choose a photo instead.' : error.message || 'Could not open camera.')
      setCameraOpen(false)
    }
  }

  const capturePhoto = () => {
    const video = videoRef.current
    const canvas = canvasRef.current
    if (!video?.videoWidth || !canvas) {
      setCameraError('Camera is still starting. Please wait a moment and try again.')
      return
    }
    const scale = Math.min(1, 1920 / video.videoWidth, 1920 / video.videoHeight)
    canvas.width = Math.round(video.videoWidth * scale)
    canvas.height = Math.round(video.videoHeight * scale)
    canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height)
    canvas.toBlob((blob) => {
      if (!blob) {
        setCameraError('Could not capture this photo. Please try again.')
        return
      }
      const file = new File([blob], `leaf-${Date.now()}.jpg`, { type: 'image/jpeg' })
      if (file.size > 10 * 1024 * 1024) {
        setCameraError('This photo is over the 10 MB limit. Retake at lower resolution.')
        return
      }
      setCapturedPhoto(file)
      setPreview((old) => { if (old?.startsWith('blob:')) URL.revokeObjectURL(old); return URL.createObjectURL(file) })
      stopCamera()
      setCameraOpen(false)
    }, 'image/jpeg', 0.9)
  }

  useEffect(() => {
    if (!loading || activeTab !== 'photo') {
      setScanStep(0)
      return undefined
    }
    const timer = window.setInterval(() => setScanStep((step) => Math.min(step + 1, scanSteps.length - 1)), 1800)
    return () => window.clearInterval(timer)
  }, [loading, activeTab, scanSteps.length])

  const handleFile = (file) => {
    if (!file) return
    const allowedMime = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp']
    if (file.type && !allowedMime.includes(file.type.toLowerCase())) {
      setResult({
        found: false,
        status: 'invalid_image',
        message: 'Unsupported image format.',
        explanation: 'Please upload a JPEG, PNG, or WebP photo of one affected leaf or plant part.',
        guidance: ['Supported formats: JPEG, PNG, and WebP (max 10 MB).'],
      })
      return
    }
    if (file.size > 10 * 1024 * 1024) {
      setResult({
        found: false,
        status: 'image_too_large',
        message: 'This image exceeds the 10 MB size limit.',
        explanation: 'Choose a smaller JPEG/PNG/WebP image or capture a compressed photo.',
        guidance: ['Maximum file size is 10 MB.'],
      })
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
    setLoaderLabel('Analyzing uploaded photo with AgroTech Vision & checking catalog references…')
    setResult(null)

    const res = await analyzeLeafImage(
      pendingFile,
      confirmedCrop,
      preferredDiagnosisLanguage(user?.language),
      symptomAnswers,
      { allocationId: selectedAllocationId || null, plotId: selectedPlotId || null, mode: appMode }
    )
    setLoading(false)
    setResult(res)
    setPendingFile(null)
    loadFarmAndHistory()
  }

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
      const res = await analyzeLeafImage(
        file,
        sample.crop,
        preferredDiagnosisLanguage(user?.language),
        {},
        { allocationId: selectedAllocationId || null, plotId: selectedPlotId || null, mode: appMode }
      )
      setLoading(false)
      setResult(res)
      loadFarmAndHistory()
    } catch {
      const res = await analyzeLeafImage(new File([], 'sample-leaf.jpg'), sample.crop)
      setLoading(false)
      setResult(res)
    }
  }

  const handleSymptomSubmit = async (e) => {
    e?.preventDefault()
    if (!symptomText.trim()) return

    setLoading(true)
    setLoaderLabel('Comparing symptom patterns with verified agricultural disease profiles…')
    setResult(null)

    const res = await diagnoseBySymptoms({
      crop: symptomCrop,
      description: symptomText,
      language: preferredDiagnosisLanguage(user?.language),
      allocationId: selectedAllocationId || null,
      plotId: selectedPlotId || null,
      symptomCategories: symptomTags,
      mode: appMode,
    })
    setLoading(false)
    setResult(res)
    loadFarmAndHistory()
  }

  const handleSearchSubmit = async (e) => {
    e?.preventDefault()
    if (!searchQuery.trim()) return

    setLoading(true)
    setLoaderLabel(`Searching crop disease guide for '${searchQuery}'…`)
    setResult(null)

    const res = await searchDiseaseDirectly(searchQuery)
    setLoading(false)
    setResult(res)
  }

  const handleSaveFollowUpNotes = async (recordId) => {
    if (savingNotes) return
    setSavingNotes(true)
    try {
      const res = await updateDiseaseNotes(recordId, notesDraft, statusDraft, appMode)
      if (res?.record) {
        setHistoryRecords((prev) => prev.map((r) => (r.id === recordId ? res.record : r)))
      }
      setEditingNotesId(null)
    } catch {
      // keep editing state on error
    } finally {
      setSavingNotes(false)
    }
  }

  const handleScheduleFollowupTask = async (recordId) => {
    if (creatingTaskId || isDailyUse) return
    setCreatingTaskId(recordId)
    try {
      const res = await createDiseaseFollowupTask(recordId, {}, appMode)
      if (res?.record) {
        setHistoryRecords((prev) => prev.map((r) => (r.id === recordId ? res.record : r)))
      }
    } catch {
      // keep history visible cleanly
    } finally {
      setCreatingTaskId(null)
    }
  }

  const openInMainChat = (healthCtx, conversationId = null) => {
    navigate('/ai-chat', {
      state: {
        conversationId: conversationId || null,
        allocationId: healthCtx?.allocation_id || selectedAllocationId || null,
        plotId: healthCtx?.plot_id || selectedPlotId || null,
        diseaseRecordId: healthCtx?.record_id || healthCtx?.id || null,
        healthContext: healthCtx || null,
        suggestedPrompt: healthCtx?.disease
          ? `Help me manage ${healthCtx.disease} on my ${healthCtx.crop || 'crop'}${healthCtx.plot_name ? ` (${healthCtx.plot_name})` : ''}. How do I prevent spread and what is my next safe step?`
          : 'Help me evaluate possible crop health issues on my farm.',
      },
    })
  }

  const filteredHistory = historyRecords.filter((rec) => {
    if (!historyFilterCrop) return true
    return String(rec.crop || '').toLowerCase().includes(historyFilterCrop.toLowerCase())
  })

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Session 7 · Crop Health Intelligence"
        title="Crop-Linked Disease Detection & Diagnosis"
        description="Analyze crop images, check symptom differentials across fungal, bacterial, viral, pest, nutrient, and stress causes, and track plot-linked follow-up history."
      />
      <p className="-mt-4 rounded-xl border border-emerald/10 bg-emerald/5 px-4 py-2.5 text-xs text-ink-soft">
        Safety first: AI analysis provides a preliminary visual screening, not a confirmed lab diagnosis. Always inspect pests/nutrients/stress alongside disease and confirm with your local KVK before spraying.
      </p>

      {isDailyUse && (
        <GlassCard className="border border-amber-500/35 bg-amber-500/10 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-ink">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-amber-600 shrink-0" />
              <span>
                <strong>Daily Use mode active:</strong> General crop health screening is available below, while private farm allocations, plots, and diagnosis history remain isolated in My Farm mode.
              </span>
            </div>
            <button
              type="button"
              onClick={() => setAppMode(APP_MODES.MY_FARM)}
              className="rounded-xl bg-gradient-to-r from-emerald to-forest px-3.5 py-2 font-semibold text-white"
            >
              Switch to My Farm
            </button>
          </div>
        </GlassCard>
      )}

      {/* Farm Crop & Plot Association Bar */}
      {!isDailyUse && (allocations.length > 0 || plots.length > 0) && (
        <GlassCard className="p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                Associate with Saved Crop Allocation
              </label>
              <select
                value={selectedAllocationId}
                onChange={(e) => handleAllocationPick(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink focus:border-emerald focus:outline-none"
              >
                <option value="">-- Optional: Select active crop plan --</option>
                {allocations.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.cropName}{a.variety ? ` (${a.variety})` : ''} · {a.allocatedAcres} ac{a.plotName ? ` · ${a.plotName}` : ''}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                Associate with Farm Plot
              </label>
              <select
                value={selectedPlotId}
                onChange={(e) => setSelectedPlotId(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2 text-xs text-ink focus:border-emerald focus:outline-none"
              >
                <option value="">-- Optional: Select plot --</option>
                {plots.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.plotName} ({p.acres} ac)
                  </option>
                ))}
              </select>
            </div>
          </div>
        </GlassCard>
      )}

      {/* Mode Selection Tabs */}
      <div className="flex flex-wrap gap-2 rounded-2xl bg-[var(--app-border)]/40 p-1.5">
        {[
          { id: 'photo', label: 'Scan Leaf Photo', icon: Camera },
          { id: 'symptoms', label: 'Describe Symptoms', icon: FileText },
          { id: 'search', label: 'Search Reference Guide', icon: Search },
          { id: 'history', label: `Crop Health History${historyRecords.length ? ` (${historyRecords.length})` : ''}`, icon: History },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => {
              setActiveTab(tab.id)
              if (tab.id !== 'history') setResult(null)
            }}
            className={`flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-bold transition-all sm:text-sm ${
              activeTab === tab.id ? 'bg-white text-ink shadow-sm' : 'text-ink-soft hover:text-ink'
            }`}
          >
            <tab.icon className="h-4 w-4 text-emerald" /> {tab.label}
          </button>
        ))}
      </div>

      {/* TAB 1: PHOTO SCAN */}
      {activeTab === 'photo' && (
        <div className="space-y-4">
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-soft">
              Quick Test Demo: Click a sample leaf to inspect workflow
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
                Crop in this photo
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
                <option value="Other">Other crop</option>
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
                <img src={preview} alt="Uploaded crop preview" className="mb-4 h-40 w-40 rounded-2xl object-cover shadow-card" />
              ) : (
                <span className="mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest shadow-glow">
                  <UploadCloud className="h-7 w-7 text-white" />
                </span>
              )}
              <p className="font-display text-sm font-bold text-ink">Drag &amp; drop a clear leaf, stem, or fruit photo</p>
              <p className="mt-1 text-xs text-ink-soft">Supports JPEG, PNG, and WebP up to 10 MB</p>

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
                <button
                  type="button"
                  onClick={() => captureInputRef.current?.click()}
                  className="inline-flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-2.5 text-xs font-semibold text-ink-soft hover:text-ink"
                >
                  Mobile Camera
                </button>
              </div>
              <input
                ref={inputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={(e) => { handleFile(e.target.files?.[0]); e.target.value = '' }}
              />
              <input
                ref={captureInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                capture="environment"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) {
                    setCapturedPhoto(file)
                    handleFile(file)
                  }
                  e.target.value = ''
                }}
              />
            </div>
          </GlassCard>

          {isConfirmingCrop && pendingFile && (
            <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}>
              <GlassCard className="mt-4 space-y-4 p-5">
                <div>
                  <h3 className="font-display text-lg font-bold text-ink">Confirm crop &amp; field observations before analysis</h3>
                  <p className="mt-1 text-sm text-ink-soft">Review your image preview above and select the crop to narrow verified disease references.</p>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="text-xs font-semibold text-ink-soft">
                    Crop
                    <select value={photoCrop} onChange={(e) => setPhotoCrop(e.target.value)} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2.5 text-sm text-ink">
                      <option value="">Select crop</option>
                      {POPULAR_CROPS.map((crop) => <option key={crop} value={crop}>{crop}</option>)}
                      <option value="Other">Other</option>
                    </select>
                  </label>
                  {photoCrop === 'Other' && (
                    <label className="text-xs font-semibold text-ink-soft">
                      Crop name
                      <input value={symptomCrop} onChange={(e) => setSymptomCrop(e.target.value)} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] px-3 py-2.5 text-sm text-ink" placeholder="Enter crop name" />
                    </label>
                  )}
                  <label className="text-xs font-semibold text-ink-soft">
                    Affected part
                    <select value={symptomAnswers.plantPart} onChange={(e) => setSymptomAnswers((a) => ({ ...a, plantPart: e.target.value }))} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2.5 text-sm text-ink">
                      <option value="">Choose if known</option>
                      {['Leaves', 'Stem', 'Roots', 'Fruits', 'Entire plant'].map((p) => <option key={p}>{p}</option>)}
                    </select>
                  </label>
                  <label className="text-xs font-semibold text-ink-soft">
                    When did symptoms begin?
                    <select value={symptomAnswers.onset} onChange={(e) => setSymptomAnswers((a) => ({ ...a, onset: e.target.value }))} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2.5 text-sm text-ink">
                      <option value="">Choose if known</option>
                      {['Today', '2–3 days ago', 'About a week ago', 'More than a week ago'].map((v) => <option key={v}>{v}</option>)}
                    </select>
                  </label>
                  <label className="text-xs font-semibold text-ink-soft">
                    How much of the crop is affected?
                    <select value={symptomAnswers.spread} onChange={(e) => setSymptomAnswers((a) => ({ ...a, spread: e.target.value }))} className="mt-1 block w-full rounded-xl border border-[var(--app-border)] bg-white px-3 py-2.5 text-sm text-ink">
                      <option value="">Choose if known</option>
                      {['A few plants', 'Less than 25%', '25–50%', 'More than 50%'].map((v) => <option key={v}>{v}</option>)}
                    </select>
                  </label>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={!photoCrop || (photoCrop === 'Other' && !symptomCrop.trim())}
                    onClick={() => { if (photoCrop === 'Other') setPhotoCrop(symptomCrop.trim()); confirmAndAnalyze() }}
                    className="rounded-xl bg-gradient-to-r from-emerald to-forest px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
                  >
                    Confirm crop &amp; analyze
                  </button>
                  <button
                    type="button"
                    onClick={() => { setPendingFile(null); setIsConfirmingCrop(false) }}
                    className="rounded-xl border border-[var(--app-border)] px-4 py-2.5 text-sm font-semibold text-ink"
                  >
                    Cancel
                  </button>
                </div>
              </GlassCard>
            </motion.div>
          )}

          {cameraError && <p role="alert" className="mt-3 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">{cameraError}</p>}
          {cameraError && (
            <button type="button" onClick={() => captureInputRef.current?.click()} className="mt-2 rounded-xl border border-emerald/30 px-4 py-2 text-sm font-semibold text-agri">
              Use device camera / choose photo
            </button>
          )}
          {capturedPhoto && !loading && !result && !isConfirmingCrop && (
            <div className="mt-3 flex gap-3">
              <button type="button" onClick={() => startCamera()} className="rounded-xl border px-4 py-2 text-sm font-semibold">Retake Photo</button>
              <button type="button" onClick={() => { setPendingFile(capturedPhoto); setIsConfirmingCrop(true) }} className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-sm font-semibold text-white">Use This Photo</button>
            </div>
          )}
          <video ref={videoRef} muted playsInline className={cameraOpen && !capturedPhoto ? 'mt-4 max-h-[60vh] w-full rounded-2xl bg-black object-contain' : 'hidden'} />
          <canvas ref={canvasRef} className="hidden" />
          {cameraOpen && (
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={capturePhoto} className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-sm font-semibold text-white">Capture Photo</button>
              {cameraIds.length > 1 && (
                <button type="button" onClick={() => startCamera(cameraIds[(cameraIndex + 1) % cameraIds.length])} className="rounded-xl border px-4 py-2 text-sm font-semibold">Switch Camera</button>
              )}
              <button type="button" onClick={() => { stopCamera(); setCameraOpen(false) }} className="rounded-xl border px-4 py-2 text-sm font-semibold">Close Camera</button>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: DESCRIBE SYMPTOMS */}
      {activeTab === 'symptoms' && (
        <GlassCard className="p-6">
          <form onSubmit={handleSymptomSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-ink-soft">
                Select Crop (Optional)
              </label>
              <select
                value={symptomCrop}
                onChange={(e) => setSymptomCrop(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[var(--app-border)] bg-white px-3.5 py-2.5 text-sm text-ink focus:border-emerald focus:outline-none"
              >
                <option value="">-- All Crops / Not Sure --</option>
                {POPULAR_CROPS.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-ink-soft">
                Symptom Focus Areas (Optional)
              </label>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {SYMPTOM_FOCUS_OPTIONS.map((tag) => {
                  const selected = symptomTags.includes(tag)
                  return (
                    <button
                      key={tag}
                      type="button"
                      onClick={() =>
                        setSymptomTags((prev) =>
                          prev.includes(tag) ? prev.filter((item) => item !== tag) : [...prev, tag]
                        )
                      }
                      className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                        selected
                          ? 'border-emerald bg-emerald/15 text-agri'
                          : 'border-[var(--app-border)] bg-[var(--app-bg)] text-ink-soft hover:text-ink'
                      }`}
                    >
                      {tag}
                    </button>
                  )
                })}
              </div>
            </div>

            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-ink-soft">
                Describe Visible Symptoms
              </label>
              <textarea
                rows={4}
                value={symptomText}
                onChange={(e) => setSymptomText(e.target.value)}
                placeholder="E.g., Lower leaves have brown concentric spots with yellow borders, white powder on young shoots, or sucking insects on undersides..."
                className="mt-1.5 w-full rounded-xl border border-[var(--app-border)] bg-white p-3.5 text-sm text-ink placeholder:text-ink-soft/60 focus:border-emerald focus:outline-none"
              />
            </div>

            <div>
              <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-ink-soft">Sample field observations:</p>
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
              <Sparkles className="h-4 w-4" /> Assess Symptoms
            </button>
          </form>
        </GlassCard>
      )}

      {/* TAB 3: DIRECT CATALOG SEARCH */}
      {activeTab === 'search' && (
        <GlassCard className="p-6">
          <form onSubmit={handleSearchSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-ink-soft">
                Search Verified Disease or Pest Guide
              </label>
              <div className="mt-1.5 flex gap-2">
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="E.g. Early Blight, Late Blight, Pink Bollworm, Rust, Blast, Powdery Mildew..."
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

            <div>
              <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-ink-soft">Common Indian Crop Issues:</p>
              <div className="flex flex-wrap gap-2">
                {[
                  'Tomato Early Blight', 'Potato Late Blight', 'Cotton Bollworm',
                  'Wheat Rust', 'Rice Blast', 'Grapes Powdery Mildew', 'Banana Sigatoka',
                  'Soybean Mosaic', 'Sugarcane Red Rot', 'Onion Purple Blotch',
                ].map((name) => (
                  <button
                    key={name}
                    type="button"
                    onClick={() => setSearchQuery(name)}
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

      {/* TAB 4: CROP HEALTH HISTORY */}
      {activeTab === 'history' && (
        <GlassCard className="p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--app-border)] pb-4">
            <div>
              <h3 className="font-display text-base font-bold text-ink">Crop Health Diagnosis History</h3>
              <p className="text-xs text-ink-soft">Private records isolated to your farmer account, linked to crops and plots.</p>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={historyFilterCrop}
                onChange={(e) => setHistoryFilterCrop(e.target.value)}
                placeholder="Filter by crop…"
                className="rounded-xl border border-[var(--app-border)] bg-white px-3 py-1.5 text-xs text-ink focus:border-emerald focus:outline-none"
              />
              <button
                type="button"
                onClick={loadFarmAndHistory}
                className="rounded-xl border border-[var(--app-border)] px-3 py-1.5 text-xs font-semibold text-ink hover:border-emerald"
              >
                Refresh
              </button>
            </div>
          </div>

          {isDailyUse ? (
            <div className="mt-4 rounded-xl border border-amber-500/30 bg-amber-500/10 p-6 text-center text-sm text-ink space-y-3">
              <p>Private crop diagnosis history and stored field photos are only accessible in My Farm mode.</p>
              <button
                type="button"
                onClick={() => setAppMode(APP_MODES.MY_FARM)}
                className="rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white"
              >
                Switch to My Farm Mode
              </button>
            </div>
          ) : !user ? (
            <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-sm text-ink-soft">
              Sign in with your farmer account to save private crop images and track diagnosis history across plots.
            </div>
          ) : loadingHistory ? (
            <div className="py-8"><PageLoader label="Loading your crop health records…" /></div>
          ) : filteredHistory.length === 0 ? (
            <div className="mt-4 rounded-xl border border-dashed border-[var(--app-border)] p-6 text-center text-sm text-ink-soft">
              No crop health assessments saved yet. Scan a photo or describe symptoms to build your field health log.
            </div>
          ) : (
            <div className="mt-4 space-y-4">
              {filteredHistory.map((rec) => {
                const isEditing = editingNotesId === rec.id
                return (
                  <div key={rec.id} className="rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] p-4">
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="flex items-start gap-3">
                        {rec.image_id && <PrivateDiseaseThumbnail imageId={rec.image_id} alt={rec.crop || 'Crop photo'} />}
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-display text-sm font-bold text-ink">{rec.disease}</span>
                            <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                              rec.assessment_status === 'uncertain' || rec.status === 'uncertain'
                                ? 'bg-amber-100 text-amber-800'
                                : 'bg-emerald/15 text-agri'
                            }`}>
                              {rec.assessment_status === 'uncertain' ? 'Uncertain Screening' : 'Preliminary Assessment'}
                            </span>
                            {rec.problem_category_label && (
                              <span className="rounded-full border border-[var(--app-border)] bg-[var(--app-bg)] px-2 py-0.5 text-[10px] font-semibold text-ink-soft">
                                {rec.problem_category_label}
                              </span>
                            )}
                            {rec.follow_up_status && (
                              <span className="rounded-full bg-sky-500/10 px-2 py-0.5 text-[10px] font-bold uppercase text-sky-700 dark:text-sky-300">
                                {rec.follow_up_status.replace(/_/g, ' ')}
                              </span>
                            )}
                          </div>
                          <p className="mt-0.5 text-xs text-ink-soft">
                            Crop: <strong className="text-ink">{rec.crop || 'Not specified'}</strong>
                            {rec.plot_name && <> · <MapPin className="inline h-3 w-3" /> {rec.plot_name}</>}
                            {rec.confidence != null && <> · Confidence: <strong>{rec.confidence}%</strong></>}
                            {rec.diagnosis_date && <> · {rec.diagnosis_date.slice(0, 10)}</>}
                          </p>
                          {rec.explanation && (
                            <p className="mt-2 text-xs leading-relaxed text-ink-soft">{rec.explanation}</p>
                          )}
                        </div>
                      </div>

                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => openInMainChat(rec)}
                          className="inline-flex items-center gap-1 rounded-xl bg-emerald/10 px-3 py-1.5 text-xs font-semibold text-agri hover:bg-emerald/20"
                        >
                          <MessageCircle className="h-3.5 w-3.5" /> Follow up in AI Chat
                        </button>
                        {rec.allocation_id && !rec.seasonal_task_id && (
                          <button
                            type="button"
                            disabled={creatingTaskId === rec.id}
                            onClick={() => handleScheduleFollowupTask(rec.id)}
                            className="inline-flex items-center gap-1 rounded-xl border border-emerald/35 bg-emerald/10 px-3 py-1.5 text-xs font-semibold text-agri hover:bg-emerald/20 disabled:opacity-50"
                          >
                            <CalendarPlus className="h-3.5 w-3.5" /> {creatingTaskId === rec.id ? 'Scheduling…' : 'Schedule Follow-up Task'}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            setEditingNotesId(isEditing ? null : rec.id)
                            setNotesDraft(rec.follow_up_notes || '')
                            setStatusDraft(rec.follow_up_status || 'monitoring')
                          }}
                          className="rounded-xl border border-[var(--app-border)] px-3 py-1.5 text-xs font-semibold text-ink"
                        >
                          {isEditing ? 'Cancel' : (rec.follow_up_notes ? 'Edit Notes / Status' : 'Add Follow-up Notes')}
                        </button>
                      </div>
                    </div>

                    {rec.follow_up_notes && !isEditing && (
                      <div className="mt-3 rounded-xl bg-[var(--app-bg)] px-3 py-2 text-xs text-ink">
                        <strong className="text-ink-soft">Field Follow-up Note:</strong> {rec.follow_up_notes}
                      </div>
                    )}

                    {isEditing && (
                      <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                        <select
                          value={statusDraft}
                          onChange={(e) => setStatusDraft(e.target.value)}
                          className="rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-xs font-semibold text-ink focus:border-emerald focus:outline-none"
                        >
                          {FOLLOW_UP_STATUS_OPTIONS.map((opt) => (
                            <option key={opt.id} value={opt.id}>{opt.label}</option>
                          ))}
                        </select>
                        <input
                          type="text"
                          value={notesDraft}
                          onChange={(e) => setNotesDraft(e.target.value)}
                          placeholder="Add KVK confirmation, field spray date, or recovery observations…"
                          className="flex-1 rounded-xl border border-[var(--app-border)] bg-white px-3 py-2 text-xs text-ink focus:border-emerald focus:outline-none"
                        />
                        <button
                          type="button"
                          disabled={savingNotes}
                          onClick={() => handleSaveFollowUpNotes(rec.id)}
                          className="inline-flex items-center justify-center gap-1 rounded-xl bg-gradient-to-r from-emerald to-forest px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
                        >
                          <Save className="h-3.5 w-3.5" /> Save Note
                        </button>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </GlassCard>
      )}

      {/* LOADING STATE */}
      {loading && (
        <div className="mt-6">
          {activeTab === 'photo' && preview ? (
            <GlassCard className="flex flex-col gap-5 p-5 sm:flex-row sm:items-center">
              <div className="relative h-40 w-40 shrink-0 self-center overflow-hidden rounded-2xl bg-[var(--app-bg)] sm:self-auto">
                <img src={preview} alt="Image being analyzed" className="h-full w-full object-cover" />
              </div>
              <div className="min-w-0 flex-1">
                <p className="font-display text-lg font-bold text-ink">Examining your crop image</p>
                <AnimatePresence mode="wait">
                  <motion.p key={scanStep} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }} className="mt-2 text-sm text-ink-soft" role="status">
                    {scanSteps[scanStep]}
                  </motion.p>
                </AnimatePresence>
                <div className="mt-4 flex flex-wrap gap-2">
                  {scanSteps.map((step, index) => (
                    <span key={step} className={`rounded-full px-2.5 py-1 text-[10px] font-semibold ${index <= scanStep ? 'bg-emerald/10 text-agri' : 'bg-[var(--app-bg)] text-ink-soft'}`}>
                      {index < scanStep ? '✓ ' : ''}{step.replace('…', '')}
                    </span>
                  ))}
                </div>
              </div>
            </GlassCard>
          ) : <PageLoader label={loaderLabel || 'Analyzing crop health assessment…'} />}
        </div>
      )}

      {/* RESULTS DISPLAY */}
      {result && !loading && activeTab !== 'history' && (
        <AnimatePresence mode="wait">
          {result.found === false && (
            <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="mt-6 space-y-4">
              <div className="rounded-2xl border border-amber-300 bg-amber-50 p-6 shadow-sm">
                <div className="flex items-start gap-4">
                  <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-amber-100 text-amber-600">
                    <ShieldAlert className="h-7 w-7" />
                  </span>
                  <div className="space-y-3">
                    <div>
                      <h3 className="font-display text-lg font-bold text-amber-900">
                        {result.message || 'Image or symptoms insufficient for reliable identification'}
                      </h3>
                      <p className="mt-1 text-sm leading-relaxed text-amber-800">
                        {result.explanation || 'Visible cues are unclear or overlap across disease, pest damage, nutrient deficiency, or environmental stress.'}
                      </p>
                      {result.detectedVia && (
                        <p className="mt-1 text-xs font-medium text-amber-900/80">Assessed via: {result.detectedVia}</p>
                      )}
                    </div>

                    {Array.isArray(result.alternative_causes || result.suggestions) && (result.alternative_causes || result.suggestions).length > 0 && (
                      <div className="rounded-xl bg-white/80 p-4">
                        <p className="mb-1.5 text-xs font-bold uppercase tracking-wider text-amber-900">Alternative Possible Causes to Check</p>
                        <ul className="space-y-1 text-xs text-amber-900">
                          {(result.alternative_causes || result.suggestions).map((alt, i) => (
                            <li key={i}>• {alt}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <div className="rounded-xl bg-white/70 p-4">
                      <p className="mb-2 text-xs font-bold uppercase tracking-wider text-amber-900">Recommended Next Steps:</p>
                      <ul className="space-y-1.5 text-xs text-amber-900">
                        {(result.guidance || [
                          'Take a sharp close-up photo in bright daylight showing both leaf faces.',
                          'Try describing symptoms in your own words.',
                          'Confirm with your local Krishi Vigyan Kendra (KVK) before spraying.',
                        ]).map((tip, idx) => (
                          <li key={idx} className="flex items-start gap-2">
                            <span className="font-bold">•</span>
                            <span>{tip}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <div className="flex flex-wrap gap-3 pt-1">
                      <button
                        type="button"
                        onClick={() => { setActiveTab('symptoms'); setResult(null) }}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-amber-700"
                      >
                        <FileText className="h-3.5 w-3.5" /> Describe Symptoms
                      </button>
                      <button
                        type="button"
                        onClick={() => { setActiveTab('photo'); setResult(null) }}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-amber-300 bg-white px-4 py-2 text-xs font-bold text-amber-900 hover:bg-amber-100"
                      >
                        <RefreshCw className="h-3.5 w-3.5" /> Upload Clearer Photo
                      </button>
                      <button
                        type="button"
                        onClick={() => openInMainChat(result)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-emerald/30 bg-white px-4 py-2 text-xs font-bold text-agri hover:bg-emerald/10"
                      >
                        <MessageCircle className="h-3.5 w-3.5" /> Ask AI Chat
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </motion.div>
          )}

          {result.found === true && (
            <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="mt-6 space-y-6">
              {/* Preliminary Assessment Safety Disclaimer */}
              <div className="flex items-start gap-2 rounded-2xl bg-wheat/12 px-4 py-3 text-xs font-medium text-ink">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <span>
                  {result.safety_disclaimer || 'AI disease screening is a preliminary assessment, not a confirmed diagnosis.'}{' '}
                  {!photoCrop && activeTab === 'photo' && 'Crop was inferred from the image — verify the exact crop before taking action.'}
                </span>
              </div>

              {/* Assessment Summary Card */}
              <GlassCard className="p-6">
                <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--app-border)] pb-4">
                  <div className="flex items-center gap-3">
                    <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest shadow-glow">
                      <Bug className="h-6 w-6 text-white" />
                    </span>
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-display text-xl font-bold text-ink">{result.disease}</p>
                        <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-bold uppercase text-amber-800">
                          {result.assessment_status === 'catalog_reference' ? 'Catalog Reference' : 'Possible Assessment'}
                        </span>
                        {result.problem_category_label && (
                          <span className="rounded-full border border-[var(--app-border)] bg-[var(--app-bg)] px-2.5 py-0.5 text-[10px] font-bold uppercase text-ink-soft">
                            {result.problem_category_label}
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 text-xs text-ink-soft">
                        Crop: <strong className="text-agri">{result.crop}</strong>
                        {result.variety && <> · Variety: <strong className="text-ink">{result.variety}</strong></>}
                        {result.growth_stage && <> · Stage: <strong className="text-ink">{result.growth_stage}</strong></>}
                        {result.plot_name && <> · Plot: <strong className="text-ink">{result.plot_name}</strong></>}
                        {result.affected_area && <> · Affected area: <strong className="text-ink">{result.affected_area}</strong></>}
                        {result.confidence != null
                          ? <> · Model estimate: <strong className="text-emerald">{result.confidence}%</strong></>
                          : <> · {result.confidence_note || 'No AI confidence assigned'}</>}
                        {result.detectedVia && ` · ${result.detectedVia}`}
                      </p>
                    </div>
                  </div>
                  {result.severity && (
                    <span className="rounded-xl bg-amber-100 px-3 py-1.5 text-xs font-bold text-amber-800">
                      {result.severity}
                    </span>
                  )}
                </div>

                {result.explanation && (
                  <p className="mt-4 rounded-xl bg-[var(--app-bg)] p-3 text-sm leading-relaxed text-ink">{result.explanation}</p>
                )}

                <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-2">
                  <div>
                    <p className="mb-2 text-xs font-bold uppercase tracking-wide text-ink-soft">
                      Visible Symptoms &amp; Signs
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

                  <div>
                    <p className="mb-2 text-xs font-bold uppercase tracking-wide text-ink-soft">
                      Alternative Possible Causes (Differential)
                    </p>
                    <ul className="space-y-1.5">
                      {(result.alternative_causes || result.alternatives || []).map((alt, idx) => (
                        <li key={idx} className="flex items-start gap-2 text-xs text-ink-soft">
                          <span className="font-bold text-agri">•</span>
                          <span>{alt}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              </GlassCard>

              {/* Causes, Spread Conditions & Expert Consultation */}
              {(result.possible_causes?.length > 0 || result.spread_conditions?.length > 0) && (
                <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                  <GlassCard className="p-6">
                    <h4 className="font-display text-base font-bold text-ink">Possible Causes &amp; Spread Conditions</h4>
                    {result.possible_causes?.length > 0 && (
                      <div className="mt-3">
                        <p className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">Possible Causes</p>
                        <ul className="mt-1.5 space-y-1 text-xs text-ink">
                          {result.possible_causes.map((c, i) => <li key={i}>• {c}</li>)}
                        </ul>
                      </div>
                    )}
                    {result.spread_conditions?.length > 0 && (
                      <div className="mt-3">
                        <p className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">Conditions Encouraging Spread</p>
                        <ul className="mt-1.5 space-y-1 text-xs text-ink">
                          {result.spread_conditions.map((c, i) => <li key={i}>• {c}</li>)}
                        </ul>
                      </div>
                    )}
                  </GlassCard>

                  <GlassCard className="p-6">
                    <h4 className="font-display text-base font-bold text-ink">When to Consult an Agricultural Expert</h4>
                    <ul className="mt-3 space-y-2 text-xs leading-relaxed text-ink">
                      {(result.when_to_consult_expert || []).map((item, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                    {result.provenance?.reference_name && (
                      <div className="mt-4 flex items-start gap-2 rounded-xl bg-[var(--app-bg)] p-3 text-xs text-ink-soft">
                        <BookOpen className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />
                        <div>
                          <strong className="text-ink">Reference Source:</strong> {result.provenance.reference_name}
                        </div>
                      </div>
                    )}
                  </GlassCard>
                </div>
              )}

              {/* Verified Chemical & Organic Reference Cards */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <GlassCard className="p-6">
                  <div className="mb-3 flex items-center gap-2">
                    <Pill className="h-5 w-5 text-agri" />
                    <h4 className="font-display text-base font-bold text-ink">Verified Catalog Chemical Guidance</h4>
                  </div>
                  <div className="rounded-xl border border-emerald/20 bg-emerald/5 p-4 text-sm leading-relaxed text-ink">
                    <strong className="mb-1 block text-xs uppercase tracking-wider text-agri">Catalog Reference:</strong>
                    {result.treatment?.chemical || 'No crop-specific medicine is listed. Confirm the diagnosis with your local KVK before choosing a product.'}
                  </div>
                  <p className="mt-3 text-xs italic text-ink-soft">
                    ⚠️ {result.treatment?.safety_note || 'Wear PPE, follow the registered label dose, and adhere to the Pre-Harvest Interval (PHI).'}
                  </p>
                </GlassCard>

                <GlassCard className="p-6">
                  <div className="mb-3 flex items-center gap-2">
                    <Leaf className="h-5 w-5 text-agri" />
                    <h4 className="font-display text-base font-bold text-ink">Safe Management &amp; Organic Options</h4>
                  </div>
                  <div className="rounded-xl border border-lime/20 bg-lime/5 p-4 text-sm leading-relaxed text-ink">
                    <strong className="mb-1 block text-xs uppercase tracking-wider text-lime">Cultural &amp; Biological Care:</strong>
                    {result.treatment?.organic || 'No crop-specific organic treatment is listed. Use sanitation and field monitoring while seeking local advice.'}
                  </div>
                  {result.safe_management?.length > 0 && (
                    <ul className="mt-3 space-y-1 text-xs text-ink-soft">
                      {result.safe_management.map((step, i) => <li key={i}>• {step}</li>)}
                    </ul>
                  )}
                </GlassCard>
              </div>

              {/* Prevention Practices */}
              {result.treatment?.prevention && result.treatment.prevention.length > 0 && (
                <GlassCard className="p-6">
                  <div className="mb-3 flex items-center gap-2">
                    <ShieldCheck className="h-5 w-5 text-agri" />
                    <h4 className="font-display text-base font-bold text-ink">Prevention Practices</h4>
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

              {/* Recommended Videos */}
              {result.videos && result.videos.length > 0 && (
                <div>
                  <div className="mb-3.5 flex items-center gap-2">
                    <Play className="h-5 w-5 text-[var(--app-danger)]" />
                    <h4 className="font-display text-base font-bold text-ink">
                      Recommended Video Tutorials &amp; Reels (YouTube · Instagram · Facebook)
                    </h4>
                  </div>
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                    {result.videos.map((v, idx) => (
                      <GlassCard key={idx} className="flex flex-col justify-between overflow-hidden p-0 shadow-sm transition hover:shadow-card">
                        <div className={`p-4 text-white ${
                          v.platform === 'youtube'
                            ? 'bg-gradient-to-r from-red-600 to-red-700'
                            : v.platform === 'instagram'
                              ? 'bg-gradient-to-r from-pink-600 via-purple-600 to-indigo-600'
                              : 'bg-gradient-to-r from-blue-600 to-blue-700'
                        }`}>
                          <div className="flex items-center justify-between">
                            <span className="flex items-center gap-1.5 rounded-full bg-black/20 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider backdrop-blur-sm">
                              {v.platform === 'youtube' && <YoutubeIcon className="h-3 w-3" />}
                              {v.platform === 'instagram' && <InstagramIcon className="h-3 w-3" />}
                              {v.platform === 'facebook' && <FacebookIcon className="h-3 w-3" />}
                              {v.badge}
                            </span>
                            <span className="text-[11px] font-medium opacity-90">{v.duration}</span>
                          </div>
                          <p className="mt-3 line-clamp-2 font-display text-sm font-bold text-white">{v.title}</p>
                        </div>
                        <div className="p-4">
                          <p className="text-xs text-ink-soft">Source: <strong className="text-ink">{v.channel}</strong></p>
                          <a
                            href={v.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className={`mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl py-2.5 text-xs font-bold text-white shadow-sm transition hover:brightness-110 ${
                              v.platform === 'youtube' ? 'bg-red-600' : v.platform === 'instagram' ? 'bg-gradient-to-r from-purple-600 to-pink-600' : 'bg-blue-600'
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

      {result && !loading && activeTab !== 'history' && (
        <UnifiedDiseaseFollowUp result={result} user={user} onOpenMainChat={openInMainChat} />
      )}
    </div>
  )
}
