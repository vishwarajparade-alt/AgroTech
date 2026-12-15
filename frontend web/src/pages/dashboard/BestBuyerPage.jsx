import React, { useState, useEffect } from 'react'
import {
  ExternalLink, MapPin, Store, UsersRound, Building2,
  Globe, MessageCircle, Image, Video, Filter, Search, CheckCircle2,
  PhoneCall, ShieldCheck, Sparkles, ArrowRight
} from 'lucide-react'
import SectionHeader from '../../components/shared/SectionHeader.jsx'
import GlassCard from '../../components/shared/GlassCard.jsx'
import { useAuth } from '../../context/AuthContext.jsx'
import { useLanguage } from '../../context/LanguageContext.jsx'
import { fetchBuyers, BUYER_PORTAL_URL } from '../../services/buyerService.js'
import BuyerCard from '../../components/buyers/BuyerCard.jsx'
import BuyerChatModal from '../../components/buyers/BuyerChatModal.jsx'
import BuyerMediaModal from '../../components/buyers/BuyerMediaModal.jsx'
import FarmerSellDesk from '../../components/buyers/FarmerSellDesk.jsx'

const OFFICIAL_CHANNELS = [
  {
    title: 'e-NAM Agricultural Portal',
    description: 'National agriculture market facilitating transparent unified online price discovery and inter-state bidding.',
    url: 'https://enam.gov.in/',
    label: 'Open e-NAM',
  },
  {
    title: 'AGMARKNET Daily Mandi Prices',
    description: 'Check official wholesale minimum, maximum, and modal price bulletins across all registered APMCs.',
    url: 'https://agmarknet.gov.in/',
    label: 'Open AGMARKNET',
  },
  {
    title: 'APEDA Agri-Exchange Portal',
    description: 'Agricultural & Processed Food Products Export Development Authority standards and trade connects.',
    url: 'https://apeda.gov.in/',
    label: 'Open APEDA',
  }
]

