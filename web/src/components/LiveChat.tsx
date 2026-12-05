// La conversación en vivo sobre el archivo cargado: cada pregunta muestra a los agentes trabajando
// y después el informe. Abajo, el campo para preguntar.

import { AnimatePresence, motion } from 'motion/react'
import { AlertCircle, ArrowUp, ChevronDown, FileSpreadsheet, ListChecks, Loader2, PlayCircle, Plus, RotateCcw, Sparkles, Table2, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Column, DataSummary, Info } from '../api'
import type { Live, Source } from '../useLive'
import { AgentStage } from './AgentStage'
import { DataViewer } from './DataViewer'
import { Logo, Question, Thread, TopBar } from './Chat'
import { Callout, Report } from './Report'

interface Props {
  live: Live
  info: Info | null
  onMenu: () => void
  onPick: (src: Source, file?: File) => void
  onExample: () => void
}

export function LiveChat({ live, info, onMenu, onPick, onExample }: Props) {
  const [question, setQuestion] = useState('')
  const [review, setReview] = useState(true)
  const [now, setNow] = useState(() => Date.now())
  const [drag, setDrag] = useState(false)
  const [viewer, setViewer] = useState(false)
  const closeViewer = useCallback(() => setViewer(false), [])
  const { data, turns, busy } = live

  // Reloj mientras corre (entre evento y evento el tiempo sigue).
  const running = turns.at(-1)?.stage.phase === 'running'
  useEffect(() => {
    if (!running) return
    const t = window.setInterval(() => setNow(Date.now()), 250)
    return () => window.clearInterval(t)
  }, [running])

  const noKey = !!info && !info.modelos
  const noQuota = info?.preguntas_restantes === 0
  const canAsk = !!data && !busy && !noKey && !noQuota

  function send(q: string) {
    if (!canAsk || !q.trim()) return
    live.ask(q, review)
    setQuestion('')
  }

  return (
    <>
      <TopBar
        onMenu={onMenu}
        actions={
          turns.length > 0 &&
          !busy && (
            <button type="button" onClick={live.clear} className="flex items-center gap-1.5 text-xs text-ink-3 hover:text-ink">
              <RotateCcw className="size-3.5" /> Limpiar
            </button>
          )
        }
      >
        {data ? (
          <>
            <DataScope data={data} />
            <button
              type="button"
              onClick={() => setViewer(true)}
              title="Ver las filas del archivo para comprobar las respuestas"
              className="flex shrink-0 items-center gap-1.5 rounded-md border border-line px-2 py-1 text-xs text-ink-2 hover:border-line-strong hover:text-ink"
            >
              <Table2 className="size-3.5" /> <span className="max-sm:hidden">Ver datos</span>
            </button>
          </>
        ) : (
          <span className="text-ink-3">Sin datos cargados</span>
        )}
      </TopBar>

      <Thread
        follow={turns.length}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          const f = e.dataTransfer.files[0]
          if (f) onPick({ kind: 'up', name: f.name }, f)
        }}
      >
        {!data && <EmptyState info={info} loading={live.loading} drag={drag} onPick={onPick} onExample={onExample} />}

        {data && turns.length === 0 && (
          <Suggestions data={data} disabled={!canAsk} onAsk={send} onView={() => setViewer(true)} />
        )}

        {turns.map((t, i) => {
          const last = i === turns.length - 1
          const s = t.stage
          const elapsed = s.report?.segundos ?? (s.phase === 'running' && last ? (now - t.started) / 1000 : s.t)
          return (
            <div key={t.id} className="space-y-4">
              <Question text={t.question} />
              <AgentStage state={s} models={info?.modelos ?? null} roles={info?.roles} elapsed={elapsed}>
                {s.phase === 'plan' && (
                  <PlanEditor
                    key={s.plan.join('|')}
                    plan={s.plan}
                    max={info?.max_subpreguntas ?? 6}
                    onApprove={(p) => live.approve(t.id, p)}
                    onCancel={() => live.cancel(t.id)}
                  />
                )}
              </AgentStage>
              {s.phase === 'error' && (
                <Callout icon={AlertCircle} tone="error">
                  <span>{s.error}</span>
                  {last && (
                    <button type="button" onClick={() => live.retry(t.id)} className="ml-3 rounded-md border border-red-300/30 px-2 py-0.5 text-xs hover:bg-red-300/10">
                      Reintentar desde donde quedó
                    </button>
                  )}
                </Callout>
              )}
              {s.report && (
                <Report
                  markdown={s.report.markdown}
                  files={s.report.archivos}
                  pdf={s.report.pdf}
                  meta={{ model: info?.modelos?.grande ?? undefined, tokens: s.report.tokens, seconds: s.report.segundos, fallbacks: s.report.respaldos }}
                />
              )}
            </div>
          )
        })}

        {live.error && (
          <Callout icon={AlertCircle} tone="error">
            {live.error}
          </Callout>
        )}
      </Thread>

      <div className="shrink-0 px-4 pb-4 sm:px-6">
        <form
          className="mx-auto max-w-3xl"
          onSubmit={(e) => {
            e.preventDefault()
            send(question)
          }}
        >
          <div className="flex items-center gap-2 rounded-xl border border-line bg-surface px-2 py-1.5 focus-within:border-planner/50 focus-within:ring-2 focus-within:ring-planner/15">
            <button
              type="button"
              onClick={() => setReview(!review)}
              title={review ? 'Vas a revisar el plan del Planner antes de que se analice' : 'Se analiza sin pedirte que revises el plan'}
              className={`flex shrink-0 items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs transition-colors ${
                review ? 'bg-planner/15 text-planner' : 'text-ink-3 hover:text-ink-2'
              }`}
            >
              <ListChecks className="size-4" /> <span className="max-sm:hidden">Revisar plan</span>
            </button>
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={!data}
              placeholder={data ? 'Preguntá algo sobre tus datos…' : 'Primero subí un archivo o elegí uno de prueba'}
              className="min-w-0 flex-1 bg-transparent py-1.5 text-[14.5px] text-ink placeholder:text-ink-3 focus:outline-none disabled:cursor-not-allowed"
            />
            <button
              type="submit"
              disabled={!canAsk || !question.trim()}
              className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-ink text-bg transition-opacity hover:opacity-90 disabled:opacity-30"
              aria-label="Analizar"
            >
              {busy ? <Loader2 className="size-4 animate-spin" /> : <ArrowUp className="size-4" />}
            </button>
          </div>
          <p className="mt-2 text-center text-[11px] text-ink-3">
            {noKey
              ? 'Esta instalación no tiene API key de Groq: mirá las corridas grabadas.'
              : noQuota
                ? 'Ya usaste las preguntas de hoy: mirá las corridas grabadas.'
                : 'El perfil del archivo y los resultados de las consultas se envían a Groq: no subas datos personales.'}
          </p>
        </form>
      </div>
      <DataViewer open={viewer} sid={live.sid} data={data} onClose={closeViewer} />
    </>
  )
}

