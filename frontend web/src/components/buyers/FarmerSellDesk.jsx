import React, { useState, useRef } from 'react'
import {
  Upload, Image, Video, Send, MessageCircle, DollarSign,
  Sparkles, CheckCircle2, ShieldCheck, FileText, X, AlertCircle
} from 'lucide-react'
import { uploadBuyerMedia, sendBuyerMessage } from '../../services/buyerService.js'

export default function FarmerSellDesk({ buyers, user, onOpenBuyerChat }) {
  const [selectedCrop, setSelectedCrop] = useState(user?.currentCrop || 'Banana')
  const [lotQuantity, setLotQuantity] = useState('25 quintals')
  const [expectedPrice, setExpectedPrice] = useState('')
  const [notes, setNotes] = useState('')
  const [selectedDealerId, setSelectedDealerId] = useState(buyers?.[0]?.id || '')
  
  // Media state
  const [selectedFile, setSelectedFile] = useState(null)
  const [preview, setPreview] = useState(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [submittedSuccess, setSubmittedSuccess] = useState(false)
  const [errorMsg, setErrorMsg] = useState(null)

  const fileInputRef = useRef(null)
  const farmerPhone = user?.mobile || user?.phone || '9876543210'
  const farmerName = user?.name || 'Farmer'

  // Sync selectedDealerId if buyers change
  React.useEffect(() => {
    if (buyers?.length && !selectedDealerId) {
      setSelectedDealerId(buyers[0].id)
    }
  }, [buyers, selectedDealerId])

  const targetBuyer = buyers?.find(b => b.id === selectedDealerId) || buyers?.[0]

  const handleFileChange = (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setSelectedFile(file)
    const url = URL.createObjectURL(file)
    setPreview({
      url,
      type: file.type.startsWith('video') ? 'video' : 'image',
      name: file.name,
      size: (file.size / (1024 * 1024)).toFixed(2)
    })
  }

  const handleFarmerSubmit = async (e) => {
    e.preventDefault()
    if (!targetBuyer) return

    setIsSubmitting(true)
    setErrorMsg(null)

    try {
      let uploadResult = null
      if (selectedFile) {
        const formData = new FormData()
        formData.append('file', selectedFile)
        formData.append('farmer_phone', farmerPhone)
        formData.append('farmer_name', farmerName)
        formData.append('crop', selectedCrop)
        formData.append('quantity', lotQuantity)
        formData.append('note', notes || `Looking to sell ${lotQuantity} of ${selectedCrop}.`)

        uploadResult = await uploadBuyerMedia(targetBuyer.id, formData)
      }

      // If price was also provided or text note, send proposition
      if (expectedPrice || notes || !selectedFile) {
        const priceVal = expectedPrice ? parseFloat(expectedPrice) : null
        await sendBuyerMessage(targetBuyer.id, {
          farmerPhone,
          farmerName,
          crop: selectedCrop,
          quantity: lotQuantity,
          text: notes ? `${notes} (Quoted: ₹${priceVal || 'N/A'}/${targetBuyer.unit || 'quintal'})` : `Inquiring for ${lotQuantity} of ${selectedCrop} at target rate ₹${priceVal || 'Market Rate'}.`,
          proposedPrice: priceVal
        })
      }

      setSubmittedSuccess(true)
      setTimeout(() => {
        setSubmittedSuccess(false)
        if (onOpenBuyerChat) {
          onOpenBuyerChat(targetBuyer)
        }
      }, 1400)
    } catch (err) {
      console.error('Submission failed:', err)
      setErrorMsg('Could not deliver produce visuals to dealer. Please try again.')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="relative overflow-hidden rounded-3xl border border-emerald-200/90 bg-gradient-to-br from-emerald-500/10 via-teal-500/5 to-white p-5 sm:p-7 shadow-sm">
      <div className="flex flex-col lg:flex-row items-start justify-between gap-6">
        
        {/* Left Form: Direct Media Upload & Offer Submission */}
        <div className="w-full lg:w-7/12 space-y-4">
          <div className="flex items-center gap-2.5">
            <span className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-tr from-emerald-600 to-teal-600 text-white shadow-sm font-bold text-lg">
              📸
            </span>
            <div>
              <h3 className="font-display font-bold text-slate-800 text-base sm:text-lg">
                Sell Produce Direct: Upload Photo / Video & Chat With Dealers
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Share crop condition, moisture, and bagging details to receive instant quotations from local mandis and exporters.
              </p>
            </div>
          </div>

          {submittedSuccess ? (
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/80 p-6 text-center animate-fade-in">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-100 text-emerald-600 mb-2 animate-bounce">
                <CheckCircle2 className="h-7 w-7" />
              </div>
              <h4 className="font-display font-bold text-emerald-950 text-base">Crop Visuals & Inquiry Sent!</h4>
              <p className="text-xs text-emerald-800 mt-1">
                Opening direct live chat room with <strong>{targetBuyer?.name}</strong>...
              </p>
            </div>
          ) : (
            <form onSubmit={handleFarmerSubmit} className="space-y-3.5">
              {errorMsg && (
                <div className="rounded-xl bg-red-50 p-2.5 text-xs text-red-700 flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 shrink-0" />
                  <span>{errorMsg}</span>
                </div>
              )}

              {/* Form Row 1: Target Dealer & Crop */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-600 mb-1">
                    Select Dealer to Contact
                  </label>
                  <select
                    value={selectedDealerId}
                    onChange={(e) => setSelectedDealerId(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none shadow-xs"
                  >
                    {buyers?.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.type === 'export_import' ? '🌐 [Exporter] ' : '🏪 [Local APMC] '} {b.name} ({b.offeredRate})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-600 mb-1">
                    Crop / Produce to Sell
                  </label>
                  <input
                    type="text"
                    value={selectedCrop}
                    onChange={(e) => setSelectedCrop(e.target.value)}
                    placeholder="e.g. Banana, Soybean, Onion, Wheat"
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none shadow-xs"
                    required
                  />
                </div>
              </div>

              {/* Form Row 2: Lot Quantity & Target Rate */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-600 mb-1">
                    Available Lot Quantity
                  </label>
                  <input
                    type="text"
                    value={lotQuantity}
                    onChange={(e) => setLotQuantity(e.target.value)}
                    placeholder="e.g. 50 quintals, 2 truckloads"
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none shadow-xs"
                    required
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-600 mb-1">
                    Target Asking Rate (₹ / Quintal)
                  </label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 font-bold text-xs">₹</span>
                    <input
                      type="number"
                      value={expectedPrice}
                      onChange={(e) => setExpectedPrice(e.target.value)}
                      placeholder={targetBuyer?.rateValue ? `${targetBuyer.rateValue}` : 'Rate/quintal'}
                      className="w-full rounded-xl border border-slate-200 bg-white pl-7 pr-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none shadow-xs"
                    />
                  </div>
                </div>
              </div>

              {/* Media File Upload Box */}
              <div>
                <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-600 mb-1">
                  Crop Photos or Video Clip (Recommended)
                </label>
                <input
                  type="file"
                  ref={fileInputRef}
                  accept="image/*,video/*"
                  onChange={handleFileChange}
                  className="hidden"
                />

                {preview ? (
                  <div className="relative rounded-2xl border border-emerald-200 bg-white p-3 flex items-center gap-3 shadow-xs">
                    {preview.type === 'video' ? (
                      <div className="h-16 w-24 bg-slate-900 rounded-xl flex items-center justify-center text-white">
                        <Video className="h-7 w-7 text-emerald-400" />
                      </div>
                    ) : (
                      <img
                        src={preview.url}
                        alt="Preview"
                        className="h-16 w-24 object-cover rounded-xl border border-slate-200"
                      />
                    )}
                    <div className="flex-1 min-w-0">
                      <span className="inline-block rounded-md bg-emerald-100 px-2 py-0.5 text-[9px] font-bold uppercase text-emerald-800">
                        {preview.type} attached
                      </span>
                      <p className="text-xs font-semibold text-slate-800 truncate">{preview.name}</p>
                      <p className="text-[10px] text-slate-400">{preview.size} MB</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => { setSelectedFile(null); setPreview(null) }}
                      className="rounded-lg p-1.5 text-slate-400 hover:text-red-500"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                ) : (
                  <div
                    onClick={() => fileInputRef.current?.click()}
                    className="border-2 border-dashed border-emerald-300 hover:border-emerald-500 rounded-2xl p-4 text-center cursor-pointer transition bg-white/70 hover:bg-emerald-50/50"
                  >
                    <div className="flex justify-center items-center gap-2 mb-1 text-emerald-600">
                      <Image className="h-5 w-5" />
                      <Video className="h-5 w-5" />
                    </div>
                    <p className="text-xs font-bold text-slate-700">Click to Upload Crop Photos or 15-Sec Video</p>
                    <p className="text-[10px] text-slate-400 mt-0.5">Captures peel color, grading & moisture for higher dealer quotation</p>
                  </div>
                )}
              </div>

              {/* Notes */}
              <div>
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Optional note: e.g. G9 Banana, ready harvest in 4 days, sun-dried..."
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 focus:border-emerald-500 focus:outline-none shadow-xs"
                />
              </div>

              {/* Submit CTA */}
              <div className="flex items-center justify-between pt-1">
                <span className="text-[11px] font-semibold text-slate-500 flex items-center gap-1">
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" /> Connects directly to dealer desk
                </span>

                <div className="flex gap-2">
                  {targetBuyer && (
                    <button
                      type="button"
                      onClick={() => onOpenBuyerChat && onOpenBuyerChat(targetBuyer)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50 shadow-xs"
                    >
                      <MessageCircle className="h-3.5 w-3.5 text-emerald-600" /> Open Chat Room
                    </button>
                  )}

                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-5 py-2 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-50 shadow-sm transition"
                  >
                    {isSubmitting ? 'Delivering...' : (
                      <>
                        <Send className="h-3.5 w-3.5" /> Send Visuals & Start Negotiation
                      </>
                    )}
                  </button>
                </div>
              </div>
            </form>
          )}
        </div>

        {/* Right Info Box: Current Dealer Live Snapshot */}
        <div className="w-full lg:w-5/12 flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <div>
            <div className="flex items-center justify-between text-xs pb-3 border-b border-slate-100">
              <span className="font-bold text-slate-400 uppercase tracking-wider text-[10px]">Selected Buyer Preview</span>
              <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                targetBuyer?.type === 'export_import' ? 'bg-sky-100 text-sky-800' : 'bg-emerald-100 text-emerald-800'
              }`}>
                {targetBuyer?.type === 'export_import' ? 'Export Desk' : 'Local APMC'}
              </span>
            </div>

            <div className="mt-3">
              <h4 className="font-display font-bold text-slate-800 text-base leading-snug">
                {targetBuyer?.name}
              </h4>
              <p className="text-xs text-slate-500 mt-0.5">{targetBuyer?.location}</p>
              
              <div className="mt-3 rounded-xl bg-slate-50 p-3 border border-slate-100">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block">Offer Rate</span>
                <span className="font-display font-extrabold text-xl text-emerald-700">
                  {targetBuyer?.offeredRate}
                </span>
                <span className="text-[11px] text-slate-500 block mt-0.5">
                  Payment: {targetBuyer?.paymentTerms}
                </span>
              </div>
            </div>

            <div className="mt-3 space-y-1.5 text-xs text-slate-600">
              <p className="flex items-center justify-between">
                <span className="text-slate-400">License:</span>
                <span className="font-semibold">{targetBuyer?.licenseNo}</span>
              </p>
              <p className="flex items-center justify-between">
                <span className="text-slate-400">Phone:</span>
                <a href={`tel:${targetBuyer?.phone}`} className="font-semibold text-emerald-700 hover:underline">
                  {targetBuyer?.phone}
                </a>
              </p>
              <p className="flex items-center justify-between">
                <span className="text-slate-400">Contact:</span>
                <span className="font-semibold">{targetBuyer?.contactPerson}</span>
              </p>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs">
            <span className="text-emerald-700 font-semibold flex items-center gap-1">
              <Sparkles className="h-3.5 w-3.5" /> High demand for {selectedCrop}
            </span>
            <button
              type="button"
              onClick={() => onOpenBuyerChat && onOpenBuyerChat(targetBuyer)}
              className="text-xs font-bold text-indigo-700 hover:text-indigo-800 underline"
            >
              Chat Directly →
            </button>
          </div>
        </div>

      </div>
    </div>
  )
}
