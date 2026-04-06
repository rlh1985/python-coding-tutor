import { useState, useRef } from 'react'
import { logger } from '../hooks/logger.js'

// Complexity colours matching the VSCode dark theme palette
const COMPLEXITY_COLORS = {
  Beginner:     { color: '#4ec9b0', bg: 'rgba(78, 201, 176, 0.12)', border: 'rgba(78, 201, 176, 0.35)' },
  Intermediate: { color: '#dcdcaa', bg: 'rgba(220, 220, 170, 0.12)', border: 'rgba(220, 220, 170, 0.35)' },
  Advanced:     { color: '#f44747', bg: 'rgba(244, 71, 71, 0.12)',  border: 'rgba(244, 71, 71, 0.35)' },
}

export default function ProjectSelector({ onStartBuiltIn, onCurriculumReady }) {
  const [url, setUrl]               = useState('')
  const [phase, setPhase]           = useState('idle') // idle | analyzing | ready | generating | error
  const [repoInfo, setRepoInfo]     = useState(null)
  const [statusLines, setStatusLines] = useState([])
  const [errorMsg, setErrorMsg]     = useState('')
  const abortRef                    = useRef(null)

  // ── Step 1: Analyze the repo (fast, no LLM) ──────────────────────────────
  async function handleAnalyze() {
    const trimmed = url.trim()
    if (!trimmed) return
    logger.info('ProjectSelector', 'analyze repo', trimmed)
    setPhase('analyzing')
    setErrorMsg('')
    setRepoInfo(null)
    setStatusLines([])

    try {
      const resp = await fetch('/api/analyze-repo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: trimmed }),
      })
      const data = await resp.json()
      if (data.error) {
        logger.error('ProjectSelector', 'analyze-repo error', data.error)
        setErrorMsg(data.error)
        setPhase('error')
        return
      }
      logger.info('ProjectSelector', `repo ready: ${data.full_name} complexity=${data.complexity?.level}`)
      setRepoInfo(data)
      setPhase('ready')
    } catch (err) {
      logger.error('ProjectSelector', 'analyze-repo network error', err.message)
      setErrorMsg(`Network error: ${err.message}`)
      setPhase('error')
    }
  }

  // ── Step 2: Generate curriculum (slow, LLM via SSE) ─────────────────────
  async function handleGenerate() {
    logger.info('ProjectSelector', 'generate curriculum', url.trim())
    setPhase('generating')
    setStatusLines(['Starting...'])

    const controller = new AbortController()
    abortRef.current = controller

    try {
      const resp = await fetch('/api/generate-curriculum', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: url.trim() }),
        signal: controller.signal,
      })

      const reader = resp.body.getReader()
      const decoder = new TextDecoder()
      let leftover = ''
      let rawTokens = ''

      while (true) {
        const { value, done } = await reader.read()
        if (done) break

        leftover += decoder.decode(value, { stream: true })
        const frames = leftover.split(/\r?\n\r?\n/)
        leftover = frames.pop()

        for (const frame of frames) {
          if (!frame.trim()) continue
          let eventName = 'message'
          const dataLines = []
          for (const line of frame.split(/\r?\n/)) {
            if (line.startsWith('event:')) eventName = line.slice(6).trim()
            else if (line.startsWith('data:')) dataLines.push(line.slice(5).replace(/^ /, ''))
          }
          const data = dataLines.join('\n')

          if (eventName === 'status') {
            setStatusLines(prev => [...prev, data])
          } else if (eventName === 'token') {
            rawTokens += data
            // Show a live character count so user knows it's working
            setStatusLines(prev => {
              const next = [...prev]
              const last = next[next.length - 1]
              if (last && last.startsWith('AI writing')) {
                next[next.length - 1] = `AI writing curriculum... (${rawTokens.length} chars)`
              } else {
                next.push(`AI writing curriculum... (${rawTokens.length} chars)`)
              }
              return next
            })
          } else if (eventName === 'done') {
            const parsed = JSON.parse(data)
            if (parsed.curriculum) {
              // Save it via load-curriculum
              setStatusLines(prev => [...prev, 'Saving curriculum...'])
              const saveResp = await fetch('/api/load-curriculum', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                  curriculum: parsed.curriculum,
                  target_repo: parsed.target_repo || {},
                }),
              })
              const saveData = await saveResp.json()
              if (saveData.ok) {
                logger.info('ProjectSelector', `curriculum saved: ${parsed.curriculum.topics.length} topics`)
                setStatusLines(prev => [
                  ...prev,
                  `Done! Generated ${parsed.curriculum.topics.length} topics.`,
                ])
                setTimeout(() => onCurriculumReady(parsed.target_repo), 800)
              } else {
                logger.error('ProjectSelector', 'load-curriculum failed', saveData.error)
                setErrorMsg(saveData.error || 'Failed to save curriculum')
                setPhase('error')
              }
            }
          } else if (eventName === 'error') {
            const parsed = JSON.parse(data)
            logger.error('ProjectSelector', 'generate-curriculum SSE error', parsed.message)
            setErrorMsg(parsed.message || 'Unknown error')
            setPhase('error')
          }
        }
      }
    } catch (err) {
      if (err.name !== 'AbortError') {
        logger.error('ProjectSelector', 'generate-curriculum error', err.message)
        setErrorMsg(`Error: ${err.message}`)
        setPhase('error')
      }
    }
  }

  function handleCancel() {
    abortRef.current?.abort()
    setPhase('idle')
    setStatusLines([])
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && phase === 'idle') handleAnalyze()
  }

  // ── Render ────────────────────────────────────────────────────────────────
  const complexity = repoInfo?.complexity
  const cx = complexity ? COMPLEXITY_COLORS[complexity.level] || COMPLEXITY_COLORS.Intermediate : null

  return (
    <div className="selector-screen">
      <div className="selector-card">

        {/* Header */}
        <div className="selector-header">
          <div className="selector-logo">
            <span className="selector-logo-bracket">&lt;</span>
            <span className="selector-logo-text">Coding Tutor</span>
            <span className="selector-logo-bracket">/&gt;</span>
          </div>
          <p className="selector-tagline">Learn Python by building something real</p>
        </div>

        {/* Two paths */}
        <div className="selector-paths">

          {/* Path A — GitHub project */}
          <div className="selector-path">
            <div className="selector-path-label">Learn from a GitHub project</div>
            <p className="selector-path-desc">
              Paste any public Python repo URL. The tutor analyses it and builds
              a custom curriculum — from the basics you need all the way to
              reproducing that exact project.
            </p>

            <div className="selector-url-row">
              <input
                className="selector-url-input"
                type="text"
                placeholder="https://github.com/owner/repo"
                value={url}
                onChange={e => setUrl(e.target.value)}
                onKeyDown={handleKeyDown}
                disabled={phase === 'analyzing' || phase === 'generating'}
              />
              {(phase === 'idle' || phase === 'error') && (
                <button
                  className="btn btn-primary selector-analyze-btn"
                  onClick={handleAnalyze}
                  disabled={!url.trim()}
                >
                  Analyse
                </button>
              )}
              {phase === 'analyzing' && (
                <button className="btn selector-analyze-btn" disabled>
                  Fetching...
                </button>
              )}
            </div>

            {/* Error */}
            {phase === 'error' && (
              <div className="selector-error">{errorMsg}</div>
            )}

            {/* Repo card */}
            {repoInfo && phase === 'ready' && (
              <div className="selector-repo-card">
                <div className="selector-repo-top">
                  <div>
                    <div className="selector-repo-name">{repoInfo.full_name}</div>
                    {repoInfo.description && (
                      <div className="selector-repo-desc">{repoInfo.description}</div>
                    )}
                  </div>
                  <div
                    className="selector-complexity-badge"
                    style={{ color: cx.color, background: cx.bg, borderColor: cx.border }}
                  >
                    {complexity.level}
                  </div>
                </div>

                {repoInfo.frameworks.length > 0 && (
                  <div className="selector-tags">
                    {repoInfo.frameworks.map(f => (
                      <span key={f} className="selector-tag">{f}</span>
                    ))}
                  </div>
                )}

                {complexity.concepts.length > 0 && (
                  <div className="selector-concepts">
                    <span className="selector-concepts-label">Python concepts in this repo: </span>
                    {complexity.concepts.join(', ')}
                  </div>
                )}

                <div className="selector-stats">
                  <span>~{complexity.total_lines} lines</span>
                  <span>{repoInfo.stars} stars</span>
                  <span>{repoInfo.language}</span>
                </div>

                <button
                  className="btn btn-primary selector-generate-btn"
                  onClick={handleGenerate}
                >
                  Build my curriculum &amp; start learning
                </button>
              </div>
            )}

            {/* Generating progress */}
            {phase === 'generating' && (
              <div className="selector-progress">
                <div className="selector-progress-spinner" />
                <div className="selector-progress-lines">
                  {statusLines.map((line, i) => (
                    <div key={i} className="selector-progress-line">{line}</div>
                  ))}
                </div>
                <button className="btn selector-cancel-btn" onClick={handleCancel}>
                  Cancel
                </button>
              </div>
            )}
          </div>

          <div className="selector-divider">
            <span>or</span>
          </div>

          {/* Path B — built-in curriculum */}
          <div className="selector-path selector-path-builtin">
            <div className="selector-path-label">Use built-in curriculum</div>
            <p className="selector-path-desc">
              A structured Python course covering variables, data types,
              conditionals, lists, loops, and functions — taught step by step
              with exercises.
            </p>
            <button className="btn btn-more selector-builtin-btn" onClick={onStartBuiltIn}>
              Start built-in course
            </button>
          </div>

        </div>
      </div>
    </div>
  )
}
