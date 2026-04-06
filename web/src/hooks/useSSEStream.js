import { useRef } from 'react'
import { logger } from './logger.js'

export function useSSEStream() {
  const abortRef = useRef(null)

  async function startStream(url, body, { onToken, onEvent, onDone, onError } = {}) {
    if (abortRef.current) {
      abortRef.current.abort()
    }
    const controller = new AbortController()
    abortRef.current = controller

    logger.info('SSE', 'stream start', url)
    try {
      const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: controller.signal,
      })

      if (!resp.ok) {
        const text = await resp.text()
        throw new Error(`HTTP ${resp.status}: ${text}`)
      }

      const reader = resp.body.getReader()
      const decoder = new TextDecoder()
      let leftover = ''

      while (true) {
        const { value, done } = await reader.read()
        if (done) break

        leftover += decoder.decode(value, { stream: true })

        // SSE frames are separated by double newline (\n\n or \r\n\r\n)
        const frames = leftover.split(/\r?\n\r?\n/)
        leftover = frames.pop() // keep incomplete last frame

        for (const frame of frames) {
          if (!frame.trim()) continue

          let eventName = 'message'
          const dataLines = []

          for (const line of frame.split(/\r?\n/)) {
            if (line.startsWith('event:')) {
              // Per SSE spec: strip exactly one leading space
              eventName = line.slice(6).replace(/^ /, '')
            } else if (line.startsWith('data:')) {
              // Per SSE spec: multiple data: lines are joined with LF
              dataLines.push(line.slice(5).replace(/^ /, ''))
            }
          }

          // SSE spec: join multiple data lines with newline, strip trailing newline
          const dataLine = dataLines.join('\n')

          if (eventName === 'token') {
            onToken?.(dataLine)
          } else if (eventName === 'done') {
            logger.info('SSE', 'stream done')
            try {
              const parsed = JSON.parse(dataLine || '{}')
              onEvent?.('done', parsed)
            } catch (e) {
              console.error('Failed to parse done event:', dataLine, e)
            }
            onDone?.()
          } else {
            onEvent?.(eventName, dataLine)
          }
        }
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        logger.debug('SSE', 'stream cancelled')
      } else {
        logger.error('SSE', 'stream error', err.message)
        onError?.(err.message)
      }
    }
  }

  function cancel() {
    abortRef.current?.abort()
    abortRef.current = null
  }

  return { startStream, cancel }
}
