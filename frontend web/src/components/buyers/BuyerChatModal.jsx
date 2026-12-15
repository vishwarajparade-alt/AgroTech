import React, { useState, useEffect, useRef } from 'react'
import {
  X, Send, Image, Video, Phone, CheckCircle2,
  Clock, ShieldCheck, DollarSign, Upload, AlertCircle, FileText
} from 'lucide-react'
import {
  fetchBuyerChat,
  sendBuyerMessage,
  uploadBuyerMedia,
  BUYERS_WS_URL,
  resolveBuyerMediaUrl
} from '../../services/buyerService.js'

export default function BuyerChatModal({ buyer, user, onClose }) {
  const [thread, setThread] = useState(null)
  const [loading, setLoading] = useState(true)
  const [inputText, setInputText] = useState('')
  const [proposedPrice, setProposedPrice] = useState('')
  const [sending, setSending] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [activeMediaTab, setActiveMediaTab] = useState(false)
  const [selectedFile, setSelectedFile] = useState(null)
  const [mediaPreview, setMediaPreview] = useState(null)
  const [cropQuantity, setCropQuantity] = useState('25 quintals')
  const [mediaNote, setMediaNote] = useState('')
  const [statusMessage, setStatusMessage] = useState(null)
  const [wsConnected, setWsConnected] = useState(false)

  const messagesEndRef = useRef(null)
  const fileInputRef = useRef(null)

  const farmerPhone = user?.mobile || user?.phone || '9876543210'
  const farmerName = user?.name || 'Farmer'
  const currentCrop = user?.currentCrop || buyer?.commodities?.[0] || 'Produce'

  useEffect(() => {
    let mounted = true
    async function load() {
      if (!buyer?.id) return
      setLoading(true)
      try {
        const data = await fetchBuyerChat(buyer.id, farmerPhone)
        if (mounted) setThread(data)
      } catch (err) {
        console.error('Failed to load chat:', err)
        if (mounted) setStatusMessage({ type: 'error', text: 'Could not reach live buyer server.' })
      } finally {
        if (mounted) setLoading(false)
      }
    }
    load()
    return () => { mounted = false }
  }, [buyer?.id, farmerPhone])

  // Real-time WebSocket subscription for incoming buyer replies
  useEffect(() => {
    if (!buyer?.id) return undefined
    let active = true
    let ws = null
    let reconnectTimer = null
    let fallbackPoll = null

    const connect = () => {
      if (!active) return
      try {
        ws = new WebSocket(BUYERS_WS_URL)
        ws.onopen = () => {
          if (active) setWsConnected(true)
        }
        ws.onmessage = (event) => {
          try {
            const payload = JSON.parse(event.data)
            if (
              payload?.type === 'thread_updated' &&
              payload.buyerId === buyer.id &&
              payload.farmerPhone === farmerPhone &&
              payload.thread &&
              active
            ) {
              setThread(payload.thread)
            }
          } catch {}
        }
        ws.onclose = () => {
          if (!active) return
          setWsConnected(false)
          reconnectTimer = setTimeout(connect, 3000)
        }
        ws.onerror = () => {
          if (active) setWsConnected(false)
        }
      } catch {
        if (active) setWsConnected(false)
      }
    }

    connect()
    fallbackPoll = setInterval(async () => {
      if (!active) return
      try {
        const latest = await fetchBuyerChat(buyer.id, farmerPhone)
        if (active) setThread(latest)
      } catch {}
    }, 5000)

    return () => {
      active = false
      clearTimeout(reconnectTimer)
      clearInterval(fallbackPoll)
      try { ws?.close() } catch {}
    }
  }, [buyer?.id, farmerPhone])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [thread?.messages, activeMediaTab])

  const handleSendMessage = async (e) => {
    e?.preventDefault()
    if (!inputText.trim() && !proposedPrice) return

    setSending(true)
    try {
      const priceVal = proposedPrice ? parseFloat(proposedPrice) : null
      const updated = await sendBuyerMessage(buyer.id, {
        farmerPhone,
        farmerName,
        crop: currentCrop,
        quantity: cropQuantity,
        text: inputText.trim() || `I am offering ${cropQuantity} of ${currentCrop} at ₹${priceVal}/${buyer.unit || 'quintal'}.`,
        proposedPrice: priceVal
      })
      setThread(updated)
      setInputText('')
      setProposedPrice('')
    } catch (err) {
      console.error('Send error:', err)
      setStatusMessage({ type: 'error', text: 'Failed to send message.' })
    } finally {
      setSending(false)
    }
  }

  const handleFileChange = (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setSelectedFile(file)
    const previewUrl = URL.createObjectURL(file)
    setMediaPreview({
      url: previewUrl,
      type: file.type.startsWith('video') ? 'video' : 'image',
      name: file.name
    })
  }

  const handleUploadMedia = async (e) => {
    e?.preventDefault()
    if (!selectedFile) return

    setUploading(true)
    setStatusMessage(null)
    try {
      const formData = new FormData()
      formData.append('file', selectedFile)
      formData.append('farmer_phone', farmerPhone)
      formData.append('farmer_name', farmerName)
      formData.append('crop', currentCrop)
      formData.append('quantity', cropQuantity)
      formData.append('note', mediaNote)

      const res = await uploadBuyerMedia(buyer.id, formData)
      if (res.thread) {
        setThread(res.thread)
      }
      setSelectedFile(null)
      setMediaPreview(null)
      setMediaNote('')
      setActiveMediaTab(false)
      setStatusMessage({ type: 'success', text: 'Crop media shared successfully!' })
      setTimeout(() => setStatusMessage(null), 4000)
    } catch (err) {
      console.error('Upload error:', err)
      setStatusMessage({ type: 'error', text: 'Media upload failed. Please try again.' })
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-3 sm:p-4 backdrop-blur-sm animate-fade-in">
      <div className="relative flex h-[90vh] max-h-[720px] w-full max-w-2xl flex-col rounded-3xl bg-white shadow-2xl border border-slate-100 overflow-hidden">
        
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50/80 px-5 py-3.5 backdrop-blur">
          <div className="flex items-center gap-3">
            <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl font-bold text-base shadow-sm ${
              buyer.type === 'export_import' ? 'bg-gradient-to-tr from-sky-600 to-indigo-600 text-white' : 'bg-gradient-to-tr from-emerald-600 to-teal-600 text-white'
            }`}>
              {buyer.type === 'export_import' ? '🌐' : '🏪'}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-display font-bold text-slate-800 text-base leading-tight">
                  {buyer.name}
                </h3>
                {buyer.verified && (
                  <span className="flex items-center gap-0.5 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 border border-emerald-200">
                    <ShieldCheck className="h-3 w-3" /> Verified {buyer.type === 'export_import' ? 'Exporter' : 'Dealer'}
                  </span>
                )}
                <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold border ${
                  wsConnected
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : 'bg-amber-50 text-amber-700 border-amber-200'
                }`}>
                  <span className={`h-1.5 w-1.5 rounded-full ${wsConnected ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'}`} />
                  {wsConnected ? 'Live' : 'Syncing'}
                </span>
              </div>
              <p className="text-xs text-slate-500 mt-0.5 flex items-center gap-2">
                <span>{buyer.location}</span>
                <span>•</span>
                <span className="font-medium text-emerald-600">Rate: {buyer.offeredRate}</span>
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <a
              href={`tel:${buyer.phone}`}
              className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-100 text-slate-700 hover:bg-emerald-50 hover:text-emerald-700 transition"
              title="Call Dealer"
            >
              <Phone className="h-4 w-4" />
            </a>
            <button
              onClick={onClose}
              className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-100 text-slate-500 hover:bg-slate-200 hover:text-slate-800 transition"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Status Alerts */}
        {statusMessage && (
          <div className={`px-4 py-2 text-xs font-medium flex items-center justify-between ${
            statusMessage.type === 'success' ? 'bg-emerald-100 text-emerald-800' : 'bg-red-100 text-red-800'
          }`}>
            <span>{statusMessage.text}</span>
            <button onClick={() => setStatusMessage(null)} className="font-bold ml-2">×</button>
          </div>
        )}

        {/* Main Content Area */}
        <div className="flex-1 overflow-y-auto p-4 space-y-3.5 bg-slate-50/50">
          {loading ? (
            <div className="flex h-full items-center justify-center text-sm text-slate-400">
              <Clock className="h-4 w-4 animate-spin mr-2" /> Connecting with dealer desk...
            </div>
          ) : (
            <>
              {/* Negotiation Status Banner */}
              <div className="rounded-2xl border border-indigo-100 bg-indigo-50/70 p-3 flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs text-indigo-900">
                  <span className="flex h-6 w-6 items-center justify-center rounded-full bg-indigo-200 font-bold text-indigo-800 text-[10px]">
                    ₹
                  </span>
                  <div>
                    <span className="font-semibold">Selling: {currentCrop}</span>
                    <span className="text-slate-600 ml-2">Dealer benchmark: {buyer.offeredRate}</span>
                    {thread?.offer?.status && thread.offer.status !== 'pending' && (
                      <span className={`ml-2 inline-block rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                        thread.offer.status === 'accepted'
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-indigo-100 text-indigo-800'
                      }`}>
                        {thread.offer.status === 'accepted' && thread.offer.confirmedPrice
                          ? `Accepted @ ₹${thread.offer.confirmedPrice}`
                          : thread.offer.status === 'counter_offered' && thread.offer.counterPrice
                          ? `Counter @ ₹${thread.offer.counterPrice}`
                          : thread.offer.status.replace(/_/g, ' ')}
                      </span>
                    )}
                  </div>
                </div>
                <button
                  onClick={() => setActiveMediaTab(!activeMediaTab)}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold transition shadow-sm ${
                    activeMediaTab ? 'bg-slate-800 text-white' : 'bg-white text-indigo-700 border border-indigo-200 hover:bg-indigo-50'
                  }`}
                >
                  <Upload className="h-3.5 w-3.5" /> {activeMediaTab ? 'Hide Uploader' : 'Share Photo/Video'}
                </button>
              </div>

              {/* Collapsible Photo/Video Upload Form */}
              {activeMediaTab && (
                <div className="rounded-2xl border border-emerald-200 bg-white p-4 shadow-sm animate-fade-in space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-emerald-800 flex items-center gap-1.5">
                      <Image className="h-4 w-4 text-emerald-600" /> Upload Crop Photos / Video for Quotation
                    </h4>
                    <span className="text-[11px] text-slate-500">Supports JPG, PNG, MP4 video</span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="text-[11px] font-semibold text-slate-600 block mb-1">Quantity to Sell</label>
                      <input
                        type="text"
                        value={cropQuantity}
                        onChange={(e) => setCropQuantity(e.target.value)}
                        placeholder="e.g. 50 quintals, 2 tons"
                        className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 focus:border-emerald-500 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] font-semibold text-slate-600 block mb-1">Crop Variety / Grade</label>
                      <input
                        type="text"
                        defaultValue={`${currentCrop} (Cleaned / Sun-dried)`}
                        className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 focus:border-emerald-500 focus:outline-none bg-slate-50"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="text-[11px] font-semibold text-slate-600 block mb-1">Short Note / Quality Details</label>
                    <input
                      type="text"
                      value={mediaNote}
                      onChange={(e) => setMediaNote(e.target.value)}
                      placeholder="e.g. 10% moisture, bold uniform grain, ready for immediate loading."
                      className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 focus:border-emerald-500 focus:outline-none"
                    />
                  </div>

                  {/* File Selector */}
                  <input
                    type="file"
                    ref={fileInputRef}
                    accept="image/*,video/*"
                    onChange={handleFileChange}
                    className="hidden"
                  />

                  {mediaPreview ? (
                    <div className="relative rounded-xl border border-slate-200 bg-slate-50 p-2 flex items-center gap-3">
                      {mediaPreview.type === 'video' ? (
                        <div className="h-16 w-24 bg-black rounded-lg flex items-center justify-center text-white text-xs">
                          <Video className="h-6 w-6 text-emerald-400" />
                        </div>
                      ) : (
                        <img
                          src={mediaPreview.url}
                          alt="Crop preview"
                          className="h-16 w-24 object-cover rounded-lg border"
                        />
                      )}
                      <div className="flex-1 min-w-0">
                        <p className="text-xs font-semibold text-slate-700 truncate">{mediaPreview.name}</p>
                        <p className="text-[10px] text-slate-500 capitalize">{mediaPreview.type} ready to attach</p>
                      </div>
                      <button
                        onClick={() => { setSelectedFile(null); setMediaPreview(null) }}
                        className="text-slate-400 hover:text-red-500 text-xs px-2 py-1"
                      >
                        Remove
                      </button>
                    </div>
                  ) : (
                    <div
                      onClick={() => fileInputRef.current?.click()}
                      className="border-2 border-dashed border-slate-200 hover:border-emerald-400 rounded-xl p-4 text-center cursor-pointer transition bg-slate-50/50 hover:bg-emerald-50/30"
                    >
                      <div className="flex justify-center gap-2 mb-1 text-emerald-600">
                        <Image className="h-5 w-5" />
                        <Video className="h-5 w-5" />
                      </div>
                      <p className="text-xs font-semibold text-slate-700">Click to choose Crop Photo or Video</p>
                      <p className="text-[10px] text-slate-400 mt-0.5">High-res photos help dealers offer 5-10% higher bids</p>
                    </div>
                  )}

                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => setActiveMediaTab(false)}
                      className="px-3 py-1.5 text-xs text-slate-600 hover:text-slate-800"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      onClick={handleUploadMedia}
                      disabled={!selectedFile || uploading}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50 shadow-sm"
                    >
                      {uploading ? (
                        <>Uploading...</>
                      ) : (
                        <>
                          <Send className="h-3.5 w-3.5" /> Send Produce Visuals
                        </>
                      )}
                    </button>
                  </div>
                </div>
              )}

              {/* Chat Thread Messages */}
              {thread?.messages?.map((msg) => {
                const isFarmer = msg.sender === 'farmer'
                return (
                  <div
                    key={msg.id}
                    className={`flex flex-col ${isFarmer ? 'items-end' : 'items-start'}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-2xl px-4 py-3 shadow-xs ${
                        isFarmer
                          ? 'bg-gradient-to-r from-emerald-600 to-teal-600 text-white rounded-br-xs'
                          : 'bg-white border border-slate-200 text-slate-800 rounded-bl-xs'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-3 text-[10px] opacity-75 mb-1">
                        <span className="font-semibold">{msg.senderName}</span>
                        <span>
                          {msg.timestamp ? new Date(msg.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''}
                        </span>
                      </div>

                      {/* Attached Media Display */}
                      {msg.media && (
                        <div className="my-2 rounded-xl overflow-hidden border border-black/10 bg-black/5 p-1.5">
                          {msg.media.type === 'video' ? (
                            <video
                              src={resolveBuyerMediaUrl(msg.media.url)}
                              controls
                              className="max-h-52 w-full rounded-lg object-contain bg-black"
                            />
                          ) : (
                            <img
                              src={resolveBuyerMediaUrl(msg.media.url)}
                              alt="Crop lot"
                              className="max-h-52 w-full rounded-lg object-cover"
                            />
                          )}
                          <div className={`mt-1 text-[11px] px-1 flex items-center justify-between ${isFarmer ? 'text-emerald-100' : 'text-slate-600'}`}>
                            <span>📦 Lot: {msg.media.crop} ({msg.media.quantity})</span>
                            <span className="uppercase text-[9px] font-bold tracking-wider">{msg.media.type}</span>
                          </div>
                        </div>
                      )}

                      <p className="text-xs sm:text-sm leading-relaxed whitespace-pre-wrap">{msg.text}</p>

                      {msg.proposedPrice && (
                        <div className={`mt-2 inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-bold ${
                          isFarmer ? 'bg-white/20 text-white' : 'bg-emerald-50 text-emerald-800'
                        }`}>
                          <DollarSign className="h-3 w-3" />
                          Quoted Price: ₹{msg.proposedPrice}/{buyer.unit || 'quintal'}
                        </div>
                      )}
                    </div>
                  </div>
                )
              })}
              <div ref={messagesEndRef} />
            </>
          )}
        </div>

        {/* Input Bar */}
        <form onSubmit={handleSendMessage} className="border-t border-slate-100 bg-white p-3 space-y-2">
          {/* Quick Counter-Bid Pill Bar */}
          <div className="flex items-center gap-2 overflow-x-auto pb-1 text-xs">
            <span className="text-[11px] font-semibold text-slate-500 whitespace-nowrap">Counter-Offer:</span>
            <div className="flex items-center gap-1.5">
              <span className="text-slate-400 font-semibold">₹</span>
              <input
                type="number"
                value={proposedPrice}
                onChange={(e) => setProposedPrice(e.target.value)}
                placeholder={buyer.rateValue ? `${buyer.rateValue}` : 'Rate/q'}
                className="w-24 rounded-lg border border-slate-200 px-2 py-1 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none"
              />
              <span className="text-[11px] text-slate-500">/{buyer.unit || 'q'}</span>
            </div>
            <button
              type="button"
              onClick={() => setActiveMediaTab(true)}
              className="ml-auto inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 hover:text-emerald-800 bg-emerald-50 px-2.5 py-1 rounded-lg border border-emerald-200"
            >
              <Image className="h-3 w-3" /> Attach Crop Visuals
            </button>
          </div>

          <div className="flex items-center gap-2">
            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="Ask about rate, delivery slot, packaging, or payment terms..."
              className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2.5 text-xs sm:text-sm text-slate-800 placeholder-slate-400 focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending || (!inputText.trim() && !proposedPrice)}
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-40 transition shadow-sm"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </form>

      </div>
    </div>
  )
}