export default function BestBuyerPage() {
  const { user } = useAuth()
  const { lang } = useLanguage()

  const [activeTab, setActiveTab] = useState('all') // 'all', 'local', 'export_import'
  const [buyers, setBuyers] = useState([])
  const [loading, setLoading] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedCrop, setSelectedCrop] = useState('')

  // Modals state
  const [chatBuyer, setChatBuyer] = useState(null)
  const [mediaBuyer, setMediaBuyer] = useState(null)

  const farmerCrop = user?.currentCrop || 'Produce'
  const location = [user?.district, user?.state].filter(Boolean).join(', ') || 'Solapur, Maharashtra'

  useEffect(() => {
    let mounted = true
    async function load() {
      setLoading(true)
      try {
        const data = await fetchBuyers(activeTab, selectedCrop)
        if (mounted) setBuyers(data)
      } catch (err) {
        console.error('Error loading buyers:', err)
      } finally {
        if (mounted) setLoading(false)
      }
    }
    load()
    return () => { mounted = false }
  }, [activeTab, selectedCrop])

  // Filter based on search query
  const filteredBuyers = buyers.filter((buyer) => {
    if (!searchQuery.trim()) return true
    const q = searchQuery.toLowerCase()
    return (
      buyer.name.toLowerCase().includes(q) ||
      buyer.location.toLowerCase().includes(q) ||
      buyer.subtype.toLowerCase().includes(q) ||
      buyer.commodities.some((c) => c.toLowerCase().includes(q))
    )
  })

  return (
    <div className="space-y-6 pb-16">
      {/* Page Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <SectionHeader
          eyebrow="Marketplace & Trade Connect"
          title="Best Buyers & Verified Dealer Network"
          description={`Connect directly with licensed APMC local dealers and registered Export-Import companies offering competitive farm-gate rates for ${farmerCrop} in ${location}.`}
        />
        <a
          href={BUYER_PORTAL_URL}
          target="_blank"
          rel="noreferrer"
          className="inline-flex shrink-0 items-center gap-2 self-start sm:self-auto rounded-2xl border border-emerald-200 bg-white px-4 py-2.5 text-xs font-bold text-emerald-800 shadow-xs hover:bg-emerald-50 transition"
        >
          <span>Open Live Buyer Portal (HTML)</span>
          <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </div>

      {/* FARMER SELL DESK: Direct Photo/Video Upload & Chat with Dealers */}
      <FarmerSellDesk
        buyers={buyers}
        user={user}
        onOpenBuyerChat={(buyer) => setChatBuyer(buyer)}
      />

      {/* Dealer Category Filter Tabs Bar */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between pt-2">
        <div className="inline-flex rounded-2xl bg-slate-100 p-1.5 border border-slate-200">
          <button
            onClick={() => setActiveTab('all')}
            className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition ${
              activeTab === 'all'
                ? 'bg-white text-slate-800 shadow-sm'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <span>All Buyers</span>
            <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[10px]">{buyers.length}</span>
          </button>

          <button
            onClick={() => setActiveTab('local')}
            className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition ${
              activeTab === 'local'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Building2 className="h-3.5 w-3.5" />
            <span>Local Dealers & Mandi APMC</span>
          </button>

          <button
            onClick={() => setActiveTab('export_import')}
            className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition ${
              activeTab === 'export_import'
                ? 'bg-sky-600 text-white shadow-sm'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Globe className="h-3.5 w-3.5" />
            <span>Export & Import Dealers</span>
            <span className={`rounded-full px-1.5 py-0.5 text-[9px] font-bold ${
              activeTab === 'export_import' ? 'bg-white text-sky-700' : 'bg-sky-100 text-sky-800'
            }`}>
              +15% Rate
            </span>
          </button>
        </div>

        {/* Search Input */}
        <div className="relative w-full sm:w-72">
          <Search className="absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search crop, dealer name, or mandi..."
            className="w-full rounded-2xl border border-slate-200 bg-white pl-9 pr-4 py-2 text-xs text-slate-800 placeholder-slate-400 focus:border-emerald-500 focus:outline-none shadow-xs"
          />
        </div>
      </div>

      {/* Buyers Grid */}
      {loading ? (
        <div className="py-16 text-center">
          <div className="inline-block h-8 w-8 animate-spin rounded-full border-4 border-emerald-500 border-t-transparent" />
          <p className="mt-3 text-xs font-semibold text-slate-500">Loading verified dealers...</p>
        </div>
      ) : filteredBuyers.length === 0 ? (
        <div className="rounded-3xl border border-slate-200 bg-white p-12 text-center">
          <p className="text-sm font-semibold text-slate-700">No buyers found matching your criteria</p>
          <p className="text-xs text-slate-400 mt-1">Try resetting search filters.</p>
          <button
            onClick={() => { setSearchQuery(''); setActiveTab('all'); setSelectedCrop('') }}
            className="mt-4 rounded-xl bg-slate-100 px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-200"
          >
            Show All Dealers
          </button>
        </div>
      ) : (
        <div className="grid gap-5 md:grid-cols-2">
          {filteredBuyers.map((buyer) => (
            <BuyerCard
              key={buyer.id}
              buyer={buyer}
              onOpenChat={(b) => setChatBuyer(b)}
              onOpenMedia={(b) => setMediaBuyer(b)}
            />
          ))}
        </div>
      )}

      {/* Official Safety & Transparency Channels */}
      <div className="space-y-4 pt-4">
        <h3 className="font-display font-bold text-slate-800 text-base flex items-center gap-2">
          <Store className="h-4 w-4 text-emerald-600" /> Official Mandi & Export Portals
        </h3>
        <div className="grid gap-4 md:grid-cols-3">
          {OFFICIAL_CHANNELS.map((channel) => (
            <GlassCard key={channel.title} className="p-4 flex flex-col justify-between">
              <div>
                <h4 className="font-display text-sm font-bold text-slate-800">{channel.title}</h4>
                <p className="mt-1 text-xs text-slate-500 leading-relaxed">{channel.description}</p>
              </div>
              <a
                href={channel.url}
                target="_blank"
                rel="noreferrer"
                className="mt-4 inline-flex items-center gap-1.5 text-xs font-bold text-emerald-700 hover:text-emerald-800"
              >
                {channel.label} <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </GlassCard>
          ))}
        </div>
      </div>

      {/* Selling Guidelines Card */}
      <GlassCard className="p-5 sm:p-6 border border-slate-200/80">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700">
            <UsersRound className="h-5 w-5" />
          </span>
          <div>
            <h2 className="font-display text-base font-bold text-slate-800">Best Practices for Farmer Direct Selling</h2>
            <ul className="mt-3 grid gap-2 sm:grid-cols-2 text-xs leading-relaxed text-slate-600">
              <li className="flex items-start gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                <span>Upload clean photos and short video clips showing calibration, color, and moisture.</span>
              </li>
              <li className="flex items-start gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                <span>Agree on weighbridge slip, moisture reduction deductions, and payment release timeline in chat.</span>
              </li>
              <li className="flex items-start gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                <span>Export lots demand phytosanitary standards with less than 10-12% moisture and zero chemical residue.</span>
              </li>
              <li className="flex items-start gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                <span>Genuine APMC and export buyers pay directly on electronic weighment with zero upfront fees.</span>
              </li>
            </ul>
          </div>
        </div>
        <p className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-slate-400">
          <MapPin className="h-3.5 w-3.5 text-emerald-600" /> Active dealer network in Solapur, Akluj, Pune, Nashik and Western Maharashtra.
        </p>
      </GlassCard>

      {/* Chat & Negotiation Modal */}
      {chatBuyer && (
        <BuyerChatModal
          buyer={chatBuyer}
          user={user}
          onClose={() => setChatBuyer(null)}
        />
      )}

      {/* Produce Photo/Video Upload Modal */}
      {mediaBuyer && (
        <BuyerMediaModal
          buyer={mediaBuyer}
          user={user}
          onClose={() => setMediaBuyer(null)}
          onUploaded={() => {
            setChatBuyer(mediaBuyer)
          }}
        />
      )}
    </div>
  )
}
