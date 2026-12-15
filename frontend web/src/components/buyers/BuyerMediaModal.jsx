import React, { useState, useRef } from 'react'
import {
  X, Upload, Image, Video, CheckCircle2, AlertCircle, FileText, Sparkles
} from 'lucide-react'
import { uploadBuyerMedia } from '../../services/buyerService.js'

export default function BuyerMediaModal({ buyer, user, onClose, onUploaded }) {
  const [selectedFile, setSelectedFile] = useState(null)
  const [previewUrl, setPreviewUrl] = useState(null)
  const [crop, setCrop] = useState(user?.currentCrop || buyer?.commodities?.[0] || 'Soybean')
  const [quantity, setQuantity] = useState('30 quintals')
  const [notes, setNotes] = useState('')
  const [uploading, setUploading] = useState(false)
  const [success, setSuccess] = useState(false)
  const [error, setError] = useState(null)

  const fileInputRef = useRef(null)
  const farmerPhone = user?.mobile || user?.phone || '9876543210'
  const farmerName = user?.name || 'Farmer'

  const handleFileChange = (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setSelectedFile(file)
    const url = URL.createObjectURL(file)
    setPreviewUrl({
      url,
      type: file.type.startsWith('video') ? 'video' : 'image',
      name: file.name,
      size: (file.size / (1024 * 1024)).toFixed(2)
    })
  }

  const handleUpload = async (e) => {
    e.preventDefault()
    if (!selectedFile) {
      setError('Please select a photo or video of your crop.')
      return
    }

    setUploading(true)
    setError(null)
    try {
      const formData = new FormData()
      formData.append('file', selectedFile)
      formData.append('farmer_phone', farmerPhone)
      formData.append('farmer_name', farmerName)
      formData.append('crop', crop)
      formData.append('quantity', quantity)
      formData.append('note', notes)

      const res = await uploadBuyerMedia(buyer.id, formData)
      setSuccess(true)
      setTimeout(() => {
        if (onUploaded) onUploaded(res)
        onClose()
      }, 1500)
    } catch (err) {
      console.error('Failed to upload media:', err)
      setError('Failed to share crop media. Please try again.')
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-sm animate-fade-in">
      <div className="relative w-full max-w-lg rounded-3xl bg-white p-6 shadow-2xl border border-slate-100">
        <div className="flex items-center justify-between pb-4 border-b border-slate-100">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700">
              <Upload className="h-5 w-5" />
            </span>
            <div>
              <h3 className="font-display font-bold text-slate-800 text-base">Send Crop Visuals to Dealer</h3>
              <p className="text-xs text-slate-500">{buyer.name}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-100 text-slate-400 hover:text-slate-600 transition"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {success ? (
          <div className="py-12 text-center">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-600 mb-3 animate-bounce">
              <CheckCircle2 className="h-8 w-8" />
            </div>
            <h4 className="font-display font-bold text-slate-800 text-lg">Crop Visuals Shared!</h4>
            <p className="text-xs text-slate-500 mt-1 max-w-xs mx-auto">
              {buyer.name} has received your crop sample. Direct chat is updated with your media.
            </p>
          </div>
        ) : (
          <form onSubmit={handleUpload} className="mt-4 space-y-4">
            {error && (
              <div className="rounded-xl bg-red-50 p-3 text-xs text-red-700 flex items-center gap-2">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Crop</label>
                <input
                  type="text"
                  value={crop}
                  onChange={(e) => setCrop(e.target.value)}
                  className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 text-slate-800 focus:border-emerald-500 focus:outline-none"
                  placeholder="e.g. Soybean, Cotton, Wheat"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Available Quantity</label>
                <input
                  type="text"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 text-slate-800 focus:border-emerald-500 focus:outline-none"
                  placeholder="e.g. 50 quintals"
                  required
                />
              </div>
            </div>

            {/* Media Picker / Preview */}
            <input
              type="file"
              ref={fileInputRef}
              accept="image/*,video/*"
              onChange={handleFileChange}
              className="hidden"
            />

            {previewUrl ? (
              <div className="relative rounded-2xl border border-slate-200 bg-slate-50 p-3 flex items-center gap-3">
                {previewUrl.type === 'video' ? (
                  <div className="h-20 w-28 bg-slate-900 rounded-xl flex items-center justify-center text-white">
                    <Video className="h-8 w-8 text-emerald-400" />
                  </div>
                ) : (
                  <img
                    src={previewUrl.url}
                    alt="Preview"
                    className="h-20 w-28 object-cover rounded-xl border"
                  />
                )}
                <div className="flex-1 min-w-0">
                  <span className="inline-block rounded-md bg-emerald-100 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-800 mb-1">
                    {previewUrl.type}
                  </span>
                  <p className="text-xs font-semibold text-slate-800 truncate">{previewUrl.name}</p>
                  <p className="text-[11px] text-slate-400">{previewUrl.size} MB</p>
                </div>
                <button
                  type="button"
                  onClick={() => { setSelectedFile(null); setPreviewUrl(null) }}
                  className="rounded-lg p-1.5 text-slate-400 hover:text-red-500 transition"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            ) : (
              <div
                onClick={() => fileInputRef.current?.click()}
                className="border-2 border-dashed border-slate-200 hover:border-emerald-500 rounded-2xl p-6 text-center cursor-pointer transition bg-slate-50/50 hover:bg-emerald-50/20 group"
              >
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-50 text-emerald-600 mb-2 group-hover:scale-110 transition">
                  <Image className="h-6 w-6" />
                </div>
                <p className="text-xs font-bold text-slate-700">Choose Produce Photo or Video</p>
                <p className="text-[11px] text-slate-400 mt-0.5">Capture grain luster, bagging condition, or pod moisture</p>
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Notes & Specifications (Optional)</label>
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={2}
                placeholder="Mention moisture percentage, packing type (gunny bags/loose), or pickup preference..."
                className="w-full text-xs rounded-xl border border-slate-200 p-2.5 text-slate-800 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div className="flex items-center justify-between pt-2">
              <span className="text-[11px] text-emerald-700 font-medium flex items-center gap-1">
                <Sparkles className="h-3 w-3" /> Dealer benchmark: {buyer.offeredRate}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="px-4 py-2 text-xs font-semibold text-slate-600 hover:text-slate-800 rounded-xl"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={uploading || !selectedFile}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50 shadow-sm transition"
                >
                  {uploading ? 'Sharing...' : 'Send Visuals to Buyer'}
                </button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
