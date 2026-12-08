const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

const DEFAULT_TIMEOUT_MS = 30000
const LONG_TIMEOUT_MS = 125000
const TRANSLATE_TIMEOUT_MS = 65000

let authToken = null
let onUnauthorizedHandler = null

export function setAuthToken(token) {
  authToken = token || null
}

export function getAuthToken() {
  return authToken
}

export function setOnUnauthorized(handler) {
  onUnauthorizedHandler = typeof handler === 'function' ? handler : null
}

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'API_ERROR', detail = null } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.detail = detail
  }
}

async function parseErrorResponse(response) {
  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    try {
      const data = await response.json()
      if (typeof data?.detail === 'string') return data.detail
      if (Array.isArray(data?.detail)) {
        return data.detail.map(item => item?.msg || JSON.stringify(item)).join('; ')
      }
      if (typeof data?.message === 'string') return data.message
    } catch {
      // fall through to text
    }
  }
  try {
    const text = await response.text()
    if (text) return text
  } catch {
    // ignore
  }
  return `Request failed with status ${response.status}`
}

async function request(path, options = {}) {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, skipAuthRedirect = false, ...fetchOptions } = options
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)

  const headers = {
    ...(fetchOptions.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
    ...(fetchOptions.headers || {}),
  }
  if (authToken && !headers.Authorization) {
    headers.Authorization = `Bearer ${authToken}`
  }

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...fetchOptions,
      credentials: 'include',
      headers,
      signal: controller.signal,
    })

    if (!response.ok) {
      const message = await parseErrorResponse(response)
      if (response.status === 401 && !skipAuthRedirect && onUnauthorizedHandler) {
        onUnauthorizedHandler(message)
      }
      throw new ApiError(message, {
        status: response.status,
        code: response.status === 401 ? 'UNAUTHORIZED' : response.status === 403 ? 'FORBIDDEN' : 'HTTP_ERROR',
        detail: message,
      })
    }

    return await response.json()
  } catch (err) {
    if (err instanceof ApiError) throw err
    if (err?.name === 'AbortError') {
      throw new ApiError('The request timed out. Please verify that the local backend and Ollama service are responsive.', {
        status: 408,
        code: 'TIMEOUT',
      })
    }
    throw new ApiError('Unable to reach the local PRAGYA backend service. Check that the API server is running.', {
      status: 0,
      code: 'NETWORK_ERROR',
    })
  } finally {
    clearTimeout(timer)
  }
}

// Authentication
export function getAuthStatus() {
  return request('/auth/status', { skipAuthRedirect: true })
}

export function loginRequest(email, password, remember = true) {
  return request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password, remember }),
    skipAuthRedirect: true,
  })
}

export function registerRequest(email, password, name = '', role = 'user') {
  return request('/auth/register', {
    method: 'POST',
    body: JSON.stringify({ email, password, name, role }),
    skipAuthRedirect: true,
  })
}

export function logoutRequest() {
  return request('/auth/logout', { method: 'POST', skipAuthRedirect: true })
}

export function fetchCurrentUser() {
  return request('/auth/me', { skipAuthRedirect: true })
}

// Intelligence & Documents
export function askPragya(question, language = 'en') {
  return request('/ask', {
    method: 'POST',
    body: JSON.stringify({ question, language }),
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function translateClaims(answerId, lang) {
  return request('/translate-claims', {
    method: 'POST',
    body: JSON.stringify({ answer_id: answerId, lang }),
    timeoutMs: TRANSLATE_TIMEOUT_MS,
  })
}

export function validateClaim(claim) {
  return request('/validate-claim', {
    method: 'POST',
    body: JSON.stringify({ claim }),
    timeoutMs: DEFAULT_TIMEOUT_MS,
  })
}

export function uploadDocument(file, { versionDuplicate = false } = {}) {
  const form = new FormData()
  form.append('file', file)
  const suffix = versionDuplicate ? '?version_duplicate=true' : ''
  return request(`/documents/upload${suffix}`, {
    method: 'POST',
    body: form,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function getDocuments() {
  return request('/documents')
}

export function triggerReindex() {
  return request('/admin/reindex', { method: 'POST', timeoutMs: LONG_TIMEOUT_MS })
}

export function health() {
  return request('/health', { skipAuthRedirect: true })
}

export function searchPragya(query) {
  return request(`/search?q=${encodeURIComponent(query)}`)
}

export function getDocumentPage(source, page) {
  return request(`/documents/${encodeURIComponent(source)}/page/${encodeURIComponent(page)}`)
}

export function getMetrics() {
  return request('/metrics', { skipAuthRedirect: true })
}
