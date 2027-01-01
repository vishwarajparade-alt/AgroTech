import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import {
  AlertCircle,
  BookOpen,
  Bot,
  Bug,
  Camera,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  Languages,
  MapPin,
  MessageSquare,
  Mic,
  MicOff,
  PanelLeftClose,
  PanelLeftOpen,
  Paperclip,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Scale,
  Search,
  Send,
  Sparkles,
  Sprout,
  Square,
  SquarePen,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  User,
  X,
} from 'lucide-react'
import {
  clearAllConversations,
  createFarmKnowledgeEntry,
  deleteConversation,
  deleteFarmKnowledgeEntry,
  executeConfirmedChatAction,
  extractChatErrorMessage,
  getChatEngineStatus,
  getConversation,
  getFarmContextPreview,
  getFarmKnowledge,
  getMySharedSubmissions,
  getVoiceStatus,
  listConversations,
  renameConversation,
  sendMessageStream,
  submitMessageFeedback,
  submitSharedKnowledgeCandidate,
  transcribeVoice,
  updateFarmKnowledgeEntry,
  uploadChatAttachment,
} from '../../services/chatService.js'
import { analyzeLeafImage, getDiseaseHistory } from '../../services/diseaseService.js'
import { getFarmDashboardSummary } from '../../services/farmerService.js'
import ComparisonCard, { FormattedMessageContent } from './ComparisonCard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { APP_MODES, useAppMode } from '../../context/AppModeContext.jsx'

const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
const ALLOWED_IMAGE_EXT = /\.(jpe?g|png|webp|gif)$/i
const ALLOWED_DOC_EXT = /\.(pdf|txt|csv|md|markdown|json|log)$/i

const LANGUAGE_OPTIONS = [
  { value: 'auto', label: 'Auto (Detect)' },
  { value: 'English', label: 'English' },
  { value: 'Hindi', label: 'Hindi (हिन्दी)' },
  { value: 'Marathi', label: 'Marathi (मराठी)' },
  { value: 'Gujarati', label: 'Gujarati (ગુજરાતી)' },
  { value: 'Punjabi', label: 'Punjabi (ਪੰਜਾਬੀ)' },
  { value: 'Tamil', label: 'Tamil (தமிழ்)' },
  { value: 'Telugu', label: 'Telugu (తెలుగు)' },
]

const UI_COPY = {
  English: {
    brandSub: 'Smart AI Farming Assistant',
    newChat: 'New Chat',
    historyTitle: 'Chat History',
    searchPlaceholder: 'Search conversations…',
    noHistory: 'No saved conversations yet. Start asking below!',
    clearAll: 'Clear history',
    confirmClear: 'Confirm clear all?',
    welcomeTitle: 'How can I help your farm today?',
    welcomeSub:
      'Ask anything about crops, soil, fertilizers, irrigation, weather, market prices, government schemes, or general farming.',
    inputPlaceholder: 'AgroTech Guide',
    thinking: (label) => `AgroTech Guide (${label || 'Cloud AI'}) is thinking…`,
    copy: 'Copy',
    copied: 'Copied',
    regenerate: 'Regenerate',
    helpful: 'Helpful',
    unhelpful: 'Unhelpful',
    stop: 'Stop generating',
    noProviderTitle: 'AI Provider Not Configured',
    noProviderHint:
      'Start local Ollama (OLLAMA_ENABLED=true) or set GEMINI_API_KEY, OPENAI_API_KEY, or HF_TOKEN in the backend environment.',
    prompts: [
      { title: 'Compare Fertilizers', text: 'Compare Urea vs DAP vs NPK 19:19:19 for wheat with soil tips', icon: Scale },
      { title: 'Onion Market Price', text: 'What is the current onion market price and selling strategy?', icon: MapPin },
      { title: 'Drip vs Sprinkler', text: 'Compare Drip irrigation vs Sprinkler irrigation cost and water savings', icon: Sprout },
      { title: 'Tomato Leaf Curl', text: 'How do I identify and prevent tomato leaf curl virus cleanly?', icon: Sparkles },
    ],
  },
  Hindi: {
    brandSub: 'स्मार्ट AI कृषि सहायक',
    newChat: 'नई चैट',
    historyTitle: 'चैट इतिहास',
    searchPlaceholder: 'बातचीत खोजें…',
    noHistory: 'अभी कोई सहेजी गई चैट नहीं है। नीचे पूछकर शुरुआत करें!',
    clearAll: 'इतिहास साफ करें',
    confirmClear: 'सभी हटाने की पुष्टि करें?',
    welcomeTitle: 'आज मैं आपकी खेती में क्या मदद कर सकता हूँ?',
    welcomeSub: 'फसल, मिट्टी, खाद, सिंचाई, मौसम, मंडी भाव, सरकारी योजनाएं या कोई भी सवाल पूछें।',
    inputPlaceholder: 'AgroTech Guide',
    thinking: (label) => `AgroTech Guide (${label || 'Cloud AI'}) सोच रहा है…`,
    copy: 'कॉपी',
    copied: 'कॉपी हुआ',
    regenerate: 'फिर से बनाएं',
    helpful: 'उपयोगी',
    unhelpful: 'अनुपयोगी',
    stop: 'रोकें',
    noProviderTitle: 'AI प्रोवाइडर कॉन्फ़िगर नहीं है',
    noProviderHint: 'लोकल Ollama (OLLAMA_ENABLED=true) चलाएं या बैकएंड में GEMINI_API_KEY, OPENAI_API_KEY या HF_TOKEN सेट करें।',
    prompts: [
      { title: 'खाद की तुलना', text: 'गेहूं के लिए यूरिया बनाम डीएपी बनाम एनपीके की तुलना करें', icon: Scale },
      { title: 'प्याज मंडी भाव', text: 'प्याज का वर्तमान बाजार भाव और बिक्री रणनीति क्या है?', icon: MapPin },
      { title: 'सिंचाई तुलना', text: 'टपक सिंचाई बनाम फव्वारा सिंचाई की लागत और पानी बचत बताएं', icon: Sprout },
      { title: 'पत्ती मोड़ रोग', text: 'टमाटर में पत्ती मोड़ वायरस की पहचान और रोकथाम कैसे करें?', icon: Sparkles },
    ],
  },
  Marathi: {
    brandSub: 'स्मार्ट AI कृषी सहाय्यक',
    newChat: 'नवीन चॅट',
    historyTitle: 'चॅट इतिहास',
    searchPlaceholder: 'संवाद शोधा…',
    noHistory: 'अजून कोणतीही जतन केलेली चॅट नाही. खाली प्रश्न विचारून सुरुवात करा!',
    clearAll: 'इतिहास पुसा',
    confirmClear: 'सर्व पुसण्याची खात्री करा?',
    welcomeTitle: 'आज मी तुमच्या शेतीसाठी कशी मदत करू शकतो?',
    welcomeSub: 'पीक, जमीन, खत, सिंचन, हवामान, बाजारभाव, सरकारी योजना किंवा कोणताही प्रश्न विचारा.',
    inputPlaceholder: 'AgroTech Guide',
    thinking: (label) => `AgroTech Guide (${label || 'Cloud AI'}) विचार करत आहे…`,
    copy: 'कॉपी',
    copied: 'कॉपी केले',
    regenerate: 'पुन्हा उत्तर द्या',
    helpful: 'उपयुक्त',
    unhelpful: 'असंबद्ध',
    stop: 'थांबवा',
    noProviderTitle: 'AI प्रोव्हायडर सेट केलेला नाही',
    noProviderHint: 'स्थानिक Ollama (OLLAMA_ENABLED=true) सुरू करा किंवा बॅकएंडमध्ये GEMINI_API_KEY, OPENAI_API_KEY किंवा HF_TOKEN सेट करा.',
    prompts: [
      { title: 'खत तुलना', text: 'गहू पिकासाठी युरिया विरुद्ध डीएपी विरुद्ध एनपीके तुलना करा', icon: Scale },
      { title: 'कांदा बाजारभाव', text: 'कांद्याचा आजचा बाजारभाव आणि विक्री सल्ला काय आहे?', icon: MapPin },
      { title: 'सिंचन पद्धत', text: 'ठिबक सिंचन विरुद्ध तुषार सिंचन खर्च आणि पाणी बचत सांगा', icon: Sprout },
      { title: 'पर्णगुच्छ रोग', text: 'टोमॅटोवरील पर्णगुच्छ रोगाची लक्षणे आणि नियंत्रण उपाय सांगा', icon: Sparkles },
    ],
  },
}

function groupConversationsByDate(items) {
  const now = new Date()
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000
  const startYesterday = startToday - 86400
  const startWeek = startToday - 7 * 86400

  const groups = {
    Today: [],
    Yesterday: [],
    'Previous 7 Days': [],
    Older: [],
  }
  for (const item of items) {
    const ts = Number(item.updated_at || item.created_at || 0)
    if (ts >= startToday) groups.Today.push(item)
    else if (ts >= startYesterday) groups.Yesterday.push(item)
    else if (ts >= startWeek) groups['Previous 7 Days'].push(item)
    else groups.Older.push(item)
  }
  return Object.entries(groups).filter(([, list]) => list.length > 0)
}

function formatFileSize(bytes) {
  if (!bytes) return '0 KB'
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function ThinkingIndicator({ modelLabel, copy }) {
  return (
    <div className="flex items-start gap-3">
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest text-white shadow-sm">
        <Bot className="h-4 w-4" />
      </span>
      <div className="inline-flex items-center gap-2.5 rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] px-4 py-3 shadow-xs">
        <div className="flex items-center gap-1">
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className="h-2 w-2 animate-bounce rounded-full bg-agri"
              style={{ animationDelay: `${i * 0.14}s` }}
            />
          ))}
        </div>
        <span className="text-xs font-medium text-ink-soft">{copy.thinking(modelLabel)}</span>
      </div>
    </div>
  )
}

