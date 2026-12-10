// Los cinco agentes y el estado del "escenario" que se arma a partir de los eventos.

import type { AgentId, PipelineEvent, Role } from './api'

export interface AgentMeta {
  id: AgentId
  name: string
  role: string
  color: string // variable CSS
}

export const AGENTS: AgentMeta[] = [
  { id: 'planner', name: 'Planner', role: 'Divide la pregunta en subpreguntas', color: 'var(--color-planner)' },
  { id: 'analyst', name: 'Analyst', role: 'Escribe y ejecuta SQL en DuckDB', color: 'var(--color-analyst)' },
  { id: 'critic', name: 'Critic', role: 'Verifica cada cifra y la lógica', color: 'var(--color-critic)' },
  { id: 'visualizer', name: 'Visualizer', role: 'Elige gráficos válidos por reglas', color: 'var(--color-visualizer)' },
  { id: 'reporter', name: 'Reporter', role: 'Redacta el informe con citas', color: 'var(--color-reporter)' },
]

export const agentMeta = (id: AgentId) => AGENTS.find((a) => a.id === id)!

// Qué modelo usa cada agente si todavía no hubo llamadas (mismo mapeo que events.py).
export const DEFAULT_ROLES: Record<AgentId, Role[]> = {
  planner: ['chico'],
  analyst: ['grande', 'chico'],
  critic: ['grande', 'chico'],
  visualizer: ['chico'],
  reporter: ['grande', 'chico'],
}

export type AgentStatus = 'idle' | 'active' | 'done' | 'error'

export interface AgentState {
  status: AgentStatus
  tokens: number
  calls: number
  models: string[] // modelos que respondieron de verdad
  turns: number
}

export type LogKind = 'start' | 'sql' | 'ok' | 'reject' | 'plan' | 'info' | 'error'

export interface LogItem {
  id: number
  t: number
  agent: AgentId | null
  kind: LogKind
  text: string
  detail?: string // SQL o lista
  meta?: string
}

export interface Handoff {
  from: AgentId
  to: AgentId
  n: number // contador: cada traspaso dispara una animación nueva
  back: boolean // Critic → Analyst (rechazo)
}

export type Phase = 'idle' | 'running' | 'plan' | 'done' | 'error'

export interface StageState {
  agents: Record<AgentId, AgentState>
  active: AgentId | null
  last: AgentId | null
  handoff: Handoff | null
  log: LogItem[]
  plan: string[]
  subq: { index: number; total: number } | null
  doneSubq: number
  tokens: number
  sqlCount: number
  rejections: number
  t: number
  phase: Phase
  error: string | null
  report: Extract<PipelineEvent, { type: 'report' }> | null
}

const emptyAgent = (): AgentState => ({ status: 'idle', tokens: 0, calls: 0, models: [], turns: 0 })

export function initialStage(): StageState {
  return {
    agents: { planner: emptyAgent(), analyst: emptyAgent(), critic: emptyAgent(), visualizer: emptyAgent(), reporter: emptyAgent() },
    active: null,
    last: null,
    handoff: null,
    log: [],
    plan: [],
    subq: null,
    doneSubq: 0,
    tokens: 0,
    sqlCount: 0,
    rejections: 0,
    t: 0,
    phase: 'idle',
    error: null,
    report: null,
  }
}

const fmtInt = (n: number) => n.toLocaleString('es-AR')

