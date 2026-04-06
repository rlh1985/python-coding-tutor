import { useState, useEffect, useRef } from 'react'
import TitleBar from './components/TitleBar'
import ChatPanel from './components/ChatPanel'
import LessonPanel from './components/LessonPanel'
import EditorPanel from './components/EditorPanel'
import AnalysisPanel from './components/AnalysisPanel'
import ActionBar from './components/ActionBar'
import ProjectSelector from './components/ProjectSelector'
import { useSSEStream } from './hooks/useSSEStream'
import { useDebounce } from './hooks/useDebounce'
import { getState } from './api/client'
import { logger } from './hooks/logger.js'
import './App.css'

export default function App() {
  // 'landing' → project selector screen, 'tutor' → main tutor UI
  // Persist across refreshes so the user lands back in the tutor, not the selector
  const [appMode, setAppMode] = useState(() => {
    try { return localStorage.getItem('tutor-app-mode') || 'landing' }
    catch { return 'landing' }
  })
  const [targetRepo, setTargetRepo] = useState(() => {
    try {
      const stored = localStorage.getItem('tutor-target-repo')
      return stored ? JSON.parse(stored) : null
    } catch { return null }
  })

  // UI state
  const [chatVisible, setChatVisible] = useState(true)

  // Tutor state from backend
  const [tutorState, setTutorState] = useState(null)
  const [topicMeta, setTopicMeta] = useState(null)

  // Panel content
  const [lessonContent, setLessonContent] = useState('')
  const [editorCode, setEditorCode] = useState('')
  const [analysisContent, setAnalysisContent] = useState('')
  const [gradeResult, setGradeResult] = useState(null)

  // Streaming flags
  const [lessonStreaming, setLessonStreaming] = useState(false)
  const [analysisStreaming, setAnalysisStreaming] = useState(false)
  const [lessonError, setLessonError] = useState(null)

  const lessonStream = useSSEStream()
  const analysisStream = useSSEStream()

  // Debounce editor input for analysis
  const debouncedCode = useDebounce(editorCode, 1500)

  // Track exercise context for analysis requests
  const exerciseRef = useRef('')

  // Track current topic index to detect topic changes
  const topicIndexRef = useRef(null)

  // ── Load initial state ──────────────────────────────────────────────────────

  useEffect(() => {
    // On first visit (no stored mode), check if there is existing progress on
    // the backend. If so, skip the landing screen and resume the tutor directly.
    const storedMode = (() => { try { return localStorage.getItem('tutor-app-mode') } catch { return null } })()

    if (!storedMode) {
      getState().then((data) => {
        const hasProgress = data.state.topic_index > 0 || data.state.step_index > 0 || data.state.phase === 'exercise'
        if (hasProgress || data.is_generated) {
          // Resume existing session automatically
          logger.info('App', 'auto-resuming existing session')
          goToTutor(data.target_repo || null)
        }
        // else: stay on landing screen
      }).catch(() => { /* stay on landing */ })
      return
    }

    if (appMode !== 'tutor') return
    getState().then((data) => {
      setTutorState(data.state)
      setTopicMeta(data.topic)
      if (data.target_repo) setTargetRepo(data.target_repo)
      exerciseRef.current = data.topic.exercise
      topicIndexRef.current = data.state.topic_index
      streamAction('load')
    }).catch(console.error)
  }, [appMode])

  // ── Stream lesson content ───────────────────────────────────────────────────

  function streamAction(action) {
    setLessonContent('')
    setGradeResult(null)
    setLessonError(null)
    setLessonStreaming(true)

    lessonStream.startStream('/api/action', { action }, {
      onToken: (token) => setLessonContent((prev) => prev + token),
      onEvent: (name, data) => {
        if (name === 'done' && data.new_state) {
          setTutorState(data.new_state)
        }
      },
      onDone: () => setLessonStreaming(false),
      onError: (msg) => { setLessonError(msg); setLessonStreaming(false) },
    })
  }

  // ── Handle teaching actions (yes/no/more) ───────────────────────────────────

  function handleAction(action) {
    setEditorCode('')
    setAnalysisContent('')
    streamAction(action)
  }

  // ── Handle exercise submission ──────────────────────────────────────────────

  function handleSubmit(code) {
    setLessonContent('')
    setGradeResult(null)
    setLessonStreaming(true)

    lessonStream.startStream('/api/submit', { answer: code }, {
      onToken: (token) => setLessonContent((prev) => prev + token),
      onEvent: (name, data) => {
        if (name === 'grade') {
          setGradeResult(data)
        }
        if (name === 'done' && data.new_state) {
          const newState = data.new_state
          setTutorState(newState)

          // If we moved to a new topic, fetch fresh meta
          if (newState.topic_index !== topicIndexRef.current) {
            topicIndexRef.current = newState.topic_index
            getState().then((fresh) => {
              setTopicMeta(fresh.topic)
              exerciseRef.current = fresh.topic.exercise
            })
          }
        }
      },
      onDone: () => setLessonStreaming(false),
      onError: (msg) => { setLessonError(msg); setLessonStreaming(false) },
    })
  }

  // ── Real-time analysis while typing ─────────────────────────────────────────

  useEffect(() => {
    if (!debouncedCode || !tutorState) return
    setAnalysisContent('')
    setAnalysisStreaming(true)

    analysisStream.startStream('/api/analyze', {
      code: debouncedCode,
      exercise: exerciseRef.current,
      phase: tutorState.phase,
    }, {
      onToken: (token) => setAnalysisContent((prev) => prev + token),
      onDone: () => setAnalysisStreaming(false),
    })
  }, [debouncedCode])

  // ── Render ──────────────────────────────────────────────────────────────────

  // ── Landing screen ────────────────────────────────────────────────────────────

  function goToTutor(repo = null) {
    logger.info('App', repo ? `starting project curriculum: ${repo.name}` : 'starting built-in curriculum')
    if (repo) {
      setTargetRepo(repo)
      localStorage.setItem('tutor-target-repo', JSON.stringify(repo))
    } else {
      setTargetRepo(null)
      localStorage.removeItem('tutor-target-repo')
    }
    setTutorState(null)
    setTopicMeta(null)
    setLessonContent('')
    localStorage.setItem('tutor-app-mode', 'tutor')
    setAppMode('tutor')
  }

  function goToLanding() {
    logger.info('App', 'returning to project selector')
    localStorage.setItem('tutor-app-mode', 'landing')
    setAppMode('landing')
  }

  if (appMode === 'landing') {
    return (
      <ProjectSelector
        onStartBuiltIn={() => {
          fetch('/api/reset-curriculum', { method: 'POST' }).finally(() => goToTutor())
        }}
        onCurriculumReady={(repo) => goToTutor(repo)}
      />
    )
  }

  if (!tutorState || !topicMeta) {
    return (
      <div className="loading">
        <span>Connecting to tutor...</span>
      </div>
    )
  }

  return (
    <div className="app">
      <TitleBar
        topicTitle={topicMeta.title}
        stepIndex={tutorState.step_index}
        totalSteps={topicMeta.total_steps}
        phase={tutorState.phase}
        targetRepo={targetRepo}
        onChangeProject={goToLanding}
      />
      <div className="main-area" style={{ gridTemplateColumns: chatVisible ? '200px 1.5fr 2fr 1fr' : '1.5fr 2fr 1fr' }}>
        {chatVisible && (
          <ChatPanel
            topicTitle={topicMeta.title}
            stepDesc={topicMeta.current_step_desc}
            editorCode={editorCode}
            onCollapse={() => setChatVisible(false)}
          />
        )}
        <LessonPanel
          content={lessonContent}
          gradeResult={gradeResult}
          isStreaming={lessonStreaming}
          error={lessonError}
          chatVisible={chatVisible}
          onExpandChat={() => setChatVisible(true)}
        />
        <EditorPanel
          code={editorCode}
          onChange={setEditorCode}
        />
        <AnalysisPanel
          content={analysisContent}
          isStreaming={analysisStreaming}
        />
      </div>
      <ActionBar
        phase={tutorState.phase}
        onAction={handleAction}
        onSubmit={handleSubmit}
        editorCode={editorCode}
        isStreaming={lessonStreaming}
      />
    </div>
  )
}