function MessageRow({
  msg,
  isLatest,
  canRegenerate,
  copy,
  onCopy,
  onRegenerate,
  onFeedback,
  onSuggestionClick,
  onConfirmAction,
  actionLoadingId,
}) {
  const isUser = msg.role === 'user'
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    await onCopy(msg.content)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className={`group flex w-full gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}>
      {!isUser && (
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald to-forest text-white shadow-xs">
          <Bot className="h-4 w-4" />
        </span>
      )}

      <div className={`flex min-w-0 flex-col ${isUser ? 'max-w-[85%] sm:max-w-[75%] items-end' : 'w-full max-w-[92%] sm:max-w-[88%] items-start'}`}>
        <div
          className={`w-full rounded-2xl px-4 py-3 text-sm leading-relaxed ${
            isUser
              ? 'bg-[#1B1840] text-white shadow-sm dark:bg-[#2E2A6B]'
              : msg.isError
              ? 'border border-danger/35 bg-danger/10 text-ink'
              : 'border border-[var(--app-border)] bg-[var(--app-surface)] text-ink shadow-xs'
          }`}
        >
          {/* Attachment badges / image previews on user message */}
          {Array.isArray(msg.attachments) && msg.attachments.length > 0 && (
            <div className="mb-2.5 flex flex-wrap gap-2">
              {msg.attachments.map((att, idx) =>
                att.kind === 'image' && (att.previewUrl || att.base64) ? (
                  <img
                    key={att.id || idx}
                    src={att.previewUrl || `data:${att.mime_type || 'image/jpeg'};base64,${att.base64}`}
                    alt={att.filename}
                    className="max-h-48 w-auto rounded-xl border border-white/20 object-cover"
                  />
                ) : (
                  <span
                    key={att.id || idx}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium ${
                      isUser ? 'bg-white/15 text-white' : 'bg-[var(--app-bg)] text-ink border border-[var(--app-border)]'
                    }`}
                  >
                    <FileText className="h-3.5 w-3.5" />
                    <span className="max-w-[180px] truncate">{att.filename}</span>
                  </span>
                )
              )}
            </div>
          )}

          {msg.isError ? (
            <div className="flex items-start gap-2.5">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
              <div className="space-y-1">
                <p className="font-semibold text-danger">
                  {msg.errorCode === 'NO_AI_PROVIDER' ? copy.noProviderTitle : 'AI Response Unavailable'}
                </p>
                <p className="text-xs leading-relaxed text-ink">{msg.content}</p>
              </div>
            </div>
          ) : !isUser && msg.comparison ? (
            <div className="space-y-4">
              {msg.content && <FormattedMessageContent text={msg.content} />}
              <ComparisonCard comparison={msg.comparison} onFollowUp={onSuggestionClick} />
            </div>
          ) : (
            <FormattedMessageContent text={msg.content} isUser={isUser} />
          )}

          {/* Legitimate Internet Image Suggestions (only rendered when returned by backend) */}
          {!isUser && Array.isArray(msg.images) && msg.images.length > 0 && (
            <div className="mt-4 border-t border-[var(--app-border)] pt-3">
              <p className="mb-2 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                <ImageIcon className="h-3.5 w-3.5 text-agri" /> Visual Reference Images
              </p>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                {msg.images.map((img, i) => (
                  <a
                    key={`${img.url}-${i}`}
                    href={img.source_url || img.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="group/img overflow-hidden rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] transition-colors hover:border-agri"
                  >
                    <div className="aspect-video w-full overflow-hidden bg-black/5">
                      <img
                        src={img.thumbnail_url || img.url}
                        alt={img.title || 'Agricultural reference'}
                        loading="lazy"
                        className="h-full w-full object-cover transition-transform duration-300 group-hover/img:scale-105"
                      />
                    </div>
                    <div className="flex items-center justify-between gap-1 px-2.5 py-1.5 text-[10px] text-ink-soft">
                      <span className="truncate font-medium text-ink">{img.title || 'Reference photo'}</span>
                      <span className="inline-flex shrink-0 items-center gap-0.5 text-agri">
                        {img.source_name || 'Source'} <ExternalLink className="h-2.5 w-2.5" />
                      </span>
                    </div>
                  </a>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Assistant meta + action bar */}
        {!isUser && !msg.isError && (
          <div className="mt-1.5 flex w-full flex-wrap items-center justify-between gap-2 px-1">
            <div className="flex flex-wrap items-center gap-1.5">
              {msg.model && (
                <span className="inline-flex items-center gap-1 rounded-md bg-emerald/10 px-2 py-0.5 text-[10px] font-semibold text-agri">
                  <Sparkles className="h-2.5 w-2.5" /> {msg.source ? `${msg.source} · ${msg.model}` : msg.model}
                </span>
              )}
              {msg.usedFallback && (
                <span
                  title={msg.fallbackReason || 'Primary AI provider was unavailable; switched safely before streaming started.'}
                  className="inline-flex items-center gap-1 rounded-md border border-amber-400/40 bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-300"
                >
                  Fallback{msg.primaryModel ? ` (primary: ${msg.primaryModel})` : ''}
                </span>
              )}
              {Array.isArray(msg.sources) &&
                msg.sources.slice(0, 3).map((src, i) => (
                  <span
                    key={i}
                    className="rounded-md border border-[var(--app-border)] bg-[var(--app-surface)] px-2 py-0.5 text-[10px] text-ink-soft"
                  >
                    {src}
                  </span>
                ))}
              {msg.farmContext?.used_knowledge_count > 0 && (
                <span className="rounded-md border border-emerald/25 bg-emerald/10 px-2 py-0.5 text-[10px] font-semibold text-agri">
                  Farm Knowledge ({msg.farmContext.used_knowledge_count})
                </span>
              )}
              {msg.farmContext?.memory_snippets_count > 0 && (
                <span className="rounded-md border border-[var(--app-border)] bg-[var(--app-bg)] px-2 py-0.5 text-[10px] text-ink-soft">
                  Prior Memory ({msg.farmContext.memory_snippets_count})
                </span>
              )}
            </div>

            {!msg.streaming && (
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={handleCopy}
                  title={copy.copy}
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-ink-soft hover:bg-[var(--app-surface)] hover:text-ink transition-colors"
                >
                  {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
                  <span>{copied ? copy.copied : copy.copy}</span>
                </button>
                {canRegenerate && (
                  <button
                    type="button"
                    onClick={onRegenerate}
                    title={copy.regenerate}
                    className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-ink-soft hover:bg-[var(--app-surface)] hover:text-ink transition-colors"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">{copy.regenerate}</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onFeedback(msg, msg.feedback === 'up' ? 'none' : 'up')}
                  title={copy.helpful}
                  aria-label={copy.helpful}
                  className={`rounded-lg p-1.5 transition-colors ${
                    msg.feedback === 'up'
                      ? 'bg-emerald/15 text-agri'
                      : 'text-ink-soft hover:bg-[var(--app-surface)] hover:text-ink'
                  }`}
                >
                  <ThumbsUp className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => onFeedback(msg, msg.feedback === 'down' ? 'none' : 'down')}
                  title={copy.unhelpful}
                  aria-label={copy.unhelpful}
                  className={`rounded-lg p-1.5 transition-colors ${
                    msg.feedback === 'down'
                      ? 'bg-danger/15 text-danger'
                      : 'text-ink-soft hover:bg-[var(--app-surface)] hover:text-ink'
                  }`}
                >
                  <ThumbsDown className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </div>
        )}

        {!isUser && !msg.streaming && !msg.isError && msg.farmContext?.missing_items?.length > 0 && (
          <div className="mt-2 rounded-xl border border-amber-500/25 bg-amber-500/8 px-3 py-2 text-[11px] text-ink-soft">
            <span className="font-bold text-amber-700 dark:text-amber-300">Unavailable / Missing Farm Data: </span>
            {msg.farmContext.missing_items.slice(0, 2).join(' · ')}
          </div>
        )}

        {!isUser && !msg.streaming && !msg.isError && msg.farmContext?.proposed_action && (
          <div className="mt-2 rounded-xl border border-emerald/30 bg-emerald/8 p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-bold text-agri">
                  {msg.farmContext.proposed_action.executed
                    ? 'Confirmed Action Completed'
                    : `Action Confirmation Required: ${msg.farmContext.proposed_action.title}`}
                </p>
                <p className="mt-0.5 text-[11px] text-ink-soft">
                  {msg.farmContext.proposed_action.executed
                    ? msg.farmContext.proposed_action.resultMessage
                    : msg.farmContext.proposed_action.description}
                </p>
              </div>
              {!msg.farmContext.proposed_action.executed && (
                <button
                  type="button"
                  disabled={actionLoadingId === msg.id}
                  onClick={() => onConfirmAction?.(msg, msg.farmContext.proposed_action)}
                  className="inline-flex items-center gap-1 rounded-lg bg-gradient-to-r from-forest to-emerald px-3 py-1.5 text-[11px] font-bold text-white shadow-xs disabled:opacity-60"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {actionLoadingId === msg.id ? 'Saving…' : 'Confirm & Execute'}
                </button>
              )}
            </div>
          </div>
        )}

        {!isUser && isLatest && !msg.streaming && !msg.isError && Array.isArray(msg.suggestions) && msg.suggestions.length > 0 && (
          <div className="mt-2.5 flex flex-wrap gap-1.5 px-1">
            {msg.suggestions.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => onSuggestionClick?.(s)}
                className="rounded-full border border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-1 text-[11px] font-medium text-ink-soft hover:border-agri hover:text-agri transition-colors"
              >
                + {s}
              </button>
            ))}
          </div>
        )}
      </div>

      {isUser && (
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#1B1840] text-white shadow-xs dark:bg-[#2E2A6B]">
          <User className="h-4 w-4" />
        </span>
      )}
    </div>
  )
}

function DropdownControl({ icon: Icon, label, value, displayText, options, onSelect }) {
  const [open, setOpen] = useState(false)
  const wrapRef = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const close = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        aria-haspopup="listbox"
        onClick={() => setOpen((o) => !o)}
        className="flex h-8 max-w-[160px] items-center gap-1.5 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-2.5 text-xs font-semibold text-ink hover:border-agri transition-colors sm:max-w-[215px]"
      >
        <Icon className="h-3.5 w-3.5 shrink-0 text-agri" />
        <span className="truncate whitespace-nowrap">{displayText}</span>
        <ChevronDown className={`h-3 w-3 shrink-0 text-ink-soft transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            role="listbox"
            aria-label={label}
            initial={{ opacity: 0, y: 6, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6, scale: 0.97 }}
            transition={{ duration: 0.14 }}
            className="absolute right-0 top-10 z-50 w-64 max-h-72 overflow-y-auto rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] p-1.5 shadow-pop"
          >
            {options.map((opt) => {
              const selected = opt.value === value
              return (
                <button
                  key={opt.value}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  disabled={opt.disabled}
                  onClick={() => {
                    if (opt.disabled) return
                    onSelect(opt.value)
                    setOpen(false)
                  }}
                  className={`flex w-full items-start justify-between gap-2 rounded-xl px-2.5 py-2 text-left text-xs transition-colors ${
                    opt.disabled
                      ? 'cursor-not-allowed opacity-55'
                      : selected
                      ? 'bg-emerald/12 font-semibold text-agri'
                      : 'text-ink hover:bg-[var(--app-bg)]'
                  }`}
                >
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{opt.label}</p>
                    {opt.sub && <p className="mt-0.5 text-[10px] text-ink-soft">{opt.sub}</p>}
                  </div>
                  {opt.badge ? (
                    <span
                      className={`shrink-0 rounded-full px-1.5 py-0.5 text-[9px] font-bold ${
                        opt.disabled
                          ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                          : 'bg-emerald/15 text-agri'
                      }`}
                    >
                      {opt.badge}
                    </span>
                  ) : selected ? (
                    <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-agri" />
                  ) : null}
                </button>
              )
            })}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}


const isModelSelectable = (m) => Boolean(m?.available || m?.on_demand)

export default function ChatPanel() {
  const { user } = useAuth()
  const { lang } = useLanguage()
  const { appMode, isDailyUse, setAppMode } = useAppMode()
  const location = useLocation()
  const activeLangKey = lang === 'mr' ? 'Marathi' : lang === 'hi' ? 'Hindi' : 'English'

  const [selectedLanguage, setSelectedLanguage] = useState(() => {
    try {
      const saved = localStorage.getItem('agrotech_chat_language')
      if (saved && LANGUAGE_OPTIONS.some((o) => o.value === saved)) return saved
    } catch { /* ignore */ }
    return activeLangKey
  })

  useEffect(() => {
    const matched = lang === 'mr' ? 'Marathi' : lang === 'hi' ? 'Hindi' : 'English'
    setSelectedLanguage((prev) => (prev === 'auto' ? 'auto' : matched))
  }, [lang])

  const uiLangKey = UI_COPY[selectedLanguage] ? selectedLanguage : activeLangKey
  const copy = UI_COPY[uiLangKey] || UI_COPY.English

  // Sidebar & Conversation History State
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1024 : true
  )
  const [conversations, setConversations] = useState([])
  const [activeConvId, setActiveConvId] = useState(null)
  const [historySearch, setHistorySearch] = useState('')
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [editingConvId, setEditingConvId] = useState(null)
  const [editingTitle, setEditingTitle] = useState('')
  const [confirmClearAll, setConfirmClearAll] = useState(false)

  // Chat & Streaming State
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [thinking, setThinking] = useState(false)
  const [streaming, setStreaming] = useState(false)
  const [engineStatus, setEngineStatus] = useState(null)
  const [selectedModel, setSelectedModel] = useState('')
  const [checkingEngine, setCheckingEngine] = useState(false)

  // Session 6 + Session 9 Farm Plots, Allocations, Health & Persistent Knowledge State
  const [farmPlots, setFarmPlots] = useState([])
  const [farmAllocations, setFarmAllocations] = useState([])
  const [diseaseHistory, setDiseaseHistory] = useState([])
  const [activeAllocationId, setActiveAllocationId] = useState('')
  const [activePlotId, setActivePlotId] = useState('')
  const [activeDiseaseRecordId, setActiveDiseaseRecordId] = useState('')
  const [activeHealthContext, setActiveHealthContext] = useState(null)
  const [screeningImage, setScreeningImage] = useState(false)

  // Session 9 Farm Knowledge & Context Drawer State
  const [knowledgeDrawerOpen, setKnowledgeDrawerOpen] = useState(false)
  const [farmKnowledge, setFarmKnowledge] = useState([])
  const [knowledgePreview, setKnowledgePreview] = useState(null)
  const [knowledgeSaving, setKnowledgeSaving] = useState(false)
  const [knowledgeMsg, setKnowledgeMsg] = useState('')
  const [fkCategory, setFkCategory] = useState('preferred_crop')
  const [fkTitle, setFkTitle] = useState('')
  const [fkValue, setFkValue] = useState('')
  const [fkCropName, setFkCropName] = useState('')
  const [editingFkId, setEditingFkId] = useState(null)
  const [actionLoadingId, setActionLoadingId] = useState(null)
  const [sharedSubmissions, setSharedSubmissions] = useState([])
  const [shareToCommunity, setShareToCommunity] = useState(false)

  // ChatGPT-style "+" attachment popup state
  const [plusOpen, setPlusOpen] = useState(false)
  const [pendingAttachments, setPendingAttachments] = useState([])
  const [uploadingAttachment, setUploadingAttachment] = useState(false)
  const [attachmentError, setAttachmentError] = useState('')

  // Voice recording state
  const [isListening, setIsListening] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [recordSeconds, setRecordSeconds] = useState(0)
  const [voiceNotice, setVoiceNotice] = useState('')

  const abortControllerRef = useRef(null)
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)
  const plusMenuRef = useRef(null)
  const imageInputRef = useRef(null)
  const docInputRef = useRef(null)
  const cameraInputRef = useRef(null)
  const anyFileInputRef = useRef(null)
  const recorderRef = useRef(null)
  const micStreamRef = useRef(null)

  useEffect(() => {
    try {
      localStorage.setItem('agrotech_chat_language', selectedLanguage)
    } catch { /* ignore */ }
  }, [selectedLanguage])

  // Close + popup when clicking outside
  useEffect(() => {
    if (!plusOpen) return undefined
    const handleOutside = (e) => {
      if (plusMenuRef.current && !plusMenuRef.current.contains(e.target)) {
        setPlusOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [plusOpen])

  const loadEngineStatus = useCallback(async () => {
    setCheckingEngine(true)
    try {
      const status = await getChatEngineStatus()
      setEngineStatus(status)
      setSelectedModel((prev) => {
        const selectable =
          status?.selectable_models ||
          (status?.models || []).filter(isModelSelectable)
        if (prev && selectable.some((m) => m.id === prev)) return prev
        if (status?.active_default_model && selectable.some((m) => m.id === status.active_default_model)) {
          return status.active_default_model
        }
        return selectable[0]?.id || ''
      })
    } finally {
      setCheckingEngine(false)
    }
  }, [])

  const refreshConversations = useCallback(async (q = '') => {
    setLoadingHistory(true)
    try {
      const list = await listConversations(q)
      setConversations(list)
    } catch {
      setConversations([])
    } finally {
      setLoadingHistory(false)
    }
  }, [])

  useEffect(() => {
    loadEngineStatus()
    getVoiceStatus().catch(() => {})
  }, [loadEngineStatus])

  // Reload isolated conversation list & optional crop health context when user auth or mode changes
  useEffect(() => {
    refreshConversations(historySearch)
    const hasToken = Boolean(typeof window !== 'undefined' && localStorage.getItem('agrotech_token'))
    if (!isDailyUse && (user || hasToken)) {
      getFarmDashboardSummary()
        .then((sum) => {
          setFarmPlots(Array.isArray(sum?.plots) ? sum.plots : [])
          setFarmAllocations(Array.isArray(sum?.allocations) ? sum.allocations : [])
        })
        .catch(() => {
          setFarmPlots([])
          setFarmAllocations([])
        })
      getDiseaseHistory({ limit: 10 })
        .then((res) => setDiseaseHistory(Array.isArray(res?.records) ? res.records : []))
        .catch(() => setDiseaseHistory([]))
      getFarmKnowledge()
        .then((res) => setFarmKnowledge(Array.isArray(res?.entries) ? res.entries : []))
        .catch(() => setFarmKnowledge([]))
    } else {
      setFarmPlots([])
      setFarmAllocations([])
      setDiseaseHistory([])
      setFarmKnowledge([])
    }
  }, [user, isDailyUse, historySearch, refreshConversations])

  // Apply crop health context handed off from DiseaseDetectionPage
  useEffect(() => {
    const st = location.state
    if (!st) return
    if (st.allocationId) setActiveAllocationId(st.allocationId)
    if (st.plotId) setActivePlotId(st.plotId)
    if (st.diseaseRecordId) setActiveDiseaseRecordId(st.diseaseRecordId)
    if (st.healthContext) setActiveHealthContext(st.healthContext)
    if (st.suggestedPrompt) setInput((prev) => prev || st.suggestedPrompt)
    if (st.conversationId) {
      getConversation(st.conversationId)
        .then((conv) => {
          setActiveConvId(conv.id)
          setMessages(Array.isArray(conv.messages) ? conv.messages : [])
        })
        .catch(() => {})
    }
  }, [location.state])

  useEffect(() => {
    if (messages.length > 0) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
    }
  }, [messages, thinking])

  const handleNewChat = () => {
    if (streaming && abortControllerRef.current) {
      abortControllerRef.current.abort()
    }
    setActiveConvId(null)
    setMessages([])
    setPendingAttachments([])
    setAttachmentError('')
    setInput('')
    if (typeof window !== 'undefined' && window.innerWidth < 1024) {
      setSidebarOpen(false)
    }
    inputRef.current?.focus()
  }

  const handleOpenConversation = async (convId) => {
    if (streaming && abortControllerRef.current) {
      abortControllerRef.current.abort()
    }
    try {
      const conv = await getConversation(convId)
      setActiveConvId(conv.id)
      setMessages(Array.isArray(conv.messages) ? conv.messages : [])
      if (conv.language) setSelectedLanguage(conv.language)
      if (conv.model && engineStatus?.models?.some((m) => m.id === conv.model && isModelSelectable(m))) {
        setSelectedModel(conv.model)
      }
      if (typeof window !== 'undefined' && window.innerWidth < 1024) {
        setSidebarOpen(false)
      }
    } catch {
      refreshConversations(historySearch)
    }
  }

  const handleRenameSubmit = async (convId) => {
    const trimmed = editingTitle.trim()
    setEditingConvId(null)
    if (!trimmed) return
    try {
      await renameConversation(convId, trimmed)
      refreshConversations(historySearch)
    } catch { /* ignore */ }
  }

  const handleDeleteConv = async (convId) => {
    try {
      await deleteConversation(convId)
      if (activeConvId === convId) {
        handleNewChat()
      }
      refreshConversations(historySearch)
    } catch { /* ignore */ }
  }

  const handleClearAll = async () => {
    if (!confirmClearAll) {
      setConfirmClearAll(true)
      setTimeout(() => setConfirmClearAll(false), 3500)
      return
    }
    setConfirmClearAll(false)
    try {
      await clearAllConversations()
      handleNewChat()
      setConversations([])
    } catch { /* ignore */ }
  }

  const handleAttachmentPicked = async (event) => {
    const files = Array.from(event.target.files || [])
    event.target.value = ''
    setPlusOpen(false)
    setAttachmentError('')
    if (!files.length) return

    for (const file of files.slice(0, 3)) {
      if (file.size > MAX_ATTACHMENT_BYTES) {
        setAttachmentError(`"${file.name}" exceeds the 10 MB limit.`)
        continue
      }
      const isImage = (file.type && file.type.startsWith('image/')) || ALLOWED_IMAGE_EXT.test(file.name)
      const isDoc =
        (file.type && (file.type.startsWith('text/') || file.type === 'application/pdf' || file.type === 'application/json')) ||
        ALLOWED_DOC_EXT.test(file.name)
      if (!isImage && !isDoc) {
        setAttachmentError(`Unsupported file "${file.name}". Allowed: JPEG, PNG, WebP, PDF, TXT, CSV, MD, JSON.`)
        continue
      }

      setUploadingAttachment(true)
      try {
        const uploaded = await uploadChatAttachment(file)
        const previewUrl = isImage ? URL.createObjectURL(file) : null
        setPendingAttachments((prev) => [...prev.slice(-3), { ...uploaded, previewUrl, rawFile: isImage ? file : null }])
        if (uploaded.kind === 'image') {
          const selectableVision = (engineStatus?.models || []).find((m) => isModelSelectable(m) && m.supports_vision)
          const currentMeta = (engineStatus?.models || []).find((m) => m.id === selectedModel)
          if (selectableVision && (!currentMeta || !isModelSelectable(currentMeta) || !currentMeta.supports_vision)) {
            setSelectedModel(selectableVision.id)
          }
        }
      } catch (err) {
        setAttachmentError(extractChatErrorMessage(err, `Failed to process "${file.name}".`))
      } finally {
        setUploadingAttachment(false)
      }
    }
  }

  const removeAttachment = (attId) => {
    setPendingAttachments((prev) => {
      const target = prev.find((a) => a.id === attId)
      if (target?.previewUrl?.startsWith('blob:')) {
        URL.revokeObjectURL(target.previewUrl)
      }
      return prev.filter((a) => a.id !== attId)
    })
  }

  const runAttachedImageDiseaseScreen = async (att) => {
    if (!att?.rawFile || screeningImage) return
    setScreeningImage(true)
    setAttachmentError('')
    try {
      const alloc = farmAllocations.find((a) => a.id === activeAllocationId)
      const cropName = alloc?.cropName || activeHealthContext?.crop || user?.currentCrop || ''
      const res = await analyzeLeafImage(
        att.rawFile,
        cropName,
        selectedLanguage === 'auto' ? activeLangKey : selectedLanguage,
        {},
        { allocationId: activeAllocationId || null, plotId: activePlotId || null }
      )
      setActiveHealthContext(res)
      if (res?.record_id) {
        setActiveDiseaseRecordId(res.record_id)
        getDiseaseHistory({ limit: 10 })
          .then((h) => setDiseaseHistory(Array.isArray(h?.records) ? h.records : []))
          .catch(() => {})
      }
      const altText = Array.isArray(res?.alternative_causes) && res.alternative_causes.length
        ? `\n- **Alternative causes to check:** ${res.alternative_causes.slice(0, 3).join('; ')}`
        : ''
      const provText = res?.provenance?.reference_name
        ? `\n- **Reference source:** ${res.provenance.reference_name}`
        : ''
      const summaryMd = res?.found
        ? `**Preliminary Crop Disease Screening (Not a confirmed diagnosis):**\n- **Possible issue:** ${res.disease}\n- **Crop:** ${res.crop || cropName || 'Not specified'}${res.confidence != null ? ` (${res.confidence}% model estimate)` : ''}\n- **Summary:** ${res.explanation || ''}${altText}${provText}\n\nAsk a follow-up question below (e.g., spread prevention or next field step).`
        : `**Crop Image Screening Result:**\n- **Status:** ${res?.message || 'Image needs a clearer shot or symptom details.'}\n- **Notes:** ${res?.explanation || ''}${altText}`
      setMessages((curr) => [
        ...curr,
        {
          id: `dis_screen_${Date.now()}`,
          role: 'assistant',
          content: summaryMd,
          source: 'disease_screening',
          model: res?.detectedVia || 'Crop Disease Vision',
          sources: ['Crop Health Screening'],
          suggestions: [
            'How do I prevent this from spreading?',
            'What is the next recommended field step?',
            'Could this be nutrient deficiency or pest injury instead?',
          ],
          feedback: 'none',
          streaming: false,
        },
      ])
    } catch (err) {
      setAttachmentError(extractChatErrorMessage(err, 'Could not run crop disease screening right now.'))
    } finally {
      setScreeningImage(false)
    }
  }

  const stopGeneration = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
    }
  }

  const dispatchChat = async (promptText, options = {}) => {
    const {
      regenerate = false,
      baseMessages = null,
      attachmentsOverride = null,
    } = options

    const cleanedText = String(promptText || '').trim()
    const usedAttachments = attachmentsOverride ?? pendingAttachments
    if ((!cleanedText && usedAttachments.length === 0) || thinking || streaming) return
    if (!selectedModel && !isAiConfigured) {
      setAttachmentError(`${copy.noProviderTitle}: ${copy.noProviderHint}`)
      return
    }

    const effectivePrompt = cleanedText || (usedAttachments[0]?.kind === 'image' ? 'Please examine this uploaded image and explain what you observe.' : `Please summarize and analyze the attached document (${usedAttachments[0]?.filename || 'file'}).`)

    const currentHistorySource = baseMessages || messages
    const history = currentHistorySource
      .filter((m) => !m.isError && ['user', 'assistant'].includes(m.role))
      .slice(-16)
      .map(({ role, content }) => ({ role, content }))

    const streamMsgId = `stream_${Date.now()}`
    const userEntry = {
      id: `u_${Date.now()}`,
      role: 'user',
      content: effectivePrompt,
      attachments: usedAttachments,
    }

    if (!regenerate) {
      setMessages((curr) => [...curr, userEntry])
      setInput('')
      setPendingAttachments([])
    } else if (baseMessages) {
      setMessages(baseMessages)
    }

    setAttachmentError('')
    setThinking(true)
    setStreaming(true)

    const controller = new AbortController()
    abortControllerRef.current = controller

    let streamBubbleAdded = false
    let partialAccumulated = ''

    try {
      const response = await sendMessageStream(
        effectivePrompt,
        user,
        selectedModel || null,
        selectedLanguage,
        history,
        (partialText, streamMeta) => {
          partialAccumulated = partialText
          setThinking(false)
          if (!streamBubbleAdded) {
            streamBubbleAdded = true
            setMessages((curr) => [
              ...curr,
              {
                id: streamMsgId,
                role: 'assistant',
                content: partialText,
                source: streamMeta?.source,
                model: streamMeta?.model || selectedModel,
                usedFallback: Boolean(streamMeta?.used_fallback),
                primaryProvider: streamMeta?.primary_provider || null,
                primaryModel: streamMeta?.primary_model || null,
                fallbackReason: streamMeta?.fallback_reason || null,
                streaming: true,
              },
            ])
          } else {
            setMessages((curr) =>
              curr.map((m) => (m.id === streamMsgId ? { ...m, content: partialText } : m))
            )
          }
        },
        {
          conversationId: activeConvId,
          attachments: usedAttachments,
          regenerate,
          signal: controller.signal,
          mode: appMode,
          allocationId: isDailyUse ? null : (activeAllocationId || null),
          plotId: isDailyUse ? null : (activePlotId || null),
          diseaseRecordId: activeDiseaseRecordId || null,
          healthContext: activeHealthContext || null,
        }
      )

      const finalMsg = {
        id: response.message_id || streamMsgId,
        role: 'assistant',
        content: response.content,
        comparison: response.comparison || null,
        sources: response.sources || [],
        suggestions: response.suggestions || [],
        images: response.images || [],
        source: response.source,
        model: response.model || selectedModel,
        model_id: response.model_id,
        usedFallback: Boolean(response.used_fallback),
        primaryProvider: response.primary_provider || null,
        primaryModel: response.primary_model || null,
        fallbackReason: response.fallback_reason || null,
        farmContext: response.farm_context || null,
        feedback: 'none',
        streaming: false,
      }

      if (streamBubbleAdded) {
        setMessages((curr) => curr.map((m) => (m.id === streamMsgId ? finalMsg : m)))
      } else {
        setMessages((curr) => [...curr, finalMsg])
      }

      if (response.conversation_id) {
        setActiveConvId(response.conversation_id)
      }
      refreshConversations(historySearch)
    } catch (err) {
      if (err?.name === 'AbortError') {
        if (streamBubbleAdded) {
          setMessages((curr) =>
            curr.map((m) =>
              m.id === streamMsgId
                ? { ...m, content: partialAccumulated || 'Generation stopped.', streaming: false }
                : m
            )
          )
        }
      } else {
        const errText = extractChatErrorMessage(err)
        const errorCard = {
          id: streamMsgId,
          role: 'assistant',
          content: errText,
          isError: true,
          errorCode: err?.code || 'PROVIDER_ERROR',
          streaming: false,
        }
        setMessages((curr) =>
          streamBubbleAdded
            ? curr.map((m) => (m.id === streamMsgId ? errorCard : m))
            : [...curr, errorCard]
        )
      }
    } finally {
      abortControllerRef.current = null
      setThinking(false)
      setStreaming(false)
    }
  }

  const handleRegenerate = async () => {
    if (messages.length < 2 || thinking || streaming) return
    const trimmed = [...messages]
    if (trimmed[trimmed.length - 1]?.role === 'assistant') {
      trimmed.pop()
    }
    const lastUser = [...trimmed].reverse().find((m) => m.role === 'user')
    if (!lastUser) return
    await dispatchChat(lastUser.content, {
      regenerate: true,
      baseMessages: trimmed,
      attachmentsOverride: lastUser.attachments || [],
    })
  }

  const handleCopyMessage = async (text) => {
    try {
      await navigator.clipboard.writeText(String(text || ''))
    } catch { /* ignore */ }
  }

  const openKnowledgeDrawer = async () => {
    setKnowledgeDrawerOpen(true)
    setKnowledgeMsg('')
    try {
      const [kRes, cRes, sRes] = await Promise.all([
        getFarmKnowledge(),
        getFarmContextPreview({
          query: input.trim() || 'farm overview crops tasks harvest budget market',
          allocationId: activeAllocationId || null,
          plotId: activePlotId || null,
          excludeConversationId: activeConvId || null,
        }),
        getMySharedSubmissions().catch(() => ({ submissions: [] })),
      ])
      setFarmKnowledge(Array.isArray(kRes?.entries) ? kRes.entries : [])
      setKnowledgePreview(cRes || null)
      setSharedSubmissions(Array.isArray(sRes?.submissions) ? sRes.submissions : [])
    } catch {
      /* ignore */
    }
  }

  const handleSaveKnowledgeForm = async (e) => {
    e.preventDefault()
    if (!fkTitle.trim() || !fkValue.trim()) {
      setKnowledgeMsg('Enter both title and value to save.')
      return
    }
    setKnowledgeSaving(true)
    setKnowledgeMsg('')
    try {
      const res = editingFkId
        ? await updateFarmKnowledgeEntry(editingFkId, {
            category: fkCategory,
            title: fkTitle.trim(),
            value: fkValue.trim(),
            crop_name: fkCropName.trim() || null,
            plot_id: activePlotId || null,
            confirmed: true,
          })
        : await createFarmKnowledgeEntry({
            category: fkCategory,
            title: fkTitle.trim(),
            value: fkValue.trim(),
            crop_name: fkCropName.trim() || null,
            plot_id: activePlotId || null,
            include_in_ai_context: true,
            confirmed: true,
            origin: 'farmer_entered',
          })
      setFarmKnowledge(Array.isArray(res?.entries) ? res.entries : [])
      if (shareToCommunity && !editingFkId) {
        const subRes = await submitSharedKnowledgeCandidate({
          category: fkCategory,
          title: fkTitle.trim(),
          content: fkValue.trim(),
          crop_name: fkCropName.trim() || null,
          language: selectedLanguage === 'auto' ? 'English' : selectedLanguage,
          source_type: 'farmer_tip',
          confirmed: true,
        })
        if (subRes?.candidate) {
          setSharedSubmissions((prev) => [subRes.candidate, ...prev])
        }
        setShareToCommunity(false)
        setKnowledgeMsg('Saved to Farm Knowledge & submitted anonymized candidate for Admin RAG review.')
      } else {
        setKnowledgeMsg('Saved confirmed farm knowledge.')
      }
      setFkTitle('')
      setFkValue('')
      setFkCropName('')
      setEditingFkId(null)
    } catch (err) {
      setKnowledgeMsg(extractChatErrorMessage(err, 'Could not save knowledge entry.'))
    } finally {
      setKnowledgeSaving(false)
    }
  }

  const handleToggleKnowledgeInclusion = async (entry) => {
    setKnowledgeSaving(true)
    try {
      const res = await updateFarmKnowledgeEntry(entry.id, {
        include_in_ai_context: !entry.include_in_ai_context,
        confirmed: true,
      })
      setFarmKnowledge(Array.isArray(res?.entries) ? res.entries : [])
    } catch (err) {
      setKnowledgeMsg(extractChatErrorMessage(err, 'Could not update AI exclusion setting.'))
    } finally {
      setKnowledgeSaving(false)
    }
  }

  const handleDeleteKnowledge = async (entryId) => {
    setKnowledgeSaving(true)
    try {
      const res = await deleteFarmKnowledgeEntry(entryId)
      setFarmKnowledge(Array.isArray(res?.entries) ? res.entries : [])
    } catch (err) {
      setKnowledgeMsg(extractChatErrorMessage(err, 'Could not delete entry.'))
    } finally {
      setKnowledgeSaving(false)
    }
  }

  const handleConfirmChatAction = async (msg, proposedAction) => {
    if (!proposedAction || actionLoadingId) return
    setActionLoadingId(msg.id)
    try {
      const res = await executeConfirmedChatAction({
        actionType: proposedAction.action_type,
        confirmed: true,
        payload: proposedAction.payload || {},
      })
      setMessages((curr) =>
        curr.map((m) =>
          m.id === msg.id
            ? {
                ...m,
                farmContext: {
                  ...m.farmContext,
                  proposed_action: {
                    ...proposedAction,
                    executed: true,
                    resultMessage: res?.message || 'Action confirmed and saved.',
                  },
                },
              }
            : m
        )
      )
      if (proposedAction.action_type === 'save_knowledge') {
        getFarmKnowledge()
          .then((k) => setFarmKnowledge(Array.isArray(k?.entries) ? k.entries : []))
          .catch(() => {})
      }
    } catch (err) {
      setAttachmentError(extractChatErrorMessage(err, 'Could not execute confirmed action.'))
    } finally {
      setActionLoadingId(null)
    }
  }

  const handleFeedback = async (msg, nextRating) => {
    setMessages((curr) =>
      curr.map((m) => (m.id === msg.id ? { ...m, feedback: nextRating } : m))
    )
    if (activeConvId && msg.id) {
      try {
        await submitMessageFeedback(activeConvId, msg.id, nextRating)
      } catch { /* ignore */ }
    }
  }

  // Voice recording support
  useEffect(() => {
    if (!isListening) return undefined
    const timer = setInterval(() => setRecordSeconds((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [isListening])

  const stopRecording = (cancel = false) => {
    if (!recorderRef.current || recorderRef.current.state === 'inactive') return
    recorderRef.current.cancelRecording = cancel
    recorderRef.current.stop()
  }

  useEffect(
    () => () => {
      if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
      micStreamRef.current?.getTracks().forEach((t) => t.stop())
    },
    []
  )

  const toggleVoice = async () => {
    if (isListening) {
      stopRecording(false)
      return
    }
    try {
      const status = await getVoiceStatus()
      if (!status.transcription_configured) {
        setVoiceNotice('Voice input requires server speech transcription configuration (OPENAI_API_KEY / local Whisper).')
        return
      }
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        setVoiceNotice('Microphone recording is not supported in this browser.')
        return
      }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      micStreamRef.current = stream
      const mimeTypes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg']
      const mime = mimeTypes.find((t) => MediaRecorder.isTypeSupported?.(t))
      const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
      const chunks = []
      recorder.ondataavailable = (e) => {
        if (e.data?.size) chunks.push(e.data)
      }
      recorder.onstart = () => {
        setIsListening(true)
        setRecordSeconds(0)
        setVoiceNotice('Listening… speak now')
      }
      recorder.onstop = async () => {
        setIsListening(false)
        stream.getTracks().forEach((t) => t.stop())
        micStreamRef.current = null
        recorderRef.current = null
        if (recorder.cancelRecording) {
          setVoiceNotice('')
          return
        }
        const blob = new Blob(chunks, { type: recorder.mimeType || mime || 'audio/webm' })
        if (blob.size < 800) {
          setVoiceNotice('No speech detected. Speak clearly and try again.')
          return
        }
        setTranscribing(true)
        setVoiceNotice('Transcribing voice…')
        try {
          const { text } = await transcribeVoice(blob, selectedLanguage)
          if (text?.trim()) {
            setInput((prev) => (prev ? `${prev} ${text.trim()}` : text.trim()))
            setVoiceNotice('')
            inputRef.current?.focus()
          } else {
            setVoiceNotice('Could not transcribe speech. Try again.')
          }
        } catch (err) {
          setVoiceNotice(extractChatErrorMessage(err, 'Voice transcription failed.'))
        } finally {
          setTranscribing(false)
        }
      }
      recorderRef.current = recorder
      recorder.start(250)
    } catch (err) {
      setIsListening(false)
      setVoiceNotice(err?.name === 'NotAllowedError' ? 'Microphone permission denied.' : 'Could not access microphone.')
    }
  }

  const groupedConversations = useMemo(() => groupConversationsByDate(conversations), [conversations])
  const models = engineStatus?.models || []
  const activeModelMeta = models.find((m) => m.id === selectedModel)
  const isBackendOffline = Boolean(engineStatus?.status_error)
  const isAiConfigured = Boolean(engineStatus?.configured) && !isBackendOffline
  const ollamaInfo = engineStatus?.providers?.ollama
  const statusPillLabel = isBackendOffline
    ? 'Backend Offline'
    : !isAiConfigured
    ? 'Setup Needed'
    : ollamaInfo?.mode === 'remote_serverless' && engineStatus?.active_primary_provider === 'ollama'
    ? 'Serverless Ollama'
    : ollamaInfo?.mode === 'local' && ollamaInfo?.reachable && engineStatus?.active_primary_provider === 'ollama'
    ? 'Ollama Ready'
    : 'Cloud AI Ready'
  const activeProviderDisplay = activeModelMeta?.provider_label || (activeModelMeta?.provider ? activeModelMeta.provider.toUpperCase() : '')
  const activeLanguageLabel =
    LANGUAGE_OPTIONS.find((o) => o.value === selectedLanguage)?.label || selectedLanguage

  return (
    <div className="relative mx-auto flex h-[calc(100dvh-11.25rem)] min-h-[450px] w-full max-w-7xl overflow-hidden rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] shadow-card lg:h-[calc(100dvh-6.2rem)]">
      {/* Mobile Sidebar Backdrop */}
      <AnimatePresence>
        {sidebarOpen && (
          <motion.button
            type="button"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setSidebarOpen(false)}
            aria-label="Close chat history sidebar"
            className="fixed inset-0 z-30 bg-black/40 lg:hidden"
          />
        )}
      </AnimatePresence>

      {/* Collapsible ChatGPT-Style Left History Sidebar */}
      <aside
        className={`${
          sidebarOpen ? 'translate-x-0 lg:w-72' : '-translate-x-full lg:w-0 lg:overflow-hidden lg:border-r-0'
        } fixed inset-y-0 left-0 z-40 flex w-72 shrink-0 flex-col border-r border-[var(--app-border)] bg-[var(--app-bg)] transition-all duration-200 lg:static`}
      >
        <div className="flex items-center justify-between gap-2 border-b border-[var(--app-border)] px-3 py-3">
          <button
            type="button"
            onClick={handleNewChat}
            className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald to-forest px-3 py-2 text-xs font-semibold text-white shadow-xs hover:brightness-105 transition-all"
          >
            <SquarePen className="h-3.5 w-3.5" />
            <span>{copy.newChat}</span>
          </button>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close history sidebar"
            title="Close sidebar"
            className="flex h-8 w-8 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] text-ink-soft hover:text-ink transition-colors"
          >
            <X className="h-4 w-4 lg:hidden" />
            <PanelLeftClose className="hidden h-4 w-4 lg:block" />
          </button>
        </div>

        {/* Search Conversations */}
        <div className="px-3 pt-3">
          <div className="flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-1.5 text-xs">
            <Search className="h-3.5 w-3.5 shrink-0 text-ink-soft" />
            <input
              type="text"
              value={historySearch}
              onChange={(e) => setHistorySearch(e.target.value)}
              placeholder={copy.searchPlaceholder}
              className="!min-h-0 w-full border-none bg-transparent py-1 text-xs text-ink placeholder:text-ink-soft focus:outline-none"
            />
            {historySearch && (
              <button
                type="button"
                onClick={() => setHistorySearch('')}
                className="text-ink-soft hover:text-ink"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>

        {/* Date-Grouped Conversation List */}
        <div className="no-scrollbar flex-1 space-y-4 overflow-y-auto px-2.5 py-3">
          {loadingHistory && conversations.length === 0 ? (
            <div className="space-y-2 px-2">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-9 animate-pulse rounded-xl bg-[var(--app-surface)]" />
              ))}
            </div>
          ) : groupedConversations.length === 0 ? (
            <p className="px-2 py-6 text-center text-xs leading-relaxed text-ink-soft">
              {copy.noHistory}
            </p>
          ) : (
            groupedConversations.map(([groupLabel, items]) => (
              <div key={groupLabel}>
                <p className="px-2 pb-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-soft">
                  {groupLabel}
                </p>
                <div className="space-y-1">
                  {items.map((conv) => {
                    const active = conv.id === activeConvId
                    const isEditing = editingConvId === conv.id
                    return (
                      <div
                        key={conv.id}
                        className={`group flex items-center gap-1.5 rounded-xl px-2.5 py-2 text-xs transition-colors ${
                          active
                            ? 'bg-emerald/12 font-semibold text-agri border border-emerald/25'
                            : 'text-ink hover:bg-[var(--app-surface)]'
                        }`}
                      >
                        <MessageSquare className="h-3.5 w-3.5 shrink-0 text-ink-soft" />
                        {isEditing ? (
                          <input
                            autoFocus
                            value={editingTitle}
                            onChange={(e) => setEditingTitle(e.target.value)}
                            onBlur={() => handleRenameSubmit(conv.id)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') handleRenameSubmit(conv.id)
                              if (e.key === 'Escape') setEditingConvId(null)
                            }}
                            className="!min-h-0 flex-1 rounded border border-agri/40 bg-[var(--app-surface)] px-1.5 py-0.5 text-xs text-ink focus:outline-none"
                          />
                        ) : (
                          <button
                            type="button"
                            onClick={() => handleOpenConversation(conv.id)}
                            className="flex-1 truncate text-left"
                            title={conv.title}
                          >
                            {conv.title}
                          </button>
                        )}
                        {!isEditing && (
                          <div className="flex shrink-0 items-center gap-0.5 opacity-80 sm:opacity-0 sm:group-hover:opacity-100 transition-opacity">
                            <button
                              type="button"
                              aria-label="Rename conversation"
                              title="Rename"
                              onClick={(e) => {
                                e.stopPropagation()
                                setEditingConvId(conv.id)
                                setEditingTitle(conv.title)
                              }}
                              className="rounded p-1 text-ink-soft hover:bg-[var(--app-bg)] hover:text-ink"
                            >
                              <Pencil className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              aria-label="Delete conversation"
                              title="Delete"
                              onClick={(e) => {
                                e.stopPropagation()
                                handleDeleteConv(conv.id)
                              }}
                              className="rounded p-1 text-ink-soft hover:bg-danger/15 hover:text-danger"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </div>
            ))
          )}
        </div>

        {/* Clear All History Footer */}
        {conversations.length > 0 && (
          <div className="border-t border-[var(--app-border)] p-3">
            <button
              type="button"
              onClick={handleClearAll}
              className={`flex w-full items-center justify-center gap-2 rounded-xl border px-3 py-2 text-xs font-medium transition-colors ${
                confirmClearAll
                  ? 'border-danger bg-danger/15 text-danger font-semibold'
                  : 'border-[var(--app-border)] bg-[var(--app-surface)] text-ink-soft hover:border-danger/50 hover:text-danger'
              }`}
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>{confirmClearAll ? copy.confirmClear : copy.clearAll}</span>
            </button>
          </div>
        )}
      </aside>

      {/* Main ChatGPT-Style Conversation Workspace */}
      <div className="flex min-w-0 flex-1 flex-col bg-[var(--app-surface)]">
        {/* Top Controls Header: Sidebar Toggle + Active Model + Language */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-2.5 sm:px-5">
          <div className="flex items-center gap-2 min-w-0">
            {!sidebarOpen && (
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                aria-label="Open chat history sidebar"
                title="Open chat history"
                className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] text-ink-soft hover:text-agri transition-colors lg:flex"
              >
                <PanelLeftOpen className="h-4 w-4" />
              </button>
            )}
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open mobile chat drawer"
              title="Open chat history"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] text-ink-soft hover:text-agri lg:hidden"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>

            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="font-display text-sm font-bold text-ink truncate">
                  AgroTech Guide
                </span>
                <span className="hidden rounded-full border border-[var(--app-border)] bg-[var(--app-bg)] px-2 py-0.5 text-[10px] font-bold text-ink-soft sm:inline-flex">
                  {isDailyUse ? 'Daily Use' : 'My Farm'}
                </span>
                <span
                  className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                    isAiConfigured
                      ? 'bg-emerald/12 text-agri'
                      : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      isAiConfigured ? 'bg-emerald-500' : 'bg-amber-500'
                    }`}
                  />
                  {statusPillLabel}
                </span>
              </div>
              <p className="hidden text-[11px] text-ink-soft sm:block truncate">
                {isDailyUse
                  ? 'Daily Use · General agricultural help (private farm records excluded)'
                  : 'My Farm · Personalized guidance grounded in your verified farm records & RAG'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
            {/* Real Configured Model Selector */}
            <DropdownControl
              icon={Sparkles}
              label="AI Model"
              value={selectedModel}
              displayText={
                isBackendOffline
                  ? 'Backend Unreachable'
                  : activeModelMeta
                  ? `${activeProviderDisplay}: ${activeModelMeta.label}`
                  : 'No Model Ready'
              }
              options={
                isBackendOffline
                  ? [{ value: '', label: 'Backend server unreachable', sub: 'Start FastAPI on port 8000 (`npm run dev`) to inspect local Ollama & cloud models', badge: 'Offline', disabled: true }]
                  : models.length === 0
                  ? [{ value: '', label: 'No AI models configured', sub: 'Start local Ollama or set GEMINI_API_KEY / OPENAI_API_KEY / HF_TOKEN', disabled: true }]
                  : models.map((m) => ({
                      value: m.id,
                      label: m.label,
                      sub: `${m.provider_label || m.provider?.toUpperCase() || 'AI'} · ${m.model} — ${m.description}`,
                      badge: m.status_label || (m.available ? 'Ready' : m.on_demand ? 'On-demand' : 'Unavailable'),
                      disabled: !isModelSelectable(m),
                    }))
              }
              onSelect={(val) => setSelectedModel(val)}
            />

            {/* Reply Language Selector */}
            <DropdownControl
              icon={Languages}
              label="Response language"
              value={selectedLanguage}
              displayText={activeLanguageLabel}
              options={LANGUAGE_OPTIONS.map((opt) => ({
                value: opt.value,
                label: opt.label,
              }))}
              onSelect={(val) => setSelectedLanguage(val)}
            />

            <button
              type="button"
              onClick={loadEngineStatus}
              disabled={checkingEngine}
              title="Refresh model & provider status"
              className="flex h-8 w-8 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] text-ink-soft hover:border-agri hover:text-agri transition-colors"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${checkingEngine ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {/* Mode Notice in Daily Use OR Farm Context Selector in My Farm */}
        {isDailyUse ? (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] bg-[var(--app-bg)]/60 px-3 py-2 text-xs sm:px-5">
            <span className="text-[11px] text-ink-soft">
              <strong className="font-semibold text-ink">Daily Use mode:</strong> Asking general farming questions without loading private farm records.
            </span>
            <button
              type="button"
              onClick={() => setAppMode(APP_MODES.MY_FARM)}
              className="rounded-lg border border-emerald/30 bg-emerald/10 px-2.5 py-1 text-[11px] font-bold text-agri hover:bg-emerald/15"
            >
              Switch to My Farm
            </button>
          </div>
        ) : (user || farmPlots.length > 0 || farmAllocations.length > 0 || diseaseHistory.length > 0 || activeHealthContext) && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--app-border)] bg-[var(--app-bg)]/60 px-3 py-2 text-xs sm:px-5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 font-bold text-agri">
                <Sprout className="h-3.5 w-3.5" /> Farm AI Context:
              </span>
              {farmPlots.length > 0 && (
                <select
                  value={activePlotId}
                  onChange={(e) => {
                    const pid = e.target.value
                    setActivePlotId(pid)
                    if (pid && activeAllocationId) {
                      const cur = farmAllocations.find((a) => a.id === activeAllocationId)
                      if (cur && cur.plotId !== pid) setActiveAllocationId('')
                    }
                  }}
                  aria-label="Select plot context"
                  className="rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-2 py-1 text-[11px] text-ink"
                >
                  <option value="">All Plots</option>
                  {farmPlots.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.plotName} ({p.acres} ac)
                    </option>
                  ))}
                </select>
              )}
              {farmAllocations.length > 0 && (
                <select
                  value={activeAllocationId}
                  onChange={(e) => {
                    const aid = e.target.value
                    setActiveAllocationId(aid)
                    const match = farmAllocations.find((a) => a.id === aid)
                    setActivePlotId(match?.plotId || '')
                  }}
                  aria-label="Select crop context"
                  className="rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-2 py-1 text-[11px] text-ink"
                >
                  <option value="">All Farm Crops</option>
                  {farmAllocations.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.cropName}{a.plotName ? ` · ${a.plotName}` : ''}
                    </option>
                  ))}
                </select>
              )}
              {diseaseHistory.length > 0 && (
                <select
                  value={activeDiseaseRecordId}
                  onChange={(e) => {
                    const rid = e.target.value
                    setActiveDiseaseRecordId(rid)
                    const rec = diseaseHistory.find((r) => r.id === rid) || null
                    setActiveHealthContext(rec)
                    if (rec?.allocation_id) setActiveAllocationId(rec.allocation_id)
                    if (rec?.plot_id) setActivePlotId(rec.plot_id)
                  }}
                  aria-label="Select past diagnosis record"
                  className="max-w-[200px] rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-2 py-1 text-[11px] text-ink"
                >
                  <option value="">Link Past Diagnosis</option>
                  {diseaseHistory.map((rec) => (
                    <option key={rec.id} value={rec.id}>
                      {rec.crop || 'Crop'} · {rec.disease} ({String(rec.diagnosis_date || '').slice(0, 10)})
                    </option>
                  ))}
                </select>
              )}
              {activeHealthContext && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald/12 px-2.5 py-0.5 text-[11px] font-semibold text-agri">
                  <Bug className="h-3 w-3" /> {activeHealthContext.crop || 'Crop'} — {activeHealthContext.disease || activeHealthContext.message || 'Screening'}
                  <button
                    type="button"
                    onClick={() => { setActiveDiseaseRecordId(''); setActiveHealthContext(null) }}
                    className="text-ink-soft hover:text-danger"
                    aria-label="Clear linked diagnosis"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              )}
            </div>

            {user && (
              <button
                type="button"
                onClick={openKnowledgeDrawer}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald/30 bg-emerald/10 px-2.5 py-1 text-[11px] font-bold text-agri hover:bg-emerald/15"
              >
                <BookOpen className="h-3.5 w-3.5" />
                Saved Knowledge ({farmKnowledge.filter((k) => k.include_in_ai_context !== false).length})
              </button>
            )}
          </div>
        )}

        {/* Session 9 Persistent Farm Knowledge & Live Context Drawer */}
        <AnimatePresence>
          {knowledgeDrawerOpen && (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              className="overflow-hidden border-b border-[var(--app-border)] bg-[var(--app-bg)]/90"
            >
              <div className="max-h-[420px] overflow-y-auto p-4 text-xs space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="font-display text-sm font-bold text-ink">Persistent Farm Knowledge &amp; AI Context</p>
                    <p className="text-[11px] text-ink-soft">
                      Only farmer-confirmed facts are saved here. Unconfirmed AI suggestions or past conversation snippets never overwrite your records.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setKnowledgeDrawerOpen(false)}
                    className="rounded-lg border border-[var(--app-border)] p-1 text-ink-soft hover:text-ink"
                    aria-label="Close farm knowledge panel"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>

                <form onSubmit={handleSaveKnowledgeForm} className="grid grid-cols-1 gap-2 sm:grid-cols-12">
                  <select
                    value={fkCategory}
                    onChange={(e) => setFkCategory(e.target.value)}
                    className="sm:col-span-3 rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-1.5 text-xs text-ink"
                  >
                    <option value="preferred_crop">Preferred Crop</option>
                    <option value="variety">Crop Variety</option>
                    <option value="irrigation">Irrigation Setup</option>
                    <option value="acreage">Acreage Note</option>
                    <option value="location">District / Zone Note</option>
                    <option value="confirmed_decision">Confirmed Decision</option>
                    <option value="crop_observation">Crop Observation</option>
                    <option value="preference">Farming Preference</option>
                    <option value="soil">Soil Observation</option>
                  </select>
                  <input
                    type="text"
                    value={fkTitle}
                    onChange={(e) => setFkTitle(e.target.value)}
                    placeholder="Title (e.g. Drip Feeder Line)"
                    className="sm:col-span-3 rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-1.5 text-xs text-ink"
                  />
                  <input
                    type="text"
                    value={fkValue}
                    onChange={(e) => setFkValue(e.target.value)}
                    placeholder="Verified detail (e.g. Soybean JS-335 irrigated 4hr weekly)"
                    className="sm:col-span-4 rounded-lg border border-[var(--app-border)] bg-[var(--app-surface)] px-2.5 py-1.5 text-xs text-ink"
                  />
                  <button
                    type="submit"
                    disabled={knowledgeSaving}
                    className="sm:col-span-2 rounded-lg bg-gradient-to-r from-forest to-emerald px-3 py-1.5 text-xs font-bold text-white shadow-xs disabled:opacity-60"
                  >
                    {editingFkId ? 'Save Edit' : 'Confirm & Save'}
                  </button>
                  {!editingFkId && (
                    <label className="sm:col-span-12 flex items-center gap-2 pt-1 text-[11px] text-ink-soft">
                      <input
                        type="checkbox"
                        checked={shareToCommunity}
                        onChange={(e) => setShareToCommunity(e.target.checked)}
                        className="rounded border-[var(--app-border)] accent-emerald-600"
                      />
                      <span>
                        Also submit an anonymized copy for Admin review (community RAG only — private names, village, phone &amp; plots are stripped; never retrains base AI weights).
                      </span>
                    </label>
                  )}
                </form>

                {sharedSubmissions.length > 0 && (
                  <div className="rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-2.5 text-[11px]">
                    <p className="font-bold text-ink">My Community RAG Submissions ({sharedSubmissions.length})</p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {sharedSubmissions.slice(0, 4).map((sub) => (
                        <span
                          key={sub.id}
                          className="inline-flex items-center gap-1 rounded-md border border-[var(--app-border)] bg-[var(--app-bg)] px-2 py-0.5 text-[10px]"
                        >
                          <strong className="truncate max-w-[140px]">{sub.title}</strong>
                          <span className="uppercase text-agri">{sub.status}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {knowledgeMsg && <p className="text-[11px] font-semibold text-agri">{knowledgeMsg}</p>}

                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="space-y-2">
                    <p className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                      Saved Entries ({farmKnowledge.length})
                    </p>
                    {farmKnowledge.length === 0 ? (
                      <p className="rounded-lg border border-dashed border-[var(--app-border)] p-3 text-[11px] text-ink-soft">
                        No persistent farm knowledge saved yet.
                      </p>
                    ) : (
                      farmKnowledge.map((entry) => (
                        <div
                          key={entry.id}
                          className="flex items-start justify-between gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-2.5"
                        >
                          <div className="min-w-0">
                            <p className="font-bold text-ink truncate">
                              {entry.title}
                              <span className="ml-1.5 rounded bg-emerald/10 px-1.5 py-0.5 text-[10px] font-semibold text-agri">
                                {entry.category}
                              </span>
                            </p>
                            <p className="mt-0.5 text-[11px] text-ink-soft">{entry.value}</p>
                            <p className="mt-1 text-[10px] text-ink-soft">
                              {entry.source_type === 'confirmed_decision' ? 'Confirmed Decision' : 'Farmer-Entered'} · {String(entry.updated_at || '').slice(0, 10)}
                            </p>
                          </div>
                          <div className="flex shrink-0 items-center gap-1">
                            <button
                              type="button"
                              onClick={() => handleToggleKnowledgeInclusion(entry)}
                              title={entry.include_in_ai_context !== false ? 'Included in AI context (click to exclude)' : 'Excluded from AI context (click to include)'}
                              className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold ${
                                entry.include_in_ai_context !== false
                                  ? 'border-emerald/30 bg-emerald/10 text-agri'
                                  : 'border-amber-300 bg-amber-50 text-amber-800'
                              }`}
                            >
                              {entry.include_in_ai_context !== false ? 'Active' : 'Excluded'}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingFkId(entry.id)
                                setFkCategory(entry.category || 'preference')
                                setFkTitle(entry.title || '')
                                setFkValue(entry.value || '')
                                setFkCropName(entry.crop_name || '')
                              }}
                              aria-label="Edit farm knowledge entry"
                              className="rounded p-1 text-ink-soft hover:text-agri"
                            >
                              <Pencil className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteKnowledge(entry.id)}
                              aria-label="Delete farm knowledge entry"
                              className="rounded p-1 text-ink-soft hover:text-danger"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                        </div>
                      ))
                    )}
                  </div>

                  <div className="space-y-2">
                    <p className="text-[11px] font-bold uppercase tracking-wider text-ink-soft">
                      Active Scoped Sources &amp; Gaps
                    </p>
                    {knowledgePreview ? (
                      <div className="space-y-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] p-3 text-[11px]">
                        <div className="flex flex-wrap gap-1">
                          {(knowledgePreview.provenance_items || []).map((pi, idx) => (
                            <span
                              key={idx}
                              className="rounded-md border border-[var(--app-border)] bg-[var(--app-bg)] px-2 py-0.5 text-[10px] font-semibold text-ink"
                            >
                              {pi.label}: {pi.summary}
                            </span>
                          ))}
                        </div>
                        {knowledgePreview.missing_items?.length > 0 && (
                          <div className="border-t border-[var(--app-border)] pt-2 text-amber-800 dark:text-amber-300">
                            <p className="font-bold">Missing on farm records:</p>
                            <ul className="list-disc pl-4">
                              {knowledgePreview.missing_items.slice(0, 4).map((m, i) => (
                                <li key={i}>{m}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    ) : (
                      <p className="text-[11px] text-ink-soft">Loading context preview…</p>
                    )}
                  </div>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Unconfigured AI or Backend Unreachable Warning Banner */}
        {engineStatus && !engineStatus.configured && (
          <div className="mx-3 mt-3 flex items-start gap-2.5 rounded-xl border border-amber-500/35 bg-amber-500/10 px-3.5 py-2.5 text-xs text-ink sm:mx-6">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
            <div>
              <p className="font-semibold">
                {isBackendOffline ? 'AgroTech Backend API Offline' : copy.noProviderTitle}
              </p>
              <p className="text-ink-soft">
                {isBackendOffline
                  ? 'Could not reach the backend `/api/chat/status` endpoint on port 8000. Start the backend server (`npm run dev` in frontend web) to detect installed Ollama models.'
                  : copy.noProviderHint}
              </p>
            </div>
          </div>
        )}

        {/* Messages Scroll Area */}
        <div className="flex-1 overflow-y-auto px-3 py-5 sm:px-6">
          <div className="mx-auto flex max-w-3xl flex-col space-y-5">
            {messages.length === 0 ? (
              <div className="my-auto flex flex-col items-center justify-center py-8 text-center sm:py-14">
                <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald to-forest text-white shadow-glow">
                  <Sprout className="h-7 w-7" />
                </div>
                <h1 className="font-display text-2xl font-bold text-ink sm:text-3xl">
                  {copy.welcomeTitle}
                </h1>
                <p className="mt-2 max-w-xl text-sm leading-relaxed text-ink-soft">
                  {copy.welcomeSub}
                </p>

                <div className="mt-7 grid w-full grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {copy.prompts.map((item) => (
                    <button
                      key={item.text}
                      type="button"
                      onClick={() => dispatchChat(item.text)}
                      className="flex items-start gap-3 rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)] p-3.5 text-left transition-all hover:border-agri hover:bg-[var(--app-surface)] hover:shadow-xs"
                    >
                      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-emerald/10 text-agri">
                        <item.icon className="h-4 w-4" />
                      </span>
                      <div className="min-w-0">
                        <p className="text-xs font-bold text-ink">{item.title}</p>
                        <p className="mt-0.5 line-clamp-2 text-xs text-ink-soft">{item.text}</p>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg, idx) => (
                <motion.div
                  key={msg.id || idx}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.2 }}
                >
                  <MessageRow
                    msg={msg}
                    isLatest={idx === messages.length - 1}
                    canRegenerate={idx === messages.length - 1 && msg.role === 'assistant'}
                    copy={copy}
                    onCopy={handleCopyMessage}
                    onRegenerate={handleRegenerate}
                    onFeedback={handleFeedback}
                    onSuggestionClick={(q) => dispatchChat(q)}
                    onConfirmAction={handleConfirmChatAction}
                    actionLoadingId={actionLoadingId}
                  />
                </motion.div>
              ))
            )}

            {thinking && <ThinkingIndicator modelLabel={activeModelMeta?.label} copy={copy} />}
            <div ref={messagesEndRef} />
          </div>
        </div>

        {/* Bottom Composer Area (ChatGPT-style rounded input + "+" popup menu) */}
        <div className="border-t border-[var(--app-border)] bg-[var(--app-surface)] px-3 py-3 sm:px-6">
          <div className="mx-auto max-w-3xl">
            {/* Voice status or Attachment Error */}
            {(voiceNotice || attachmentError) && (
              <div className="mb-2 flex items-center justify-between gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] px-3 py-1.5 text-xs">
                <span className={attachmentError ? 'font-medium text-danger' : 'font-medium text-agri'}>
                  {attachmentError || voiceNotice}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setAttachmentError('')
                    setVoiceNotice('')
                  }}
                  className="text-ink-soft hover:text-ink"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            {/* Pending Attachment Previews */}
            {pendingAttachments.length > 0 && (
              <div className="mb-2.5 flex flex-wrap gap-2">
                {pendingAttachments.map((att) => (
                  <div
                    key={att.id}
                    className="relative flex items-center gap-2 rounded-xl border border-[var(--app-border)] bg-[var(--app-bg)] p-1.5 pr-7 text-xs shadow-xs"
                  >
                    {att.kind === 'image' && att.previewUrl ? (
                      <img
                        src={att.previewUrl}
                        alt={att.filename}
                        className="h-10 w-10 rounded-lg object-cover"
                      />
                    ) : (
                      <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald/10 text-agri">
                        <FileText className="h-4 w-4" />
                      </span>
                    )}
                    <div className="max-w-[160px] min-w-0">
                      <p className="truncate font-semibold text-ink">{att.filename}</p>
                      <p className="text-[10px] text-ink-soft">{formatFileSize(att.size_bytes)}</p>
                      {att.kind === 'image' && att.rawFile && (
                        <button
                          type="button"
                          disabled={screeningImage}
                          onClick={() => runAttachedImageDiseaseScreen(att)}
                          className="mt-0.5 inline-flex items-center gap-1 rounded bg-emerald/15 px-1.5 py-0.5 text-[10px] font-bold text-agri hover:bg-emerald/25 disabled:opacity-50"
                        >
                          <Bug className="h-2.5 w-2.5" /> {screeningImage ? 'Screening…' : 'Disease Screen'}
                        </button>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => removeAttachment(att.id)}
                      aria-label={`Remove ${att.filename}`}
                      className="absolute right-1 top-1 rounded-full bg-[var(--app-surface)] p-0.5 text-ink-soft hover:text-danger"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Hidden File Inputs for "+" Menu */}
            <input
              ref={imageInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp,image/gif"
              onChange={handleAttachmentPicked}
              className="hidden"
            />
            <input
              ref={cameraInputRef}
              type="file"
              accept="image/*"
              capture="environment"
              onChange={handleAttachmentPicked}
              className="hidden"
            />
            <input
              ref={docInputRef}
              type="file"
              accept=".pdf,.txt,.csv,.md,.markdown,.json,.log"
              onChange={handleAttachmentPicked}
              className="hidden"
            />
            <input
              ref={anyFileInputRef}
              type="file"
              accept="image/*,.pdf,.txt,.csv,.md,.markdown,.json,.log"
              onChange={handleAttachmentPicked}
              className="hidden"
            />

            <form
              onSubmit={(e) => {
                e.preventDefault()
                dispatchChat(input)
              }}
              className="relative flex items-end gap-2 rounded-2xl border border-[var(--app-border)] bg-[var(--app-bg)] p-2 shadow-xs focus-within:border-agri/50"
            >
              {/* "+" Button & Animated Attachment Menu */}
              <div ref={plusMenuRef} className="relative shrink-0">
                <button
                  type="button"
                  disabled={uploadingAttachment || streaming}
                  onClick={() => setPlusOpen((o) => !o)}
                  aria-label="Open attachment menu"
                  aria-expanded={plusOpen}
                  title="Attach image, document, or photo"
                  className={`flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--app-border)] bg-[var(--app-surface)] text-ink transition-all hover:border-agri hover:text-agri ${
                    plusOpen ? 'rotate-45 border-agri text-agri' : ''
                  }`}
                >
                  <Plus className="h-5 w-5" />
                </button>

                <AnimatePresence>
                  {plusOpen && (
                    <motion.div
                      initial={{ opacity: 0, y: 8, scale: 0.96 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={{ opacity: 0, y: 8, scale: 0.96 }}
                      transition={{ duration: 0.16 }}
                      className="absolute bottom-13 left-0 z-30 w-52 overflow-hidden rounded-2xl border border-[var(--app-border)] bg-[var(--app-surface)] p-1.5 shadow-pop"
                    >
                      {[
                        { label: 'Upload Image', icon: ImageIcon, onClick: () => imageInputRef.current?.click() },
                        { label: 'Upload Document', icon: FileText, onClick: () => docInputRef.current?.click() },
                        { label: 'Take Photo', icon: Camera, onClick: () => cameraInputRef.current?.click() },
                        { label: 'Attach File', icon: Paperclip, onClick: () => anyFileInputRef.current?.click() },
                      ].map((item) => (
                        <button
                          key={item.label}
                          type="button"
                          onClick={item.onClick}
                          className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left text-xs font-medium text-ink hover:bg-emerald/10 hover:text-agri transition-colors"
                        >
                          <item.icon className="h-4 w-4 shrink-0 text-agri" />
                          <span>{item.label}</span>
                        </button>
                      ))}
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>

              <textarea
                ref={inputRef}
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    dispatchChat(input)
                  }
                }}
                placeholder={isListening ? 'Listening… speak now' : copy.inputPlaceholder}
                className="!min-h-[40px] max-h-36 flex-1 resize-none border-none bg-transparent px-2 py-2 text-sm text-ink placeholder:text-ink-soft focus:outline-none"
              />

              {/* Voice Input Toggle */}
              <button
                type="button"
                onClick={toggleVoice}
                disabled={transcribing}
                title={isListening ? 'Stop listening' : 'Voice input'}
                aria-label="Voice input"
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition-colors ${
                  isListening
                    ? 'animate-pulse bg-danger text-white'
                    : 'text-ink-soft hover:bg-[var(--app-surface)] hover:text-agri'
                }`}
              >
                {isListening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>
              {isListening && (
                <span className="self-center px-1 text-[11px] font-semibold tabular-nums text-danger">
                  {Math.floor(recordSeconds / 60)}:{String(recordSeconds % 60).padStart(2, '0')}
                </span>
              )}

              {/* Send or Stop Generating Button */}
              {streaming ? (
                <button
                  type="button"
                  onClick={stopGeneration}
                  title={copy.stop}
                  aria-label={copy.stop}
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-danger text-white shadow-xs hover:brightness-110 transition-all"
                >
                  <Square className="h-4 w-4 fill-current" />
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={uploadingAttachment || (!input.trim() && pendingAttachments.length === 0)}
                  aria-label="Send message"
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-r from-emerald to-forest text-white shadow-xs transition-all disabled:opacity-45 btn-primary"
                >
                  <Send className="h-4 w-4" />
                </button>
              )}
            </form>
          </div>
        </div>
      </div>
    </div>
  )
}
