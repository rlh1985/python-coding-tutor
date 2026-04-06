export default function ActionBar({ phase, onAction, onSubmit, editorCode, isStreaming }) {
  if (phase === 'exercise') {
    return (
      <div className="action-bar">
        <button
          className="btn btn-primary"
          onClick={() => onSubmit(editorCode)}
          disabled={isStreaming}
        >
          Submit Answer
        </button>
      </div>
    )
  }

  return (
    <div className="action-bar">
      <button
        className="btn btn-yes"
        onClick={() => onAction('yes')}
        disabled={isStreaming}
      >
        ✓ Yes, got it
      </button>
      <button
        className="btn btn-no"
        onClick={() => onAction('no')}
        disabled={isStreaming}
      >
        ✗ Explain differently
      </button>
      <button
        className="btn btn-more"
        onClick={() => onAction('more')}
        disabled={isStreaming}
      >
        + More detail
      </button>
    </div>
  )
}
