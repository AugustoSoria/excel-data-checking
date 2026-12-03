// El "escenario", compacto: los cinco agentes en una franja, quién tiene el turno, los traspasos
// (con la vuelta Critic → Analyst cuando el Critic rechaza) y una línea de estado. El registro con
// el SQL queda plegado en "Detalle". Al terminar, todo se reduce a la línea de estado.

import { AnimatePresence, motion } from 'motion/react'
import { BarChart3, Check, ChevronDown, ChevronRight, Database, FileText, ListTree, ShieldCheck, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { AgentId, Role } from '../api'
import { AGENTS, DEFAULT_ROLES, agentMeta, shortModel, type AgentMeta, type LogItem, type StageState } from '../agents'
import { SqlCode } from './Sql'

const ICONS: Record<AgentId, typeof ListTree> = {
  planner: ListTree,
  analyst: Database,
  critic: ShieldCheck,
  visualizer: BarChart3,
  reporter: FileText,
}

const NODE_W = 88
const GAP_W = 36
const BOX = 40 // lado del ícono de cada agente

const fmt = (n: number) => n.toLocaleString('es-AR')
const clock = (s: number) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`

const VERB: Record<AgentId, string> = {
  planner: 'arma el plan',
  analyst: 'consulta los datos',
  critic: 'revisa la respuesta',
  visualizer: 'elige los gráficos',
  reporter: 'escribe el informe',
}

type Models = Record<Role, string | null> | null

interface Props {
  state: StageState
  models: Models
  roles?: Record<AgentId, Role[]>
  elapsed?: number
  footer?: React.ReactNode
  children?: React.ReactNode // debajo de la franja (p. ej. el plan para aprobar)
}

// Modelos que respondieron de verdad; si todavía no hubo llamadas, los configurados.
function modelsOf(id: AgentId, state: StageState, models: Models, roles: Record<AgentId, Role[]>) {
  const used = state.agents[id].models
  return used.length ? used : roles[id].map((r) => models?.[r]).filter((m): m is string => !!m)
}

export function AgentStage({ state, models, roles = DEFAULT_ROLES, elapsed, footer, children }: Props) {
  const [open, setOpen] = useState(false)
  const done = state.phase === 'done'
  const showPipe = !done || open
  return (
    <div className="rounded-xl border border-line bg-surface/70">
      <AnimatePresence initial={false}>
        {showPipe && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="max-sm:scroll-thin max-sm:overflow-x-auto">
            <div className="px-4 pt-9 pb-3">
              <Pipeline state={state} models={models} roles={roles} />
            </div>
          </motion.div>
        )}
      </AnimatePresence>
      <StatusLine state={state} models={models} roles={roles} time={elapsed ?? state.t} open={open} border={showPipe} onToggle={() => setOpen((o) => !o)} />
      {children && <div className="border-t border-line p-4">{children}</div>}
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0 }} animate={{ height: 'auto' }} exit={{ height: 0 }} className="overflow-hidden">
            <Log items={state.log} />
          </motion.div>
        )}
      </AnimatePresence>
      {footer}
    </div>
  )
}

interface StatusProps {
  state: StageState
  models: Models
  roles: Record<AgentId, Role[]>
  time: number
  open: boolean
  border: boolean
  onToggle: () => void
}

function StatusLine({ state, models, roles, time, open, border, onToggle }: StatusProps) {
  const active = state.active ? agentMeta(state.active) : null
  let text = 'Esperando'
  let model: string | null = null
  if (state.phase === 'running') {
    if (active) {
      text = `${active.name} ${VERB[active.id]}`
      model = modelsOf(active.id, state, models, roles).at(-1) ?? null
      const sq = state.subq
      if (sq && sq.total > 1 && (active.id === 'analyst' || active.id === 'critic'))
        text += ` · subpregunta ${Math.min(sq.index + 1, sq.total)} de ${sq.total}`
    } else text = state.agents.reporter.status === 'done' ? 'Dibujando los gráficos y el PDF…' : 'Pasando el turno…'
  }
  if (state.phase === 'plan') text = 'El Planner espera que apruebes el plan'
  if (state.phase === 'done') text = 'Análisis terminado'
  if (state.phase === 'error') text = 'Se interrumpió'
  const dot = state.phase === 'running' ? active?.color ?? 'var(--color-ink-3)' : state.phase === 'error' ? '#f87171' : 'var(--color-ink-3)'

  return (
    <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-[13px] ${border ? 'border-t border-line' : ''}`}>
      {state.phase === 'done' ? (
        <span className="flex gap-1" aria-hidden>
          {AGENTS.map((a) => (
            <span key={a.id} className="size-1.5 rounded-full" style={{ background: a.color }} />
          ))}
        </span>
      ) : (
        <span className="relative flex size-2">
          {state.phase === 'running' && <span className="absolute inline-flex size-full animate-ping rounded-full opacity-60" style={{ background: dot }} />}
          <span className="relative inline-flex size-2 rounded-full" style={{ background: dot }} />
        </span>
      )}
      <AnimatePresence mode="wait" initial={false}>
        <motion.span
          key={text + model}
          initial={{ opacity: 0, y: 3 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -3 }}
          transition={{ duration: 0.15 }}
          className="min-w-0"
        >
          <span className="font-medium text-ink">{text}</span>
          {model && <span className="ml-2 font-mono text-[11.5px] text-ink-3">{shortModel(model)}</span>}
        </motion.span>
      </AnimatePresence>
      <span className="flex-1" />
      <span className="flex items-center gap-1.5 font-mono text-[11.5px] text-ink-3 tabular-nums">
        <span>{clock(time)}</span>·<span>{fmt(state.tokens)} tok</span>·<span>{fmt(state.sqlCount)} SQL</span>
        {state.rejections > 0 && (
          <>
            ·<span className="text-critic">{state.rejections} {state.rejections === 1 ? 'rechazo' : 'rechazos'}</span>
          </>
        )}
      </span>
      <button type="button" onClick={onToggle} className="flex items-center gap-1 text-xs text-ink-3 hover:text-ink">
        Detalle <ChevronDown className={`size-3.5 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
    </div>
  )
}

function Pipeline({ state, models, roles }: { state: StageState; models: Models; roles: Record<AgentId, Role[]> }) {
  const [planner, analyst, critic, visualizer, reporter] = AGENTS
  const node = (a: AgentMeta) => <AgentNode meta={a} state={state} models={modelsOf(a.id, state, models, roles)} />
  return (
    <div className="mx-auto flex w-max items-start">
      {node(planner)}
      <Connector state={state} from="planner" to="analyst" />
      <div className="relative flex items-start">
        <LoopArc state={state} />
        {node(analyst)}
        <Connector state={state} from="analyst" to="critic" />
        {node(critic)}
      </div>
      <Connector state={state} from="critic" to="visualizer" />
      {node(visualizer)}
      <Connector state={state} from="visualizer" to="reporter" />
      {node(reporter)}
    </div>
  )
}

function AgentNode({ meta, state, models }: { meta: AgentMeta; state: StageState; models: string[] }) {
  const a = state.agents[meta.id]
  const Icon = ICONS[meta.id]
  const active = state.active === meta.id
  const idle = a.status === 'idle' && !active

  return (
    <motion.div
      className="group relative flex flex-col items-center"
      style={{ width: NODE_W }}
      animate={{ opacity: idle && state.phase !== 'idle' ? 0.45 : 1 }}
      transition={{ duration: 0.4 }}
    >
      <div className="relative">
        {active && (
          <motion.span
            className="absolute -inset-1.5 rounded-xl"
            style={{ background: `conic-gradient(from 0deg, transparent 0 60%, ${meta.color} 85%, transparent)` }}
            animate={{ rotate: 360 }}
            transition={{ repeat: Infinity, duration: 1.6, ease: 'linear' }}
          />
        )}
        <motion.div
          className="relative flex items-center justify-center rounded-lg border bg-surface-2"
          style={{ width: BOX, height: BOX, borderColor: active || a.status === 'done' ? meta.color : 'var(--color-line-strong)', color: meta.color }}
          animate={
            active
              ? { boxShadow: [`0 0 0px 0px ${meta.color}`, `0 0 20px 1px ${meta.color}`, `0 0 0px 0px ${meta.color}`], scale: [1, 1.05, 1] }
              : { boxShadow: '0 0 0px 0px transparent', scale: 1 }
          }
          transition={active ? { repeat: Infinity, duration: 1.8, ease: 'easeInOut' } : { duration: 0.3 }}
        >
          <Icon className="size-[18px]" strokeWidth={1.75} />
          <AnimatePresence>
            {a.status === 'done' && !active && (
              <motion.span
                initial={{ scale: 0 }}
                animate={{ scale: 1 }}
                exit={{ scale: 0 }}
                className="absolute -right-1.5 -bottom-1.5 flex size-4 items-center justify-center rounded-full border-2 border-surface text-bg"
                style={{ background: meta.color }}
              >
                <Check className="size-2.5" strokeWidth={3.5} />
              </motion.span>
            )}
          </AnimatePresence>
        </motion.div>
      </div>
      <div className="mt-2 text-xs font-medium" style={{ color: active ? meta.color : 'var(--color-ink-2)' }}>
        {meta.name}
      </div>

      {/* Al pasar el mouse: qué hace, con qué modelo y cuánto gastó. */}
      <div className="pointer-events-none absolute top-full z-20 mt-2 w-52 rounded-lg border border-line-strong bg-surface-2 p-3 text-left opacity-0 shadow-xl transition-opacity group-hover:opacity-100">
        <div className="text-xs font-semibold" style={{ color: meta.color }}>
          {meta.name}
        </div>
        <p className="mt-0.5 text-xs leading-snug text-ink-2">{meta.role}</p>
        <div className="mt-2 flex flex-wrap gap-1">
          {models.map((m) => (
            <span key={m} className="rounded border border-line bg-bg/60 px-1.5 py-px font-mono text-[10.5px] text-ink-2">
              {shortModel(m)}
            </span>
          ))}
        </div>
        {a.tokens > 0 && (
          <div className="mt-1.5 font-mono text-[10.5px] text-ink-3">
            {fmt(a.tokens)} tok · {a.calls} {a.calls === 1 ? 'llamada' : 'llamadas'}
          </div>
        )}
      </div>
    </motion.div>
  )
}

function Connector({ state, from, to }: { state: StageState; from: AgentId; to: AgentId }) {
  const h = state.handoff
  const flowing = h && h.from === from && h.to === to
  const lit = state.agents[to].status !== 'idle' || state.active === to
  const color = agentMeta(from).color
  return (
    <div
      className="relative h-px shrink-0"
      style={{ marginTop: BOX / 2, width: GAP_W, background: lit ? color : 'var(--color-line-strong)', opacity: lit ? 0.6 : 1 }}
    >
      <ChevronRight className="absolute -top-[6.5px] -right-1.5 size-3.5 text-line-strong" style={lit ? { color } : undefined} />
      {flowing && (
        <motion.span
          key={h.n}
          className="absolute -top-[3px] size-[7px] rounded-full"
          style={{ background: color, boxShadow: `0 0 12px 2px ${color}` }}
          initial={{ left: 0, opacity: 1 }}
          animate={{ left: GAP_W - 7, opacity: [1, 1, 0] }}
          transition={{ duration: 0.7, ease: 'easeInOut' }}
        />
      )}
    </div>
  )
}

// Arco sobre Analyst y Critic: por ahí vuelve el trabajo cuando el Critic rechaza.
function LoopArc({ state }: { state: StageState }) {
  const x1 = NODE_W / 2
  const x2 = NODE_W + GAP_W + NODE_W / 2
  const H = 26
  const path = `M ${x2} ${H} C ${x2} 0, ${x1} 0, ${x1} ${H}`
  const h = state.handoff
  const stroke = state.rejections > 0 ? 'var(--color-critic)' : 'var(--color-line-strong)'
  return (
    <div className="pointer-events-none absolute left-0" style={{ top: -H - 2, width: x2 + NODE_W / 2, height: H }}>
      <svg width="100%" height={H} className="overflow-visible">
        <title>Si el Critic rechaza, el Analyst reintenta</title>
        <path d={path} fill="none" stroke={stroke} strokeWidth="1.25" strokeDasharray="3 4" />
        <path d={`M ${x1 - 3.5} ${H - 5} L ${x1} ${H} L ${x1 + 3.5} ${H - 5}`} fill="none" stroke={stroke} strokeWidth="1.25" />
      </svg>
      {h?.back && (
        <motion.span
          key={h.n}
          className="absolute top-0 left-0 size-2 rounded-full"
          style={{ offsetPath: `path('${path}')`, background: 'var(--color-critic)', boxShadow: '0 0 14px 3px var(--color-critic)' }}
          initial={{ offsetDistance: '0%', opacity: 1 }}
          animate={{ offsetDistance: '100%', opacity: [1, 1, 0] }}
          transition={{ duration: 0.9, ease: 'easeInOut' }}
        />
      )}
    </div>
  )
}

function Log({ items }: { items: LogItem[] }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = box.current
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [items.length])
  return (
    <div ref={box} className="scroll-thin max-h-60 overflow-y-auto border-t border-line bg-bg/40 px-2 py-2">
      {items.length === 0 ? (
        <p className="px-2 py-4 text-center text-xs text-ink-3">Acá aparece lo que hace cada agente: sus consultas SQL y las revisiones.</p>
      ) : (
        <ul>
          <AnimatePresence initial={false}>
            {items.map((it) => (
              <LogRow key={it.id} item={it} />
            ))}
          </AnimatePresence>
        </ul>
      )}
    </div>
  )
}

function LogRow({ item }: { item: LogItem }) {
  const [open, setOpen] = useState(false)
  const meta = item.agent ? agentMeta(item.agent) : null
  const color = item.kind === 'error' ? '#f87171' : meta?.color ?? 'var(--color-ink-3)'
  const Icon = item.kind === 'reject' || item.kind === 'error' ? X : item.kind === 'ok' ? Check : item.kind === 'sql' ? Database : null
  return (
    <motion.li initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.25 }}>
      <button
        type="button"
        disabled={!item.detail}
        onClick={() => setOpen((o) => !o)}
        className="group flex w-full items-start gap-3 rounded-md px-2 py-1 text-left transition-colors enabled:hover:bg-white/[0.03]"
      >
        <span className="w-9 shrink-0 pt-px font-mono text-[10.5px] text-ink-3 tabular-nums">{clock(item.t)}</span>
        <span className="w-16 shrink-0 text-xs font-medium" style={{ color }}>
          {meta?.name ?? 'Sistema'}
        </span>
        <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2 text-[12.5px]">
          {Icon && <Icon className="size-3 shrink-0 self-center" style={{ color }} strokeWidth={2.5} />}
          <span className={item.kind === 'reject' ? 'text-critic' : 'text-ink'}>{item.text}</span>
          {item.meta && <span className="truncate text-ink-3">{item.meta}</span>}
          {item.detail && (
            <span className="text-[10.5px] text-ink-3 opacity-0 transition-opacity group-hover:opacity-100">
              {open ? 'ocultar' : item.kind === 'sql' ? 'ver SQL' : 'ver'}
            </span>
          )}
        </span>
      </button>
      <AnimatePresence>
        {open && item.detail && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="mt-1 mb-2 ml-[7.5rem] rounded-lg border border-line bg-surface-2 p-3">
              {item.kind === 'sql' || item.kind === 'error' ? (
                <SqlCode sql={item.detail} />
              ) : (
                <pre className="font-sans text-[12.5px] whitespace-pre-wrap text-ink-2">{item.detail}</pre>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.li>
  )
}
