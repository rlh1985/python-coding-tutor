export default function TitleBar({ topicTitle, stepIndex, totalSteps, phase, targetRepo, onChangeProject }) {
  const stepLabel =
    phase === 'exercise'
      ? 'Exercise'
      : `Step ${stepIndex + 1} of ${totalSteps}`

  const phaseLabel = phase === 'exercise' ? 'Exercise' : 'Teaching'

  return (
    <div className="titlebar">
      <span className="titlebar-app">Coding Tutor</span>
      <span className="titlebar-sep">|</span>
      {targetRepo ? (
        <span className="titlebar-repo" title={targetRepo.url}>
          Building: <strong>{targetRepo.name}</strong>
        </span>
      ) : (
        <span className="titlebar-topic">{topicTitle}</span>
      )}
      <span className="titlebar-step">— {stepLabel}</span>
      <span className={`titlebar-phase phase-${phase}`}>[{phaseLabel}]</span>
      <button className="titlebar-change-btn" onClick={onChangeProject} title="Choose a different project">
        change project
      </button>
    </div>
  )
}
