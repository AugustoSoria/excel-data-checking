// La sesión en vivo: los datos cargados y la conversación (una pregunta tras otra sobre el mismo
// archivo). Solo la última pregunta puede estar corriendo.

import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, api, listen, type DataSummary, type PipelineEvent } from './api'
import { applyEvent, initialStage, type StageState } from './agents'

export type Source = { kind: 'ej'; slug: string } | { kind: 'up'; name: string }

export interface Turn {
  id: string
  question: string
  stage: StageState
  started: number
}

export function useLive(onQuota: () => void) {
  const [sid, setSid] = useState<string | null>(null)
  const [source, setSource] = useState<Source | null>(null)
  const [data, setData] = useState<DataSummary | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const received = useRef(0)
  const stop = useRef<(() => void) | null>(null)

  useEffect(() => () => stop.current?.(), [])

  const session = useCallback(
    async (fresh = false) => {
      if (sid && !fresh) return sid
      const { id } = await api.newSession()
      setSid(id)
      return id
    },
    [sid],
  )

  const update = (rid: string, f: (s: StageState) => StageState) =>
    setTurns((ts) => ts.map((t) => (t.id === rid ? { ...t, stage: f(t.stage) } : t)))

  function follow(rid: string) {
    stop.current?.()
    stop.current = listen(
      rid,
      received.current,
      (e: PipelineEvent) => {
        received.current += 1
        update(rid, (s) => applyEvent(s, e))
      },
      () => {
        stop.current = null
        onQuota()
      },
    )
  }

  function clear() {
    stop.current?.()
    stop.current = null
    received.current = 0
    setTurns([])
    setError(null)
  }

  async function load(src: Source, file?: File) {
    setLoading(true)
    setError(null)
    setSource(src)
    clear()
    try {
      const attempt = async (fresh: boolean) => {
        const id = await session(fresh)
        return src.kind === 'ej' ? api.loadExample(id, src.slug) : api.upload(id, file!)
      }
      try {
        setData(await attempt(false))
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) setData(await attempt(true)) // la sesión venció
        else throw e
      }
    } catch (e) {
      setData(null)
      setSource(null)
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }

  async function ask(question: string, review: boolean) {
    if (!sid || !question.trim()) return
    setError(null)
    stop.current?.()
    received.current = 0
    try {
      const { id } = await api.ask(sid, question.trim(), review)
      setTurns((ts) => [...ts, { id, question: question.trim(), stage: { ...initialStage(), phase: 'running' }, started: Date.now() }])
      follow(id)
    } catch (e) {
      setError((e as Error).message)
      onQuota()
    }
  }

  async function approve(rid: string, plan: string[] | null) {
    try {
      await api.approve(rid, plan)
      update(rid, (s) => ({ ...s, phase: 'running' }))
      follow(rid)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  // Cancelar en la etapa del plan: la pregunta se descarta.
  function cancel(rid: string) {
    stop.current?.()
    stop.current = null
    setTurns((ts) => ts.filter((t) => t.id !== rid))
  }

  async function retry(rid: string) {
    try {
      await api.retry(rid)
      update(rid, (s) => ({ ...s, phase: 'running', error: null }))
      follow(rid)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const last = turns.at(-1)
  const busy = !!last && (last.stage.phase === 'running' || last.stage.phase === 'plan')

  return { sid, source, data, loading, error, turns, busy, load, ask, approve, cancel, retry, clear }
}

export type Live = ReturnType<typeof useLive>
