import { mockResponse } from './api.js'

const overview = {
  totalFarmers: 312,
  activeUsers: 214,
  aiRequests: 8420,
  diseaseScans: 1180,
  cropRecommendations: 960,
  reportsGenerated: 340,
}

const farmers = [
  { id: 'f1', name: 'Ramesh Patil', village: 'Sinnar, Nashik', farmArea: '6.4 acres', successScore: 87, status: 'Active' },
  { id: 'f2', name: 'Sunita Devi', village: 'Muzaffarpur, Bihar', farmArea: '3.1 acres', successScore: 79, status: 'Active' },
  { id: 'f3', name: 'Karthik Reddy', village: 'Warangal, Telangana', farmArea: '9.8 acres', successScore: 91, status: 'Active' },
  { id: 'f4', name: 'Meena Kumari', village: 'Kolhapur, Maharashtra', farmArea: '2.4 acres', successScore: 68, status: 'Needs Attention' },
  { id: 'f5', name: 'Arjun Singh', village: 'Ludhiana, Punjab', farmArea: '12.2 acres', successScore: 83, status: 'Active' },
]

const crops = [
  { id: 'c1', name: 'Soybean', season: 'Kharif', avgYield: '17.5 q/acre', farmersGrowing: 118 },
  { id: 'c2', name: 'Cotton', season: 'Kharif', avgYield: '9.8 q/acre', farmersGrowing: 84 },
  { id: 'c3', name: 'Wheat', season: 'Rabi', avgYield: '19.1 q/acre', farmersGrowing: 76 },
  { id: 'c4', name: 'Tur (Pigeon Pea)', season: 'Kharif', avgYield: '7.3 q/acre', farmersGrowing: 34 },
]

const diseases = [
  { id: 'd1', name: 'Early Blight', crop: 'Tomato', casesThisMonth: 42, severity: 'Medium' },
  { id: 'd2', name: 'Leaf Curl Virus', crop: 'Cotton', casesThisMonth: 19, severity: 'High' },
  { id: 'd3', name: 'Powdery Mildew', crop: 'Soybean', casesThisMonth: 27, severity: 'Low' },
]

const marketRecords = [
  { id: 'm1', crop: 'Soybean', mandi: 'Nashik APMC', price: '₹4,820/q', updated: '2 hrs ago' },
  { id: 'm2', crop: 'Cotton', mandi: 'Pune Market Yard', price: '₹6,340/q', updated: '4 hrs ago' },
  { id: 'm3', crop: 'Wheat', mandi: 'Nagpur Mandi', price: '₹2,410/q', updated: '5 hrs ago' },
]

const schemeRecords = [
  { id: 's1', name: 'PM-KISAN Samman Nidhi', applications: 210, approved: 188 },
  { id: 's2', name: 'PMFBY Crop Insurance', applications: 156, approved: 121 },
  { id: 's3', name: 'PM-KUSUM Solar Subsidy', applications: 64, approved: 39 },
]

export async function getAdminOverview() {
  const res = await mockResponse(overview)
  return res.data
}
export async function getAdminFarmers() {
  const res = await mockResponse(farmers)
  return res.data
}
export async function getAdminCrops() {
  const res = await mockResponse(crops)
  return res.data
}
export async function getAdminDiseases() {
  const res = await mockResponse(diseases)
  return res.data
}
export async function getAdminMarket() {
  const res = await mockResponse(marketRecords)
  return res.data
}
export async function getAdminSchemes() {
  const res = await mockResponse(schemeRecords)
  return res.data
}
