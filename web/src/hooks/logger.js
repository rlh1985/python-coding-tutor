// Batched logger: writes to console AND sends to /api/client-log
const queue = []
let timer = null

function flush() {
  if (!queue.length) return
  const batch = queue.splice(0)
  fetch('/api/client-log', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ entries: batch }),
  }).catch(() => {})
  timer = null
}

function log(level, component, message, data) {
  const entry = { ts: new Date().toISOString(), level, component, message }
  if (data !== undefined) entry.data = typeof data === 'string' ? data : JSON.stringify(data)
  const consoleFn = level === 'error' ? console.error : level === 'warn' ? console.warn : console.log
  consoleFn(`[${component}] ${message}`, data ?? '')
  queue.push(entry)
  if (!timer) timer = setTimeout(flush, 600)
}

export const logger = {
  info:  (c, m, d) => log('info',  c, m, d),
  warn:  (c, m, d) => log('warn',  c, m, d),
  error: (c, m, d) => log('error', c, m, d),
  debug: (c, m, d) => log('debug', c, m, d),
}

// Capture global JS errors
if (typeof window !== 'undefined') {
  window.addEventListener('error', (e) => {
    log('error', 'window', e.message, { file: e.filename, line: e.lineno })
  })
  window.addEventListener('unhandledrejection', (e) => {
    log('error', 'promise', String(e.reason))
  })
}
