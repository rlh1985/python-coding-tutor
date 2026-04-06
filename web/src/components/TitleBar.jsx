export default function TitleBar({ topicTitle, stepIndex, totalSteps, phase }) {
  const stepLabel =
    phase === 'exercise'
      ? 'Exercise'
      : `Step ${stepIndex + 1} of ${totalSteps}`

  const phaseLabel = phase === 'exercise' ? 'Exercise' : 'Teaching'

  return (
    <div className="titlebar">
      <span className="titlebar-app">Coding Tutor</span>
      <span className="titlebar-sep">|</span>
      <span className="titlebar-topic">{topicTitle}</span>
      <span className="titlebar-step">— {stepLabel}</span>
      <span className={`titlebar-phase phase-${phase}`}>[{phaseLabel}]</span>
    </div>
  )
}
