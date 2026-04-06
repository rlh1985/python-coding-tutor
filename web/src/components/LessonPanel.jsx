import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import rehypeHighlight from 'rehype-highlight'
import { fixStreamingMarkdown } from '../hooks/fixMarkdown'
import { logger } from '../hooks/logger.js'

export default function LessonPanel({ content, gradeResult, isStreaming, error, chatVisible, onExpandChat }) {
  const gradeColors = { PASS: '#4ec9b0', PARTIAL: '#dcdcaa', FAIL: '#f44747' }
  const gradeColor = gradeResult ? gradeColors[gradeResult] : null

  if (content) {
    const hasFences = /```/.test(content)
    logger.debug('LessonPanel', `render: len=${content.length} hasFences=${hasFences} streaming=${isStreaming}`)
  }

  return (
    <div className="panel lesson-panel">
      <div className="panel-header">
        {!chatVisible && (
          <button className="panel-toggle-btn" onClick={onExpandChat} title="Show chat">▶</button>
        )}
        <span>LESSON</span>
        {isStreaming && <span className="streaming-dot" />}
      </div>
      <div className="panel-body lesson-body">
        {gradeResult && (
          <div className="grade-badge" style={{ color: gradeColor, borderColor: gradeColor }}>
            {gradeResult}
          </div>
        )}
        {error && (
          <div style={{ color: '#f44747', fontSize: 12, marginBottom: 8 }}>
            Error: {error}
          </div>
        )}
        {content ? (
          <div className="markdown-content">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              rehypePlugins={[[rehypeHighlight, { ignoreMissing: true }]]}
            >
              {fixStreamingMarkdown(content)}
            </ReactMarkdown>
          </div>
        ) : !isStreaming ? (
          <span className="placeholder">Loading lesson...</span>
        ) : null}
      </div>
    </div>
  )
}
