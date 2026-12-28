// 同源部署：默认走相对路径 /api，由网关转发到 Spring Boot 后端。
const BASE = import.meta.env.VITE_API_BASE || ''

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.message || `HTTP ${res.status}`)
  }
  return res.json()
}

export function fetchSummary(date) {
  return request(`/api/stats/summary?date=${encodeURIComponent(date)}`)
}

export function fetchTickets({ status, priority, q, page = 1, size = 10, sort = 'dueAt,asc' }) {
  const qs = new URLSearchParams()
  if (status) qs.set('status', status)
  if (priority) qs.set('priority', priority)
  if (q) qs.set('q', q)
  qs.set('page', String(page))
  qs.set('size', String(size))
  qs.set('sort', sort)
  return request(`/api/tickets?${qs.toString()}`)
}

export function updateStatus(id, status) {
  return request(`/api/tickets/${id}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status })
  })
}

export const STATUS_LABELS = {
  open: '待处理',
  pending: '处理中',
  resolved: '已解决',
  closed: '已关闭'
}

export const NEXT_ACTIONS = {
  open: ['pending', 'resolved'],
  pending: ['open', 'resolved'],
  resolved: ['closed', 'open'],
  closed: []
}
