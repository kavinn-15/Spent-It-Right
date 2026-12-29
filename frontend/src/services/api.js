const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

async function request(path, options = {}) {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const msg = data?.detail?.message || data?.message || `Request failed (${res.status})`
    throw new Error(msg)
  }
  return data
}

export const api = {
  health: () => request('/health'),
  createCampaign: (request_text, strategy = null) =>
    request('/campaigns', { method: 'POST', body: JSON.stringify({ request_text, strategy }) }),
  getPlan: (id) => request(`/plans/${id}`),
  getPlanVersions: (id) => request(`/plans/${id}/versions`),
  sendMessage: (id, text) =>
    request(`/plans/${id}/messages`, { method: 'POST', body: JSON.stringify({ text }) }),
  getScenarios: (id) => request(`/plans/${id}/scenarios`),
  getFlipPoint: (id, creator_code) =>
    request(`/plans/${id}/flip-point?creator_code=${encodeURIComponent(creator_code)}`),
  getAgents: (id) => request(`/plans/${id}/agents`),
  exportPlan: (id) => request(`/plans/${id}/export`),
  overrideCreator: (id, creator_code, action) =>
    request(`/plans/${id}/override`, { method: 'POST', body: JSON.stringify({ creator_code, action }) }),
  markItemChecked: (id, code) =>
    request(`/plans/${id}/items/${encodeURIComponent(code)}/check`, { method: 'POST' }),
  approvePlan: (id) => request(`/plans/${id}/approve`, { method: 'POST' }),
  listCreators: (params = {}) => {
    const qs = new URLSearchParams()
    if (params.category) qs.set('category', params.category)
    if (params.search) qs.set('search', params.search)
    if (params.limit) qs.set('limit', String(params.limit))
    return request(`/creators?${qs.toString()}`)
  },
  getCreator: (code) => request(`/creators/${encodeURIComponent(code)}`),
  getEvaluation: () => request('/evaluation'),
}

export function formatINR(amount) {
  if (amount == null || Number.isNaN(Number(amount))) return '₹0'
  return '₹' + Number(amount).toLocaleString('en-IN')
}
