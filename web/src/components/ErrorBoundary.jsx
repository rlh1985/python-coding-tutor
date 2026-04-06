import { Component } from 'react'
import { logger } from '../hooks/logger.js'

/**
 * Catches any React render crash and shows a readable error screen
 * instead of a blank page. Without this, React silently shows nothing.
 */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null, info: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    logger.error('ErrorBoundary', error.message, {
      stack: error.stack?.slice(0, 500),
      component: info.componentStack?.split('\n')[1]?.trim(),
    })
  }

  render() {
    if (this.state.error) {
      return (
        <div style={{
          minHeight: '100vh',
          background: '#1e1e1e',
          color: '#d4d4d4',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          fontFamily: 'Consolas, monospace',
          padding: '32px',
          gap: '16px',
        }}>
          <div style={{ fontSize: 14, color: '#f44747', fontWeight: 700 }}>
            App crashed — {this.state.error.message}
          </div>
          <div style={{ fontSize: 11, color: '#858585', maxWidth: 600, whiteSpace: 'pre-wrap' }}>
            {this.state.error.stack?.split('\n').slice(0, 6).join('\n')}
          </div>
          <button
            onClick={() => { this.setState({ error: null, info: null }); window.location.reload() }}
            style={{
              marginTop: 8,
              padding: '6px 18px',
              background: '#007acc',
              border: 'none',
              borderRadius: 3,
              color: '#fff',
              cursor: 'pointer',
              fontFamily: 'inherit',
              fontSize: 13,
            }}
          >
            Reload
          </button>
          <div style={{ fontSize: 11, color: '#858585' }}>
            Error details have been written to the debug log.
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
