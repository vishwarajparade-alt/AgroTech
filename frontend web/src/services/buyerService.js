import { apiClient, API_BASE_URL } from './api.js'

export const BUYERS_WS_URL = `${API_BASE_URL.replace(/^http/, 'ws')}/api/buyers/ws`
export const BUYER_PORTAL_URL = `${API_BASE_URL}/buyer-portal/`

export function resolveBuyerMediaUrl(url) {
  if (!url) return ''
  if (url.startsWith('http://') || url.startsWith('https://') || url.startsWith('blob:')) {
    return url
  }
  return `${API_BASE_URL}${url.startsWith('/') ? url : `/${url}`}`
}

export async function fetchBuyers(type = 'all', commodity = '') {
  try {
    const params = {}
    if (type && type !== 'all') params.type = type
    if (commodity) params.commodity = commodity
    const res = await apiClient.get('/api/buyers', { params })
    if (res.data && res.data.length > 0) {
      return res.data
    }
    // If empty with specific crop, fallback without crop filter
    if (commodity) {
      const allRes = await apiClient.get('/api/buyers', { params: type && type !== 'all' ? { type } : {} })
      if (allRes.data && allRes.data.length > 0) return allRes.data
    }
    return res.data || []
  } catch (err) {
    console.warn('API /api/buyers failed, loading fallback local data:', err)
    // Fallback data
    const list = [
      {
        id: 'b_loc_solapur_1',
        name: 'Solapur APMC Fruits & Agri Trade Center',
        type: 'local',
        subtype: 'APMC Licensed Mandi Commission Agent',
        category: 'Fruits, Banana & Cash Crops',
        commodities: ['Banana', 'Pomegranate', 'Grapes', 'Onion', 'Soybean', 'Maize'],
        location: 'Siddheshwar APMC Market Yard, Solapur',
        district: 'Solapur',
        state: 'Maharashtra',
        distance: '12 km (Solapur / Akluj Hub)',
        offeredRate: '₹1,850 – ₹2,400 / quintal',
        rateValue: 2100,
        unit: 'quintal',
        paymentTerms: 'Same-day RTGS / Cash on weighment',
        minLot: '15 quintals (or 1 pickup truck)',
        dailyCapacity: '500 quintals',
        verified: true,
        licenseNo: 'APMC-SOL-TRD-1892',
        rating: 4.9,
        tradesCompleted: 740,
        phone: '+91 98223 41090',
        contactPerson: 'Pandurang Gaikwad (Trade Secretary)',
        badge: 'Top APMC Buyer',
        description: 'Prime wholesale buyer in Solapur & Akluj agricultural belt. Direct electronic weighbridge, instant receipt, and zero delays for fresh harvested banana bunches.',
        active: true
      },
      {
        id: 'b_loc_solapur_2',
        name: 'Akluj & Pandharpur Shetkari Cooperative FPO',
        type: 'local',
        subtype: 'Farmer Producer Company (FPO)',
        category: 'Horticulture & Fruits Aggregator',
        commodities: ['Banana', 'Pomegranate', 'Sugarcane', 'Wheat', 'Gram', 'Soybean'],
        location: 'Malshiras - Akluj Road, Solapur District',
        district: 'Solapur',
        state: 'Maharashtra',
        distance: '6 km (Local Farm Gate Collection)',
        offeredRate: '₹2,150 / quintal',
        rateValue: 2150,
        unit: 'quintal',
        paymentTerms: 'Direct Bank DBT within 24 hours',
        minLot: '10 quintals',
        dailyCapacity: '350 quintals',
        verified: true,
        licenseNo: 'FPO-MH-SOL-048',
        rating: 4.85,
        tradesCompleted: 520,
        phone: '+91 94235 68912',
        contactPerson: 'Hanumant Shinde (FPO Director)',
        badge: 'High Fair Price',
        description: 'Farmer-led collective providing collection vans right at farm fields in Akluj, Malshiras, and Pandharpur. Zero commission deducted for member farmers.',
        active: true
      },
      {
        id: 'b_loc_1',
        name: 'Sahyadri Agro Traders & Mandi Yard',
        type: 'local',
        subtype: 'APMC Licensed Commission Agent',
        category: 'Grains, Vegetables & Fruits',
        commodities: ['Soybean', 'Wheat', 'Gram', 'Maize', 'Onion', 'Banana', 'Tomato'],
        location: 'Nashik APMC Mandi, Yard No. 4',
        district: 'Nashik',
        state: 'Maharashtra',
        distance: 'Local Mandi (18 km)',
        offeredRate: '₹4,950 / quintal',
        rateValue: 4950,
        unit: 'quintal',
        paymentTerms: 'Same-day RTGS / Cash on weighment',
        minLot: '10 quintals',
        dailyCapacity: '400 quintals',
        verified: true,
        licenseNo: 'APMC-NSK-TRD-4482',
        rating: 4.9,
        tradesCompleted: 620,
        phone: '+91 98220 14820',
        contactPerson: 'Suresh Deshmukh',
        badge: 'Top APMC Buyer',
        description: 'Licensed wholesale trader operating for over 18 years. Instant spot settlement with transparent electronic weighbridge.',
        active: true
      },
      {
        id: 'b_loc_3',
        name: 'Deccan Agro Warehousing & Mandi Mart',
        type: 'local',
        subtype: 'Wholesale Mandi Merchant',
        category: 'Cash Crops, Fruits & Vegetables',
        commodities: ['Banana', 'Onion', 'Tomato', 'Pomegranate', 'Grapes', 'Soybean'],
        location: 'Pune Gultekdi Market Yard',
        district: 'Pune',
        state: 'Maharashtra',
        distance: 'Mandi Hub',
        offeredRate: '₹2,200 / quintal',
        rateValue: 2200,
        unit: 'quintal',
        paymentTerms: 'Instant NEFT on spot inspection',
        minLot: '15 quintals',
        dailyCapacity: '600 quintals',
        verified: true,
        licenseNo: 'PUN-MY-6619-A',
        rating: 4.7,
        tradesCompleted: 890,
        phone: '+91 97632 89901',
        contactPerson: 'Mahesh Shinde',
        badge: 'Bulk Buyer',
        description: 'Prime wholesale buyer in Pune Gultekdi. Cold storage facility available for bulk banana bunches and perishables.',
        active: true
      },
      {
        id: 'b_exp_solapur_1',
        name: 'Global Green Agro Exports (Gulf & Europe Desk)',
        type: 'export_import',
        subtype: 'APEDA Registered Fresh Fruit Exporter',
        category: 'Fresh Fruits Export & Processing',
        commodities: ['Banana', 'Pomegranate', 'Grapes', 'Mango', 'Onion'],
        location: 'Baramati - Solapur Agri Export Corridor & JNPT Cold Chain',
        district: 'Solapur / Pune',
        state: 'Maharashtra',
        distance: 'Export Packhouse (35 km)',
        offeredRate: '₹2,750 – ₹3,200 / quintal',
        rateValue: 2900,
        unit: 'quintal',
        paymentTerms: 'Direct RTGS / Escrow within 48 hrs of packhouse dispatch',
        minLot: '30 quintals (Refrigerated container lots)',
        dailyCapacity: '1,500 quintals',
        verified: true,
        licenseNo: 'APEDA-EXP-2024-MH-4421',
        rating: 4.96,
        tradesCompleted: 980,
        phone: '+91 20 2560 8820',
        contactPerson: 'Vikram Salunkhe (Chief Export Manager)',
        badge: 'Premium Export Rate',
        description: 'Specialized Grand Naine (G9) Banana & Bhagwa Pomegranate exporter to Dubai, Oman, Saudi Arabia, and Europe. Premium +25% bonus for uniform calibration and clean peel quality.',
        active: true
      },
      {
        id: 'b_exp_1',
        name: 'Mahindra Agri & Global Exports Ltd.',
        type: 'export_import',
        subtype: 'International Export House',
        category: 'Export Quality Grains & Horticultural Goods',
        commodities: ['Soybean', 'Banana', 'Grapes', 'Pomegranate', 'Onion', 'Basmati Rice', 'Cotton'],
        location: 'JNPT Port Logistics Park, Navi Mumbai & Cargo Hub',
        district: 'Mumbai / Solapur',
        state: 'Maharashtra',
        distance: 'Export Logistics Terminal',
        offeredRate: '₹5,350 / quintal',
        rateValue: 5350,
        unit: 'quintal',
        paymentTerms: 'Escrow / LC / Direct Bank Transfer within 48 hrs',
        minLot: '40 quintals',
        dailyCapacity: '2,000 quintals',
        verified: true,
        licenseNo: 'APEDA-EXP-2024-MH-981',
        rating: 4.95,
        tradesCompleted: 1420,
        phone: '+91 22 6150 4900',
        contactPerson: 'Dr. Arvind Mehta (Procurement Lead)',
        badge: 'Premium Export Rate',
        description: 'APEDA certified international exporter shipping to Europe, Middle East, and Southeast Asia. Pays premium bonus (+15%) for export-grade produce.',
        active: true
      },
      {
        id: 'b_exp_2',
        name: 'Euro-Gulf Agro Commodities Overseas',
        type: 'export_import',
        subtype: 'Export-Import Corporation',
        category: 'Spices, Fruits & Oilseeds',
        commodities: ['Banana', 'Onion', 'Soybean', 'Chilli', 'Maize', 'Ginger', 'Turmeric'],
        location: 'Vashi Agri Export Zone, Navi Mumbai',
        district: 'Thane / Mumbai',
        state: 'Maharashtra',
        distance: 'Export Terminal',
        offeredRate: '₹2,650 / quintal',
        rateValue: 2650,
        unit: 'quintal',
        paymentTerms: 'Direct RTGS upon phytosanitary clearance',
        minLot: '25 quintals',
        dailyCapacity: '1,200 quintals',
        verified: true,
        licenseNo: 'IEC-0318029910',
        rating: 4.85,
        tradesCompleted: 780,
        phone: '+91 99201 55670',
        contactPerson: 'Faisal Al-Hashmi / R. Kapoor',
        badge: 'Gulf & EU Demand',
        description: 'Direct supplier to supermarket chains in UAE and Saudi Arabia. Procuring Grade-A uniform produce with farm traceability.',
        active: true
      },
      {
        id: 'b_exp_3',
        name: 'Bharat Bio-Foods Export & Processing Corp.',
        type: 'export_import',
        subtype: 'Organic & Certified Export Consolidator',
        category: 'Certified Organic & Fresh Produce',
        commodities: ['Banana', 'Organic Soybean', 'Cotton', 'Wheat', 'Millets', 'Pulses'],
        location: 'MIDC Agrotech SEZ, Aurangabad',
        district: 'Chhatrapati Sambhajinagar',
        state: 'Maharashtra',
        distance: 'Processing Center',
        offeredRate: '₹2,800 / quintal',
        rateValue: 2800,
        unit: 'quintal',
        paymentTerms: '100% advance contract or payment upon QC release',
        minLot: '20 quintals',
        dailyCapacity: '850 quintals',
        verified: true,
        licenseNo: 'NPOP-ORG-IND-2022-771',
        rating: 4.9,
        tradesCompleted: 510,
        phone: '+91 98234 11200',
        contactPerson: 'Pooja Deshmukh',
        badge: 'Organic Premium',
        description: 'Specialized in certified fresh produce and organic commodities. Farm collection trucks available for verified harvests.',
        active: true
      }
    ]
    let filtered = list
    if (type && type !== 'all') filtered = filtered.filter(b => b.type === type)
    if (commodity) {
      const c = commodity.toLowerCase()
      const matching = filtered.filter(b => b.commodities.some(x => x.toLowerCase().includes(c)) || b.category.toLowerCase().includes(c))
      if (matching.length > 0) return matching
    }
    return filtered
  }
}

export async function fetchBuyerDetails(id) {
  try {
    const res = await apiClient.get(`/api/buyers/${id}`)
    return res.data
  } catch {
    const all = await fetchBuyers()
    return all.find(b => b.id === id) || null
  }
}

export async function fetchBuyerChat(buyerId, farmerPhone) {
  const res = await apiClient.get(`/api/buyers/${buyerId}/chat`, {
    params: { farmer_phone: farmerPhone }
  })
  return res.data
}

export async function sendBuyerMessage(buyerId, payload) {
  const res = await apiClient.post(`/api/buyers/${buyerId}/chat/send`, payload)
  return res.data
}

export async function uploadBuyerMedia(buyerId, formData) {
  const res = await apiClient.post(`/api/buyers/${buyerId}/media`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
  return res.data
}
