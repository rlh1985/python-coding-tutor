import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import rehypeHighlight from 'rehype-highlight'
import { useSSEStream } from '../hooks/useSSEStream'
import { fixStreamingMarkdown } from '../hooks/fixMarkdown'

export default function ChatPanel({ topicTitle, stepDesc, editorCode, onCollapse }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const chatStream = useSSEStream()
  const bottomRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  function sendMessage() {
    if (!input.trim() || isStreaming) return
    const userMsg = input.trim()
    setInput('')

    setMessages(prev => [
      ...prev,
      { role: 'user', content: userMsg },
      { role: 'tutor', content: '' },
    ])
    setIsStreaming(true)

    chatStream.startStream('/api/chat', {
      message: userMsg,
      topic_title: topicTitle,
      step_desc: stepDesc || '',
      editor_code: editorCode || '',
    }, {
      onToken: (token) =>
        setMessages(prev => {
          const updated = [...prev]
          const last = updated[updated.length - 1]
          updated[updated.length - 1] = { ...last, content: last.content + token }
          return updated
        }),
      onDone: () => setIsStreaming(false),
      onError: (err) => {
        setMessages(prev => {
          const updated = [...prev]
          const last = updated[updated.length - 1]
          updated[updated.length - 1] = { ...last, content: `Error: ${err}` }
          return updated
        })
        setIsStreaming(false)
      },
    })
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  return (
    <div className="panel chat-panel">
      <div className="panel-header">
        <span>CHAT</span>
        {isStreaming && <span className="streaming-dot" />}
        <button className="panel-toggle-btn" onClick={onCollapse} title="Hide chat">◀</button>
      </div>
      <div className="panel-body chat-body">
        {messages.length === 0 && (
          <span className="placeholder">Ask the tutor anything...</span>
        )}
        {messages.map((msg, i) => (
          <div key={i} className={`chat-msg chat-msg-${msg.role}`}>
            {msg.role === 'user' ? (
              <div className="chat-bubble-user">{msg.content}</div>
            ) : (
              <div className="chat-bubble-tutor markdown-content">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  rehypePlugins={[[rehypeHighlight, { ignoreMissing: true }]]}
                >
                  {fixStreamingMarkdown(msg.content) || '\u00a0'}
                </ReactMarkdown>
              </div>
            )}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>
      <div className="chat-input-area">
        {editorCode?.trim() && (
          <div className="chat-code-badge">
            ⌨ editor code included
          </div>
        )}
        <textarea
          className="chat-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask a question… (Enter to send)"
          rows={2}
          disabled={isStreaming}
        />
        <button
          className="btn btn-primary chat-send-btn"
          onClick={sendMessage}
          disabled={isStreaming || !input.trim()}
        >
          Send
        </button>
      </div>
    </div>
  )
}