export function applyEvent(s: StageState, e: PipelineEvent): StageState {
  const next: StageState = { ...s, agents: { ...s.agents }, t: Math.max(s.t, e.t), log: s.log }
  const log = (item: Omit<LogItem, 'id' | 't'>) => {
    next.log = [...next.log, { id: next.log.length, t: e.t, ...item }]
  }
  const patch = (id: AgentId, p: Partial<AgentState>) => {
    next.agents[id] = { ...next.agents[id], ...p }
  }

  switch (e.type) {
    case 'agent_start': {
      next.phase = 'running'
      if (s.last && s.last !== e.agent) {
        const back = s.last === 'critic' && e.agent === 'analyst'
        next.handoff = { from: s.last, to: e.agent, n: (s.handoff?.n ?? 0) + 1, back }
      }
      next.active = e.agent
      next.last = e.agent
      patch(e.agent, { status: 'active', turns: s.agents[e.agent].turns + 1 })
      if (e.agent === 'planner') log({ agent: 'planner', kind: 'start', text: 'Lee el perfil de los datos y arma el plan' })
      if (e.agent === 'analyst' && e.total) {
        next.subq = { index: e.subq ?? 0, total: e.total }
        log({
          agent: 'analyst',
          kind: 'start',
          text: e.revision ? 'Rehace el análisis con la devolución del Critic' : `Subpregunta ${(e.subq ?? 0) + 1} de ${e.total}`,
          meta: e.question,
        })
      }
      if (e.agent === 'critic') log({ agent: 'critic', kind: 'start', text: 'Revisa las cifras contra sus consultas' })
      if (e.agent === 'visualizer') log({ agent: 'visualizer', kind: 'start', text: 'Busca qué resultados se pueden graficar' })
      if (e.agent === 'reporter') log({ agent: 'reporter', kind: 'start', text: 'Redacta el informe y cita cada número' })
      break
    }
    case 'agent_end': {
      patch(e.agent, { status: 'done' })
      if (next.active === e.agent) next.active = null
      if (e.agent === 'planner' && e.plan) {
        next.plan = e.plan
        log({
          agent: 'planner',
          kind: 'plan',
          text: `Plan con ${e.plan.length} ${e.plan.length === 1 ? 'subpregunta' : 'subpreguntas'}`,
          detail: e.plan.map((p, i) => `${i + 1}. ${p}`).join('\n'),
        })
      }
      if (e.agent === 'critic') {
        if (e.approved === false) {
          next.rejections = s.rejections + 1
          log({
            agent: 'critic',
            kind: 'reject',
            text: e.retry ? 'Rechazó la respuesta: vuelve al Analyst' : 'Rechazó la respuesta: queda como advertencia',
            meta: e.problems?.[0],
          })
        } else {
          next.doneSubq = s.doneSubq + 1
          log({
            agent: 'critic',
            kind: 'ok',
            text: e.approved === null ? 'Sin respuesta para revisar' : e.layer === 'determinista' ? 'Aprobó: cada cifra coincide con su consulta' : e.layer === 'liviano' ? 'Aprobó: lo que dice coincide con los resultados' : 'Aprobó la respuesta',
          })
        }
        if (e.approved === false && !e.retry) next.doneSubq = s.doneSubq + 1
      }
      if (e.agent === 'visualizer') {
        log({ agent: 'visualizer', kind: 'ok', text: e.charts ? `Eligió ${e.charts} ${e.charts === 1 ? 'gráfico' : 'gráficos'}` : 'Ningún resultado se presta para un gráfico' })
      }
      if (e.agent === 'reporter') log({ agent: 'reporter', kind: 'ok', text: 'Informe listo' })
      break
    }
    case 'agent_error':
      patch(e.agent, { status: 'error' })
      break
    case 'llm': {
      next.tokens = s.tokens + e.tokens
      if (e.agent) {
        const a = next.agents[e.agent]
        const models = e.model && !a.models.includes(e.model) ? [...a.models, e.model] : a.models
        patch(e.agent, { tokens: a.tokens + e.tokens, calls: a.calls + 1, models })
      }
      break
    }
    case 'sql':
      next.sqlCount = s.sqlCount + 1
      log({
        agent: 'analyst',
        kind: e.ok ? 'sql' : 'error',
        text: `${e.query_id} · ${e.purpose || 'consulta'}`,
        meta: e.ok ? `${fmtInt(e.rows)} ${e.rows === 1 ? 'fila' : 'filas'} · ${e.ms < 1 ? '<1' : Math.round(e.ms)} ms${e.prepared ? ' · revisión estándar' : ''}` : e.error ?? 'falló',
        detail: e.sql,
      })
      break
    case 'plan':
      next.phase = 'plan'
      next.active = null
      next.plan = e.plan
      break
    case 'report':
      next.phase = 'done'
      next.active = null
      next.report = e
      if (e.tokens > next.tokens) next.tokens = e.tokens
      break
    case 'error':
      next.phase = 'error'
      next.active = null
      next.error = e.message
      log({ agent: null, kind: 'error', text: e.message })
      break
  }
  return next
}

export const applyAll = (events: PipelineEvent[]) => events.reduce(applyEvent, initialStage())

export const shortModel = (m: string) => m.replace(/^.*\//, '')
