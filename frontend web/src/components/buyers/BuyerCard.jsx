import React from 'react'
import {
  MessageCircle, Image, Video, Phone, ShieldCheck, MapPin,
  TrendingUp, Award, Clock, ArrowUpRight, Scale, CheckCircle2, Globe, Building2
} from 'lucide-react'

export default function BuyerCard({ buyer, onOpenChat, onOpenMedia }) {
  const isExport = buyer.type === 'export_import'

  return (
    <div className={`relative flex flex-col justify-between rounded-3xl border bg-white p-5 sm:p-6 shadow-sm transition hover:shadow-md ${
      isExport ? 'border-sky-200/80 hover:border-sky-300' : 'border-emerald-200/80 hover:border-emerald-300'
    }`}>
      
      {/* Top badges */}
      <div className="flex items-start justify-between gap-3 mb-4">
        <div className="flex items-center gap-3">
          <div className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl text-xl shadow-xs font-bold ${
            isExport
              ? 'bg-gradient-to-tr from-sky-500 to-indigo-600 text-white'
              : 'bg-gradient-to-tr from-emerald-500 to-teal-600 text-white'
          }`}>
            {isExport ? <Globe className="h-6 w-6" /> : <Building2 className="h-6 w-6" />}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-1.5">
              <h3 className="font-display font-bold text-slate-800 text-base leading-snug">
                {buyer.name}
              </h3>
              {buyer.verified && (
                <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-700 border border-emerald-200">
                  <ShieldCheck className="h-3 w-3" /> Verified
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 flex items-center gap-1 mt-0.5">
              <span className="font-medium text-slate-600">{buyer.subtype}</span>
            </p>
          </div>
        </div>

        <div className="text-right">
          <span className={`inline-block rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider ${
            isExport ? 'bg-sky-50 text-sky-700 border border-sky-200' : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
          }`}>
            {buyer.badge}
          </span>
          <div className="text-[11px] text-slate-400 mt-1 font-medium">★ {buyer.rating} ({buyer.tradesCompleted}+ trades)</div>
        </div>
      </div>

      {/* Offered Price Callout */}
      <div className={`rounded-2xl p-4 mb-4 border ${
        isExport ? 'bg-gradient-to-br from-sky-50/50 via-white to-sky-50/30 border-sky-100' : 'bg-gradient-to-br from-emerald-50/50 via-white to-emerald-50/30 border-emerald-100'
      }`}>
        <div className="flex items-baseline justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Buying Offer Price</span>
          <span className="text-[11px] font-semibold text-emerald-600 flex items-center gap-1">
            <TrendingUp className="h-3.5 w-3.5" /> High Demand
          </span>
        </div>
        <div className="mt-1 flex items-baseline gap-2">
          <span className={`font-display text-2xl font-extrabold ${isExport ? 'text-sky-950' : 'text-emerald-950'}`}>
            {buyer.offeredRate}
          </span>
        </div>
        <p className="mt-1.5 text-xs text-slate-500 leading-relaxed">
          {buyer.description}
        </p>
      </div>

      {/* Specifications Grid */}
      <div className="grid grid-cols-2 gap-2 text-xs mb-4">
        <div className="rounded-xl bg-slate-50 p-2.5 border border-slate-100">
          <span className="text-[10px] font-bold uppercase text-slate-400 block mb-0.5">Location & Distance</span>
          <span className="font-semibold text-slate-800 flex items-center gap-1 truncate" title={buyer.location}>
            <MapPin className="h-3.5 w-3.5 text-slate-400 shrink-0" /> {buyer.location}
          </span>
          <span className="text-[11px] text-emerald-600 font-medium block mt-0.5">Approx. {buyer.distance}</span>
        </div>

        <div className="rounded-xl bg-slate-50 p-2.5 border border-slate-100">
          <span className="text-[10px] font-bold uppercase text-slate-400 block mb-0.5">Payment Terms</span>
          <span className="font-semibold text-slate-800 flex items-center gap-1">
            <Clock className="h-3.5 w-3.5 text-slate-400 shrink-0" /> Spot Settlement
          </span>
          <span className="text-[11px] text-slate-500 truncate block mt-0.5" title={buyer.paymentTerms}>
            {buyer.paymentTerms}
          </span>
        </div>

        <div className="rounded-xl bg-slate-50 p-2.5 border border-slate-100">
          <span className="text-[10px] font-bold uppercase text-slate-400 block mb-0.5">Min Lot & Daily Capacity</span>
          <span className="font-semibold text-slate-800">Min {buyer.minLot}</span>
          <span className="text-[11px] text-slate-500 block mt-0.5">Capacity: {buyer.dailyCapacity}</span>
        </div>

        <div className="rounded-xl bg-slate-50 p-2.5 border border-slate-100">
          <span className="text-[10px] font-bold uppercase text-slate-400 block mb-0.5">License & Trade Reg</span>
          <span className="font-semibold text-slate-800 truncate block" title={buyer.licenseNo}>
            {buyer.licenseNo}
          </span>
          <span className="text-[11px] text-emerald-700 font-semibold block mt-0.5">Govt Authorized</span>
        </div>
      </div>

      {/* Commodities Tags */}
      <div className="mb-5">
        <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-1.5">
          Actively Procuring
        </span>
        <div className="flex flex-wrap gap-1.5">
          {buyer.commodities?.map((item, idx) => (
            <span
              key={idx}
              className="rounded-lg bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700"
            >
              {item}
            </span>
          ))}
        </div>
      </div>

      {/* Action CTA Buttons */}
      <div className="grid grid-cols-2 gap-2 pt-2 border-t border-slate-100">
        <button
          onClick={() => onOpenMedia(buyer)}
          className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-xs font-bold text-slate-700 shadow-xs hover:border-emerald-500 hover:bg-emerald-50 hover:text-emerald-800 transition"
        >
          <Image className="h-4 w-4 text-emerald-600" /> Share Photo/Video
        </button>

        <button
          onClick={() => onOpenChat(buyer)}
          className={`inline-flex items-center justify-center gap-1.5 rounded-xl px-3 py-2.5 text-xs font-bold text-white shadow-sm transition ${
            isExport
              ? 'bg-sky-600 hover:bg-sky-700'
              : 'bg-emerald-600 hover:bg-emerald-700'
          }`}
        >
          <MessageCircle className="h-4 w-4" /> Live Chat & Offer
        </button>
      </div>

    </div>
  )
}