function EmptyState({ info, loading, drag, onPick, onExample }: { info: Info | null; loading: boolean; drag: boolean } & Pick<Props, 'onPick' | 'onExample'>) {
  const first = info?.datasets[0]
  return (
    <div className={`flex min-h-[55vh] flex-col items-center justify-center rounded-2xl border border-dashed text-center transition-colors ${drag ? 'border-analyst bg-analyst/5' : 'border-transparent'}`}>
      <Logo size={44} />
      <h1 className="mt-5 text-xl font-semibold tracking-tight text-ink">Preguntale a tu planilla</h1>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-ink-3">
        Cinco agentes con dos modelos de lenguaje planifican, consultan tus datos con SQL y se revisan entre sí. Cada cifra del informe cita la consulta de la que
        sale.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        <button type="button" onClick={onExample} className="flex items-center gap-2 rounded-lg bg-ink px-3.5 py-2 text-sm font-medium text-bg hover:opacity-90">
          <PlayCircle className="size-4" /> Ver una corrida grabada
        </button>
        {first && (
          <button
            type="button"
            disabled={loading}
            onClick={() => onPick({ kind: 'ej', slug: first.slug })}
            className="flex items-center gap-2 rounded-lg border border-line px-3.5 py-2 text-sm text-ink-2 hover:border-line-strong hover:text-ink disabled:opacity-50"
          >
            {loading ? <Loader2 className="size-4 animate-spin" /> : <FileSpreadsheet className="size-4" />} Probar con «{first.titulo}»
          </button>
        )}
      </div>
      <p className="mt-4 text-xs text-ink-3">o arrastrá tu CSV o Excel acá</p>
    </div>
  )
}

function Suggestions({ data, disabled, onAsk, onView }: { data: DataSummary; disabled: boolean; onAsk: (q: string) => void; onView: () => void }) {
  return (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex min-h-[45vh] flex-col items-center justify-center text-center">
      <FileSpreadsheet className="size-8 text-analyst" strokeWidth={1.5} />
      <h2 className="mt-3 text-lg font-semibold text-ink">{data.archivo} está listo</h2>
      <p className="mt-1 text-sm text-ink-3">
        ¿Qué querés saber? Probá con alguna de estas, o{' '}
        <button type="button" onClick={onView} className="text-analyst underline-offset-2 hover:underline">
          mirá los datos
        </button>{' '}
        primero:
      </p>
      <div className="mt-5 flex max-w-xl flex-col gap-2">
        {data.sugerencias.slice(0, 3).map((s) => (
          <button
            key={s}
            type="button"
            disabled={disabled}
            onClick={() => onAsk(s)}
            className="flex items-center gap-2 rounded-lg border border-line bg-surface/60 px-3.5 py-2 text-left text-[13.5px] text-ink-2 transition-colors hover:border-planner/50 hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Sparkles className="size-3.5 shrink-0 text-planner" /> {s}
          </button>
        ))}
      </div>
    </motion.div>
  )
}

