// Cliente de la API de FastAPI (src/analista/api/server.py).

export type AgentId = 'planner' | 'analyst' | 'critic' | 'visualizer' | 'reporter'
export type Role = 'grande' | 'chico'

export interface Info {
  repo: string
  modelos: Record<Role, string | null> | null
  roles: Record<AgentId, Role[]>
  max_mb: number
  extensiones: string[]
  max_subpreguntas: number
  preguntas_restantes: number
  datasets: { slug: string; titulo: string; descripcion: string; preguntas: string[] }[]
}

export interface Example {
  id: string
  dataset: string
  titulo: string
  pregunta: string
  fecha: string
  modelo: string
  tokens: number
  segundos: number
  traza: string | null
  eventos: boolean
}

export interface ExampleDetail {
  markdown: string
  eventos: PipelineEvent[] | null
  pdf: boolean
  archivos: string
}

export interface Column {
  nombre: string
  original: string
  tipo: string
  unidad: string | null
}

export interface DataSummary {
  archivo: string
  tablas: { nombre: string; filas: number; columnas: Column[]; avisos: string[] }[]
  sugerencias: string[]
}

export interface TablePage {
  tabla: string
  columnas: Column[]
  filas: (string | number | boolean | null)[][] // la primera columna es el número de fila
  total: number
  desde: number
}

export interface TableQuery {
  desde?: number
  orden?: string | null
  desc?: boolean
  buscar?: string
}

// Eventos de src/analista/demo/events.py y del servidor (plan, report, error).
export type PipelineEvent =
  | { t: number; type: 'agent_start'; agent: AgentId; subq?: number; total?: number; question?: string; revision?: number }
  | { t: number; type: 'agent_end'; agent: AgentId; plan?: string[]; fallback?: boolean; status?: string; queries?: number;
      approved?: boolean | null; layer?: string; problems?: string[]; retry?: boolean; charts?: number }
  | { t: number; type: 'agent_error'; agent: AgentId; error: string }
  | { t: number; type: 'llm'; agent: AgentId | null; model: string | null; tokens: number }
  | { t: number; type: 'sql'; agent: AgentId; query_id: string; purpose: string; sql: string; ok: boolean; rows: number;
      error: string | null; ms: number; prepared: boolean }
  | { t: number; type: 'plan'; question: string; plan: string[] }
  | { t: number; type: 'report'; markdown: string; archivos: string; pdf: boolean; tokens: number; segundos: number; respaldos: string[] }
  | { t: number; type: 'error'; message: string }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init)
  if (!r.ok) {
    let detail = `Error ${r.status}`
    try {
      const body = await r.json()
      if (typeof body.detail === 'string') detail = body.detail
    } catch {
      /* sin cuerpo JSON */
    }
    throw new ApiError(r.status, detail)
  }
  return r.json() as Promise<T>
}

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  info: () => call<Info>('/api/info'),
  examples: () => call<Example[]>('/api/ejemplos'),
  example: (id: string) => call<ExampleDetail>(`/api/ejemplos/${id}`),
  newSession: () => call<{ id: string }>('/api/sesiones', { method: 'POST' }),
  loadExample: (sid: string, slug: string) => {
    const form = new FormData()
    form.append('ejemplo', slug)
    return call<DataSummary>(`/api/sesiones/${sid}/datos`, { method: 'POST', body: form })
  },
  upload: (sid: string, file: File) => {
    const form = new FormData()
    form.append('archivo', file)
    return call<DataSummary>(`/api/sesiones/${sid}/datos`, { method: 'POST', body: form })
  },
  ask: (sid: string, pregunta: string, revisar_plan: boolean) =>
    call<{ id: string }>(`/api/sesiones/${sid}/preguntas`, json({ pregunta, revisar_plan })),
  approve: (rid: string, plan: string[] | null) => call<{ ok: boolean }>(`/api/corridas/${rid}/plan`, json({ plan })),
  retry: (rid: string) => call<{ ok: boolean }>(`/api/corridas/${rid}/reintentar`, { method: 'POST' }),
  table: (sid: string, tabla: string, q: TableQuery, signal?: AbortSignal) => {
    const p = new URLSearchParams({ desde: String(q.desde ?? 0) })
    if (q.orden) p.set('orden', q.orden)
    if (q.desc) p.set('desc', 'true')
    if (q.buscar?.trim()) p.set('buscar', q.buscar.trim())
    return call<TablePage>(`/api/sesiones/${sid}/tablas/${encodeURIComponent(tabla)}?${p}`, { signal })
  },
  originalUrl: (sid: string) => `/api/sesiones/${sid}/original`,
}

/** Escucha los eventos de una corrida desde el índice `from`. Devuelve una función para cortar. */
export function listen(rid: string, from: number, onEvent: (e: PipelineEvent) => void, onEnd: () => void): () => void {
  const source = new EventSource(`/api/corridas/${rid}/eventos?desde=${from}`)
  source.onmessage = (m) => onEvent(JSON.parse(m.data) as PipelineEvent)
  source.addEventListener('fin', () => {
    source.close()
    onEnd()
  })
  source.onerror = () => {
    // EventSource reintenta solo; si la corrida ya no existe, se corta.
    if (source.readyState === EventSource.CLOSED) onEnd()
  }
  return () => source.close()
}
