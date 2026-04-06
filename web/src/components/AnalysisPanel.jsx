import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import rehypeHighlight from 'rehype-highlight'
import { fixStreamingMarkdown } from '../hooks/fixMarkdown'

export default function AnalysisPanel({ content, isStreaming }) {
  return (
    <div className="panel analysis-panel">
      <div className="panel-header">
        <span>ANALYSIS</span>
        {isStreaming && <span className="streaming-dot" />}
      </div>
      <div className="panel-body analysis-body">
        {content ? (
          <div className="markdown-content">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              rehypePlugins={[[rehypeHighlight, { ignoreMissing: true }]]}
            >
              {fixStreamingMarkdown(content)}
            </ReactMarkdown>
          </div>
        ) : (
          <span className="placeholder">
            {isStreaming ? 'Analyzing...' : 'Start typing to get real-time feedback'}
          </span>
        )}
      </div>
    </div>
  )
}