const TYPE_LABEL: Record<string, string> = {
  integer: 'entero',
  float: 'número',
  date: 'fecha',
  datetime: 'fecha y hora',
  text: 'texto',
  boolean: 'sí/no',
}

// En la barra: el archivo y su tamaño; al hacer clic, las columnas y lo que se corrigió al leerlo.
function DataScope({ data }: { data: DataSummary }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  // Se cierra con un clic afuera o con Escape.
  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false)
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('pointerdown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])
  const t = data.tablas
  const shape =
    t.length === 1
      ? `${t[0].filas.toLocaleString('es-AR')} filas · ${t[0].columnas.length} columnas`
      : `${t.length} tablas`
  return (
    <div ref={box} className="relative min-w-0">
      <button type="button" onClick={() => setOpen(!open)} className="flex min-w-0 items-center gap-2 rounded-md px-1.5 py-1 hover:bg-white/[0.04]">
        <FileSpreadsheet className="size-4 shrink-0 text-analyst" />
        <span className="truncate font-medium text-ink">{data.archivo}</span>
        <span className="shrink-0 text-ink-3 max-sm:hidden">· {shape}</span>
        <ChevronDown className={`size-3.5 shrink-0 text-ink-3 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            className="scroll-thin absolute top-full left-0 mt-2 max-h-[60vh] w-[min(34rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border border-line-strong bg-surface-2 p-4 shadow-2xl"
          >
            {t.map((tab) => (
              <div key={tab.nombre} className="not-first:mt-4">
                <div className="text-xs text-ink-3">
                  tabla <code className="font-mono text-ink-2">{tab.nombre}</code> · {tab.filas.toLocaleString('es-AR')} filas
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {tab.columnas.map((c) => (
                    <ColumnChip key={c.nombre} c={c} />
                  ))}
                </div>
                {tab.avisos.length > 0 && (
                  <ul className="mt-3 space-y-1 text-xs text-ink-3">
                    {tab.avisos.map((a, i) => (
                      <li key={i} className="flex gap-2">
                        <span className="text-visualizer">✓</span> {a}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function ColumnChip({ c }: { c: Column }) {
  return (
    <span title={`En el archivo: ${c.original}`} className="rounded-md border border-line bg-bg/50 px-1.5 py-0.5 text-[11.5px]">
      <span className="text-ink">{c.original}</span> <span className="text-ink-3">{TYPE_LABEL[c.tipo] ?? c.tipo}</span>
    </span>
  )
}

function PlanEditor({ plan, max, onApprove, onCancel }: { plan: string[]; max: number; onApprove: (p: string[] | null) => void; onCancel: () => void }) {
  const [items, setItems] = useState(plan)
  const [sending, setSending] = useState(false)
  const clean = items.map((i) => i.trim()).filter(Boolean)
  const same = clean.length === plan.length && clean.every((c, i) => c === plan[i])
  return (
    <div>
      <p className="text-xs text-ink-3">Editá, agregá o sacá subpreguntas (máximo {max}) antes de gastar tokens en el análisis.</p>
      <ol className="mt-3 space-y-1.5">
        <AnimatePresence initial={false}>
          {items.map((it, i) => (
            <motion.li key={i} layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="flex items-center gap-2">
              <span className="w-4 shrink-0 text-right font-mono text-[11px] text-ink-3">{i + 1}</span>
              <input
                value={it}
                onChange={(e) => setItems(items.map((x, j) => (j === i ? e.target.value : x)))}
                className="flex-1 rounded-md border border-line bg-bg/60 px-2.5 py-1.5 text-[13px] text-ink focus:border-planner/60 focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setItems(items.filter((_, j) => j !== i))}
                disabled={items.length <= 1}
                className="rounded-md p-1.5 text-ink-3 hover:bg-white/5 hover:text-ink disabled:opacity-30"
                aria-label="Sacar"
              >
                <Trash2 className="size-3.5" />
              </button>
            </motion.li>
          ))}
        </AnimatePresence>
      </ol>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" disabled={items.length >= max} onClick={() => setItems([...items, ''])} className="flex items-center gap-1 text-xs text-ink-2 hover:text-ink disabled:opacity-30">
          <Plus className="size-3.5" /> Agregar
        </button>
        <div className="flex-1" />
        <button type="button" onClick={onCancel} className="px-2 py-1.5 text-xs text-ink-3 hover:text-ink">
          Cancelar
        </button>
        <button
          type="button"
          disabled={!clean.length || sending}
          onClick={() => {
            setSending(true)
            onApprove(same ? null : clean)
          }}
          className="flex items-center gap-1.5 rounded-md bg-planner px-3 py-1.5 text-xs font-semibold text-bg hover:opacity-90 disabled:opacity-40"
        >
          {sending && <Loader2 className="size-3.5 animate-spin" />}
          {same ? 'Aprobar y analizar' : 'Analizar con mis cambios'}
        </button>
      </div>
    </div>
  )
}
