function resolveApiBase() {
  if (import.meta.env.VITE_API_BASE) {
    return import.meta.env.VITE_API_BASE
  }
  if (!import.meta.env.PROD) {
    return 'http://localhost:8001'
  }
  const publicBase = import.meta.env.BASE_URL || '/'
  const prefix = publicBase.endsWith('/') ? publicBase.slice(0, -1) : publicBase
  return `${window.location.origin}${prefix}`
}

const API_BASE = resolveApiBase()

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  })

  if (!response.ok) {
    const message = await response.text()
    throw new Error(message || `请求失败：${response.status}`)
  }

  if (response.status === 204) return null
  return response.json()
}

export function getOverview(userId) {
  const suffix = userId ? `?user_id=${encodeURIComponent(userId)}` : ''
  return request(`/api/overview${suffix}`)
}

export function searchStocks(keyword) {
  return request(`/api/stocks/search?q=${encodeURIComponent(keyword)}`)
}

export function getQuote(symbol) {
  return request(`/api/stocks/${encodeURIComponent(symbol)}/quote`)
}

export function getHistory(symbol, period = 'day') {
  const params = new URLSearchParams({ period })
  return request(`/api/stocks/${encodeURIComponent(symbol)}/history?${params.toString()}`)
}

export function addWatchlistStock(symbol) {
  return request('/api/watchlist', {
    method: 'POST',
    body: JSON.stringify({ symbol }),
  })
}

export function removeWatchlistStock(symbol) {
  return request(`/api/watchlist/${encodeURIComponent(symbol)}`, {
    method: 'DELETE',
  })
}

export function createAlert(payload) {
  return request('/api/alerts', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function createWechatBindCode(userId) {
  return request('/api/wechat/bind-code', {
    method: 'POST',
    body: JSON.stringify({ user_id: userId }),
  })
}

export function unbindWechat(userId) {
  return request('/api/wechat/unbind', {
    method: 'POST',
    body: JSON.stringify({ user_id: userId }),
  })
}

export function simulateWechatMessage(payload) {
  return request('/api/dev/wechat/simulate-message', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function testWechatPush(payload) {
  return request('/api/wechat/test-push', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function deleteAlert(alertId) {
  return request(`/api/alerts/${encodeURIComponent(alertId)}`, {
    method: 'DELETE',
  })
}

export function clearAlerts(userId) {
  const suffix = userId ? `?user_id=${encodeURIComponent(userId)}` : ''
  return request(`/api/alerts${suffix}`, {
    method: 'DELETE',
  })
}

export function askAi(payload) {
  return request('/api/ai/diagnose', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getChatProjects(userId) {
  const suffix = userId ? `?user_id=${encodeURIComponent(userId)}` : ''
  return request(`/api/chat/projects${suffix}`)
}

export function createChatProject(payload) {
  return request('/api/chat/projects', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getChatMessages({ userId, projectId, limit = 80 }) {
  const params = new URLSearchParams()
  if (userId) params.set('user_id', userId)
  if (projectId) params.set('project_id', projectId)
  params.set('limit', String(limit))
  return request(`/api/chat/messages?${params.toString()}`)
}

export function saveChatMessage(payload) {
  return request('/api/chat/messages', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function importLegacyStockLobster(payload) {
  return request('/api/legacy/stock-lobster/import', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getWebsocketUrl(userId) {
  const base = API_BASE.replace(/^http/, 'ws')
  const suffix = userId ? `?user_id=${encodeURIComponent(userId)}` : ''
  return `${base}/ws/alerts${suffix}`
}

export function getResearchConfig(userId) {
  const suffix = userId ? `?user_id=${encodeURIComponent(userId)}` : ''
  return request(`/api/research/config${suffix}`)
}

export function saveResearchConfig(payload) {
  return request('/api/research/config', {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export function getResearchOverview({ userId, symbols } = {}) {
  const params = new URLSearchParams()
  if (userId) params.set('user_id', userId)
  if (symbols) params.set('symbols', symbols)
  const suffix = params.toString() ? `?${params.toString()}` : ''
  return request(`/api/research/overview${suffix}`)
}

export function getResearchSignals({ userId, symbols, period } = {}) {
  const params = new URLSearchParams()
  if (userId) params.set('user_id', userId)
  if (symbols) params.set('symbols', symbols)
  if (period) params.set('period', period)
  const suffix = params.toString() ? `?${params.toString()}` : ''
  return request(`/api/research/signals${suffix}`)
}

export function runResearchBacktest(payload) {
  return request('/api/research/backtest', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function createResearchBrief(payload) {
  return request('/api/research/brief', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
