import apiClient from './api.js'

function modeHeaders(mode) {
  return mode ? { 'X-App-Mode': mode } : undefined
}

export async function listProposals({ status = null, proposalType = null, mode = 'my_farm' } = {}) {
  const res = await apiClient.get('/api/proposals', {
    params: {
      ...(status ? { status } : {}),
      ...(proposalType ? { proposal_type: proposalType } : {}),
      ...(mode ? { mode } : {}),
    },
    headers: modeHeaders(mode),
    timeout: 15000,
  })
  return res.data
}

export async function getProposalDetail(proposalId, mode = 'my_farm') {
  const res = await apiClient.get(`/api/proposals/${encodeURIComponent(proposalId)}`, {
    params: mode ? { mode } : undefined,
    headers: modeHeaders(mode),
    timeout: 15000,
  })
  return res.data
}

export async function createProposal(payload, mode = 'my_farm') {
  const res = await apiClient.post(
    '/api/proposals',
    { ...payload, ...(mode ? { mode } : {}) },
    { headers: modeHeaders(mode), timeout: 15000 }
  )
  return res.data
}

export async function editProposal(proposalId, payload, mode = 'my_farm') {
  const res = await apiClient.put(
    `/api/proposals/${encodeURIComponent(proposalId)}`,
    { ...payload, ...(mode ? { mode } : {}) },
    { headers: modeHeaders(mode), timeout: 15000 }
  )
  return res.data
}

export async function submitProposal(proposalId, reason = '', mode = 'my_farm') {
  const res = await apiClient.post(
    `/api/proposals/${encodeURIComponent(proposalId)}/submit`,
    { reason, ...(mode ? { mode } : {}) },
    { headers: modeHeaders(mode), timeout: 15000 }
  )
  return res.data
}

export async function refreshProposal(proposalId, mode = 'my_farm') {
  const res = await apiClient.post(
    `/api/proposals/${encodeURIComponent(proposalId)}/refresh`,
    null,
    { params: mode ? { mode } : undefined, headers: modeHeaders(mode), timeout: 15000 }
  )
  return res.data
}

export async function cancelProposal(proposalId, reason = '', mode = 'my_farm') {
  const res = await apiClient.post(
    `/api/proposals/${encodeURIComponent(proposalId)}/cancel`,
    { reason, ...(mode ? { mode } : {}) },
    { headers: modeHeaders(mode), timeout: 15000 }
  )
  return res.data
}

export async function applyProposal(proposalId, { confirmed = true, mode = 'my_farm' } = {}) {
  const res = await apiClient.post(
    `/api/proposals/${encodeURIComponent(proposalId)}/apply`,
    { confirmed: Boolean(confirmed), ...(mode ? { mode } : {}) },
    { headers: modeHeaders(mode), timeout: 20000 }
  )
  return res.data
}

export async function getProposalAuditHistory({ proposalId = null, limit = 100, mode = 'my_farm' } = {}) {
  const res = await apiClient.get('/api/proposals/audit/history', {
    params: {
      ...(proposalId ? { proposal_id: proposalId } : {}),
      limit,
      ...(mode ? { mode } : {}),
    },
    headers: modeHeaders(mode),
    timeout: 15000,
  })
  return res.data
}

export async function getAdminProposalQueue(adminSecret, { status = null, proposalType = null } = {}) {
  const res = await apiClient.get('/api/proposals/admin/queue', {
    params: {
      ...(status ? { status } : {}),
      ...(proposalType ? { proposal_type: proposalType } : {}),
    },
    headers: { 'X-Admin-Secret': adminSecret },
    timeout: 15000,
  })
  return res.data
}

export async function adminApproveProposal(proposalId, adminSecret, { reason = '', reviewerLabel = 'admin' } = {}) {
  const res = await apiClient.post(
    `/api/proposals/admin/${encodeURIComponent(proposalId)}/approve`,
    { reason, reviewer_label: reviewerLabel },
    { headers: { 'X-Admin-Secret': adminSecret }, timeout: 15000 }
  )
  return res.data
}

export async function adminRejectProposal(proposalId, adminSecret, { reason, reviewerLabel = 'admin' } = {}) {
  const res = await apiClient.post(
    `/api/proposals/admin/${encodeURIComponent(proposalId)}/reject`,
    { reason, reviewer_label: reviewerLabel },
    { headers: { 'X-Admin-Secret': adminSecret }, timeout: 15000 }
  )
  return res.data
}

export async function adminMarkNeedsReview(proposalId, adminSecret, { reason, reviewerLabel = 'admin' } = {}) {
  const res = await apiClient.post(
    `/api/proposals/admin/${encodeURIComponent(proposalId)}/needs-review`,
    { reason, reviewer_label: reviewerLabel },
    { headers: { 'X-Admin-Secret': adminSecret }, timeout: 15000 }
  )
  return res.data
}
