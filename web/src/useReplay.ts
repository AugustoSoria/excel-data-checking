// Reproduce los eventos grabados de un ejemplo con sus tiempos reales, acelerados: así se ve a
// los agentes trabajar sin gastar tokens.

import { useCallback, useEffect, useRef, useState } from 'react'
import type { PipelineEvent } from './api'
import { applyAll, applyEvent, initialStage, type StageState } from './agents'

const MIN_STEP_MS = 60
const MAX_STEP_MS = 1300 // las esperas largas (el modelo pensando) se acortan

export function useReplay(events: PipelineEvent[] | null, autoplay = true) {
  const [state, setState] = useState<StageState>(initialStage)
  const [index, setIndex] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(2)
  const timer = useRef<number | undefined>(undefined)

  // Ejemplo nuevo: empieza de cero.
  useEffect(() => {
    window.clearTimeout(timer.current)
    setState(initialStage())
    setIndex(0)
    setPlaying(!!events?.length && autoplay)
  }, [events, autoplay])

  useEffect(() => {
    if (!playing || !events) return
    if (index >= events.length) {
      setPlaying(false)
      return
    }
    const prev = index === 0 ? 0 : events[index - 1].t
    const wait = index === 0 ? 500 : Math.min(MAX_STEP_MS, Math.max(MIN_STEP_MS, ((events[index].t - prev) * 1000) / speed))
    timer.current = window.setTimeout(() => {
      setState((s) => applyEvent(s, events[index]))
      setIndex((i) => i + 1)
    }, wait)
    return () => window.clearTimeout(timer.current)
  }, [playing, index, events, speed])

  const restart = useCallback(() => {
    window.clearTimeout(timer.current)
    setState(initialStage())
    setIndex(0)
    setPlaying(true)
  }, [])

  const skip = useCallback(() => {
    if (!events) return
    window.clearTimeout(timer.current)
    setState(applyAll(events))
    setIndex(events.length)
    setPlaying(false)
  }, [events])

  const finished = !!events && index >= events.length
  return { state, playing, setPlaying, speed, setSpeed, restart, skip, finished, progress: events?.length ? index / events.length : 0 }
}
