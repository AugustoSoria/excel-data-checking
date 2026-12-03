// Una corrida grabada: se reproduce el trabajo de los agentes con sus tiempos reales (acelerados)
// y después se muestra el informe, sin gastar tokens.

import { motion } from 'motion/react'
import { FastForward, Pause, Play, PlayCircle, RotateCcw, Upload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type Example, type ExampleDetail, type Info } from '../api'
import { useReplay } from '../useReplay'
import { AgentStage } from './AgentStage'
import { Question, Thread, TopBar } from './Chat'
import { Report } from './Report'

interface Props {
  example: Example
  info: Info | null
  onMenu: () => void
  onTry: () => void
}

export function ExampleView({ example: ex, info, onMenu, onTry }: Props) {
  const [detail, setDetail] = useState<{ id: string; data: ExampleDetail } | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    api
      .example(ex.id)
      .then((d) => alive && setDetail({ id: ex.id, data: d }))
      .catch((e) => alive && setError(e.message))
    return () => {
      alive = false
    }
  }, [ex.id])

  const d = detail?.id === ex.id ? detail.data : null
  const replay = useReplay(d?.eventos ?? null)
  const hasEvents = !!d?.eventos?.length
  const showReport = d && (!hasEvents || replay.finished)
  const models = info?.modelos ?? { grande: ex.modelo, chico: null }

  return (
    <>
      <TopBar onMenu={onMenu}>
        <PlayCircle className="size-4 shrink-0 text-planner" />
        <span className="truncate font-medium text-ink">{ex.titulo}</span>
        <span className="shrink-0 text-ink-3 max-sm:hidden">· corrida grabada</span>
      </TopBar>

      <Thread follow={ex.id}>
        <Question text={ex.pregunta} />
        {error && <p className="text-sm text-red-300">No se pudo cargar la corrida: {error}</p>}
        {!d && !error && <div className="h-28 animate-pulse rounded-xl border border-line bg-surface/60" />}
        {hasEvents && (
          <AgentStage
            key={`etapa-${ex.id}`}
            state={replay.finished ? { ...replay.state, phase: 'done' } : replay.state}
            models={models}
            roles={info?.roles}
            footer={<ReplayControls replay={replay} />}
          />
        )}
        {showReport && (
          <Report
            key={`informe-${ex.id}`}
            markdown={d.markdown}
            files={d.archivos}
            pdf={d.pdf}
            meta={{ model: ex.modelo, tokens: ex.tokens, seconds: ex.segundos, date: ex.fecha, trace: ex.traza }}
          />
        )}
      </Thread>

      <div className="shrink-0 px-4 pb-4 sm:px-6">
        <div className="mx-auto flex max-w-3xl items-center gap-3 rounded-xl border border-line bg-surface px-4 py-2.5">
          <p className="flex-1 text-[13px] text-ink-3">Es una corrida real grabada: se reproduce sin gastar tokens.</p>
          <button type="button" onClick={onTry} className="flex shrink-0 items-center gap-1.5 rounded-lg bg-ink px-3 py-1.5 text-xs font-semibold text-bg hover:opacity-90">
            <Upload className="size-3.5" /> Probá con tus datos
          </button>
        </div>
      </div>
    </>
  )
}

function ReplayControls({ replay }: { replay: ReturnType<typeof useReplay> }) {
  const btn = 'flex items-center gap-1 rounded-md px-2 py-1 text-xs text-ink-3 transition-colors hover:bg-white/5 hover:text-ink'
  return (
    <div className="flex items-center gap-2 border-t border-line px-3 py-1.5">
      {replay.finished ? (
        <button type="button" className={btn} onClick={replay.restart}>
          <RotateCcw className="size-3.5" /> Ver de nuevo
        </button>
      ) : (
        <button type="button" className={btn} onClick={() => replay.setPlaying(!replay.playing)}>
          {replay.playing ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
          {replay.playing ? 'Pausar' : 'Seguir'}
        </button>
      )}
      <div className="flex items-center">
        {[1, 2, 4].map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => replay.setSpeed(s)}
            className={`rounded px-1.5 py-0.5 font-mono text-[11px] ${replay.speed === s ? 'bg-surface-2 text-ink' : 'text-ink-3 hover:text-ink-2'}`}
          >
            {s}×
          </button>
        ))}
      </div>
      <div className="mx-1 h-0.5 min-w-12 flex-1 overflow-hidden rounded-full bg-line">
        <motion.div className="h-full rounded-full bg-gradient-to-r from-planner via-analyst to-reporter" animate={{ width: `${replay.progress * 100}%` }} />
      </div>
      {!replay.finished && (
        <button type="button" className={btn} onClick={replay.skip}>
          <FastForward className="size-3.5" /> Ir al informe
        </button>
      )}
    </div>
  )
}
