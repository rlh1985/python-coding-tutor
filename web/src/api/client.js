export async function getState() {
  const resp = await fetch('/api/state')
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}

export async function getCurriculum() {
  const resp = await fetch('/api/curriculum')
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}
