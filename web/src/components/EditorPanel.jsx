import Editor from '@monaco-editor/react'

export default function EditorPanel({ code, onChange }) {
  return (
    <div className="panel editor-panel">
      <div className="panel-header">
        <span className="editor-tab">answer.py</span>
      </div>
      <div className="panel-body editor-body">
        <Editor
          height="100%"
          defaultLanguage="python"
          theme="vs-dark"
          value={code}
          onChange={(val) => onChange(val ?? '')}
          options={{
            fontSize: 14,
            fontFamily: 'Consolas, "Courier New", monospace',
            minimap: { enabled: false },
            automaticLayout: true,
            lineNumbers: 'on',
            wordWrap: 'on',
            scrollBeyondLastLine: false,
            padding: { top: 16 },
            renderLineHighlight: 'all',
            cursorBlinking: 'smooth',
            bracketPairColorization: { enabled: true },
          }}
        />
      </div>
    </div>
  )
}
