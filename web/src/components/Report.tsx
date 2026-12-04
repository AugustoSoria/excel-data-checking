// El informe del Reporter (Markdown): la respuesta a la vista y el resto (consultas SQL citadas,
// advertencias, lo que se corrigió al leer el archivo, descargas) plegado en "Detalles".

import { AnimatePresence, motion } from 'motion/react'
import { AlertTriangle, ChevronDown, Download, ExternalLink, FileSpreadsheet, Hash, Info } from 'lucide-react'
import { useId, useMemo, useState } from 'react'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { shortModel } from '../agents'
import { SqlCode } from './Sql'

interface Query {
  id: string
  purpose: string
  explanation: string // en palabras, para quien no sabe SQL (vacía en informes viejos)
  resultLabel: string // "Resultado:" o "Resultado (primeras 5 filas de 12):"
  result: string // tabla Markdown con las primeras filas
  sql: string
}

interface Parsed {
  findings: { heading: string; body: string }[]
  conclusion: string | null
  warnings: string[]
  notes: string[] // avisos del verificador sobre el propio informe
  data: string[]
  queries: Query[]
}

const VERIFIER_NOTE = /no se pudieron verificar|No se incluyó una conclusión|modelo de respaldo/i

function bullets(body: string): string[] {
  return body
    .split('\n')
    .map((l) => l.replace(/^\s*[-*]\s+/, '').trim())
    .filter(Boolean)
}

// El título del informe es la pregunta, que ya se ve arriba: no se repite.
function parseReport(md: string): Parsed {
  const lines = md.replace(/\r\n/g, '\n').split('\n')
  const sections: { heading: string; body: string }[] = []
  const lead: string[] = [] // con una sola subpregunta, la respuesta va directo bajo el título
  let current: { heading: string; body: string[] } | null = null
  let inCode = false
  for (const line of lines) {
    if (line.startsWith('```')) inCode = !inCode
    if (!inCode && line.startsWith('## ')) {
      if (current) sections.push({ heading: current.heading, body: current.body.join('\n').trim() })
      current = { heading: line.slice(3).trim(), body: [] }
    } else if (current) current.body.push(line)
    else if (!line.startsWith('# ')) lead.push(line)
  }
  if (current) sections.push({ heading: current.heading, body: current.body.join('\n').trim() })

  const out: Parsed = { findings: [], conclusion: null, warnings: [], notes: [], data: [], queries: [] }
  const leadText = lead.join('\n').trim()
  if (leadText) out.findings.push({ heading: '', body: leadText })
  for (const s of sections) {
    const h = s.heading.toLowerCase()
    if (h.startsWith('advertencia')) {
      for (const b of bullets(s.body)) (VERIFIER_NOTE.test(b) ? out.notes : out.warnings).push(b)
    } else if (h.startsWith('sobre los datos')) out.data = bullets(s.body)
    else if (h.startsWith('cómo se calculó') || h.startsWith('como se calculo')) out.queries = parseQueries(s.body)
    else if (h.startsWith('conclusi') || h.startsWith('resumen')) out.conclusion = s.body
    else out.findings.push(s)
  }
  return out
}

// Cada consulta (ver reporter.py): "**q3**: propósito", la explicación, "Resultado…" con una
// tabla y el bloque ```sql. Los informes viejos tienen solo el propósito y el SQL.
function parseQueries(body: string): Query[] {
  const re = /\*\*(q\d+)\*\*:?[^\S\n]*(.*)\n([\s\S]*?)```(?:sql)?\n([\s\S]*?)```/g
  const out: Query[] = []
  let m: RegExpExecArray | null
  while ((m = re.exec(body))) {
    const middle = m[3].trim()
    const at = middle.search(/^Resultado\b/m)
    const explanation = (at < 0 ? middle : middle.slice(0, at)).trim()
    const [label = '', ...rest] = (at < 0 ? '' : middle.slice(at)).split('\n')
    out.push({ id: m[1], purpose: m[2].trim(), explanation, resultLabel: label.trim(), result: rest.join('\n').trim(), sql: m[4].trim() })
  }
  return out
}

// "[q3]" o "[q3, q4]" → enlaces a la consulta, que se dibujan como chips.
const withCitations = (md: string) =>
  md.replace(/\[\s*(q\d+(?:\s*,\s*q\d+)*)\s*\](?!\()/g, (_, ids: string) =>
    ids
      .split(',')
      .map((id) => `[${id.trim()}](#consulta-${id.trim()})`)
      .join(' '),
  )

interface Meta {
  model?: string
  tokens?: number
  seconds?: number
  date?: string
  trace?: string | null
  fallbacks?: string[]
}

interface Props {
  markdown: string
  files: string // URL base de los archivos (gráficos, PDF, Markdown)
  pdf: boolean
  meta: Meta
}

export function Report({ markdown, files, pdf, meta }: Props) {
  const r = useMemo(() => parseReport(markdown), [markdown])
  const [details, setDetails] = useState(false)
  const [openQuery, setOpenQuery] = useState<string | null>(null)
  const byId = useMemo(() => Object.fromEntries(r.queries.map((q) => [q.id, q])), [r.queries])
  const uid = useId() // varias respuestas en la misma página

  function showQuery(id: string) {
    setDetails(true)
    setOpenQuery(id)
    window.setTimeout(() => document.getElementById(`consulta-${uid}-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 80)
  }

  const components: Components = {
    a: ({ href, children }) => {
      const id = href?.startsWith('#consulta-') ? href.slice('#consulta-'.length) : null
      if (id) {
        return (
          <button
            type="button"
            title={byId[id]?.purpose}
            onClick={() => showQuery(id)}
            className="mx-0.5 inline-flex -translate-y-px items-center rounded-md border border-analyst/30 bg-analyst/10 px-1.5 py-px align-middle font-mono text-[11px] text-analyst transition-colors hover:bg-analyst/20"
          >
            {children}
          </button>
        )
      }
      return (
        <a href={href} target="_blank" rel="noreferrer" className="text-analyst underline decoration-analyst/40 underline-offset-2">
          {children}
        </a>
      )
    },
    img: ({ src, alt }) => (
      // Los PNG se dibujan en modo claro (también van al PDF); acá se invierten para el tema oscuro.
      <figure className="my-4 overflow-hidden rounded-xl border border-line bg-[#121212] p-3">
        <img
          src={`${files}/${src}`}
          alt={alt ?? ''}
          className="mx-auto max-h-[380px] w-auto [filter:invert(0.93)_hue-rotate(180deg)_saturate(1.3)]"
          loading="lazy"
        />
      </figure>
    ),
    table: ({ children }) => (
      <div className="scroll-thin my-3 overflow-x-auto rounded-lg border border-line bg-bg/40">
        <table>{children}</table>
      </div>
    ),
  }

  const md = (text: string) => (
    <Markdown remarkPlugins={[remarkGfm]} components={components}>
      {withCitations(text)}
    </Markdown>
  )

  const fallbacks = meta.fallbacks ?? []
  const summary = [
    `${r.queries.length} ${r.queries.length === 1 ? 'consulta' : 'consultas'}`,
    r.data.length ? 'datos corregidos' : null,
    r.notes.length || fallbacks.length ? 'notas' : null,
  ].filter(Boolean)

  return (
    <motion.article initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4 }}>
      {r.conclusion && <div className="prose-report text-[15px] [&>p:first-child]:mt-0">{md(r.conclusion)}</div>}

      {r.findings.map((f, i) => (
        <section key={i} className={i > 0 || r.conclusion ? 'mt-5' : ''}>
          {f.heading && <h4 className="text-sm leading-snug font-semibold text-ink">{f.heading}</h4>}
          <div className="prose-report [&>p:first-child]:mt-1">{md(f.body)}</div>
        </section>
      ))}

      {r.warnings.length > 0 && (
        <div className="mt-4 rounded-lg border border-critic/25 bg-critic/[0.05] px-4 py-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-critic">
            <AlertTriangle className="size-3.5" /> {r.warnings.length === 1 ? 'Advertencia' : 'Advertencias'}
          </div>
          <ul className={`prose-report mt-1 text-[13.5px] ${r.warnings.length > 1 ? "list-disc pl-5" : ""}`}>
            {r.warnings.map((w, i) => (
              <li key={i}>{md(w)}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-4 overflow-hidden rounded-lg border border-line">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
          <button type="button" onClick={() => setDetails((d) => !d)} className="flex items-center gap-1.5 text-xs font-medium text-ink-2 hover:text-ink">
            <ChevronDown className={`size-3.5 transition-transform ${details ? 'rotate-180' : ''}`} />
            Detalles
            <span className="font-normal text-ink-3">· {summary.join(' · ')}</span>
          </button>
          <span className="flex-1" />
          {pdf && <DownloadLink href={`${files}/informe.pdf`} label="PDF" />}
          <DownloadLink href={`${files}/informe.md`} label="Markdown" />
        </div>
        <AnimatePresence initial={false}>
          {details && (
            <motion.div initial={{ height: 0 }} animate={{ height: 'auto' }} exit={{ height: 0 }} className="overflow-hidden">
              <div className="space-y-4 border-t border-line bg-bg/30 px-4 py-4">
                {r.queries.length > 0 && (
                  <DetailBlock icon={Hash} title="Cómo se calculó" hint="cada cifra cita la consulta de la que sale">
                    <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line">
                      {r.queries.map((q) => (
                        <QueryRow
                          key={q.id}
                          uid={uid}
                          q={q}
                          md={md}
                          open={openQuery === q.id}
                          onToggle={() => setOpenQuery(openQuery === q.id ? null : q.id)}
                        />
                      ))}
                    </ul>
                  </DetailBlock>
                )}
                {r.data.length > 0 && (
                  <DetailBlock icon={FileSpreadsheet} title="Lo que se corrigió al leer el archivo">
                    <ul className="prose-report list-disc pl-5 text-[13px] [&_li]:my-0.5">
                      {r.data.map((d, i) => (
                        <li key={i}>{md(d)}</li>
                      ))}
                    </ul>
                  </DetailBlock>
                )}
                {(r.notes.length > 0 || fallbacks.length > 0) && (
                  <DetailBlock icon={Info} title="Notas del verificador">
                    <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-ink-3">
                      {fallbacks.length > 0 && <li>Parte del análisis la hizo el modelo de respaldo {fallbacks.map(shortModel).join(', ')}.</li>}
                      {r.notes.map((n, i) => (
                        <li key={i}>{n}</li>
                      ))}
                    </ul>
                  </DetailBlock>
                )}
                <MetaRow meta={meta} />
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </motion.article>
  )
}

function DetailBlock({ icon: Icon, title, hint, children }: { icon: typeof Info; title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section>
      <h5 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-ink">
        <Icon className="size-3.5 text-ink-3" /> {title}
        {hint && <span className="font-normal text-ink-3">· {hint}</span>}
      </h5>
      {children}
    </section>
  )
}

interface QueryRowProps {
  uid: string
  q: Query
  md: (text: string) => React.ReactNode
  open: boolean
  onToggle: () => void
}

// Abierta: qué hace en palabras y qué devolvió; el SQL, un nivel más abajo, para quien lo quiera.
function QueryRow({ uid, q, md, open, onToggle }: QueryRowProps) {
  const [sql, setSql] = useState(false)
  const plain = q.explanation || q.result
  return (
    <li id={`consulta-${uid}-${q.id}`} className="scroll-mt-24 bg-surface/60">
      <button type="button" onClick={onToggle} className="flex w-full items-center gap-3 px-3 py-2 text-left transition-colors hover:bg-white/[0.02]">
        <span className="rounded-md border border-analyst/30 bg-analyst/10 px-1.5 py-px font-mono text-[11px] text-analyst">{q.id}</span>
        <span className="flex-1 text-[13px] text-ink-2">{q.purpose}</span>
        <ChevronDown className={`size-3.5 text-ink-3 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0 }} animate={{ height: 'auto' }} exit={{ height: 0 }} className="overflow-hidden">
            <div className="mx-3 mb-3 space-y-3">
              {q.explanation && <p className="text-[13px] leading-relaxed text-ink-2">{q.explanation}</p>}
              {q.result && (
                <div>
                  <div className="text-[11.5px] text-ink-3">{q.resultLabel.replace(/:$/, '')}</div>
                  <div className="prose-report text-[12.5px] [&_table]:text-[12px] [&>div]:my-1.5">{md(q.result)}</div>
                </div>
              )}
              {plain ? (
                <div>
                  <button type="button" onClick={() => setSql(!sql)} className="flex items-center gap-1 text-[11.5px] text-ink-3 hover:text-ink">
                    <ChevronDown className={`size-3 transition-transform ${sql ? 'rotate-180' : ''}`} /> {sql ? 'Ocultar el SQL' : 'Ver el SQL'}
                  </button>
                  {sql && (
                    <div className="mt-2 rounded-lg border border-line bg-bg/60 p-3">
                      <SqlCode sql={q.sql} />
                    </div>
                  )}
                </div>
              ) : (
                <div className="rounded-lg border border-line bg-bg/60 p-3">
                  <SqlCode sql={q.sql} />
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </li>
  )
}

function MetaRow({ meta }: { meta: Meta }) {
  const items: string[] = []
  if (meta.model) items.push(shortModel(meta.model))
  if (meta.tokens) items.push(`${meta.tokens.toLocaleString('es-AR')} tokens`)
  if (meta.seconds) items.push(`${Math.round(meta.seconds)} s`)
  if (meta.date) items.push(new Date(meta.date + 'T12:00:00').toLocaleDateString('es-AR'))
  return (
    <div className="flex flex-wrap items-center gap-x-2 text-[11.5px] text-ink-3">
      <span>{items.join(' · ')}</span>
      {meta.trace && (
        <a href={meta.trace} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-analyst hover:underline">
          · Traza en Langfuse <ExternalLink className="size-3" />
        </a>
      )}
    </div>
  )
}

function DownloadLink({ href, label }: { href: string; label: string }) {
  return (
    <a href={href} download className="flex items-center gap-1 text-xs text-ink-3 transition-colors hover:text-ink">
      <Download className="size-3.5" /> {label}
    </a>
  )
}

export function Callout({ icon: Icon, tone, children }: { icon: typeof Info; tone: 'info' | 'warn' | 'error'; children: React.ReactNode }) {
  const styles = {
    info: 'border-analyst/30 bg-analyst/[0.06] text-ink-2',
    warn: 'border-critic/30 bg-critic/[0.06] text-ink-2',
    error: 'border-red-400/30 bg-red-400/[0.06] text-red-200',
  }[tone]
  return (
    <div className={`flex items-start gap-3 rounded-lg border px-3.5 py-2.5 text-[13px] ${styles}`}>
      <Icon className="mt-0.5 size-4 shrink-0" />
      <div>{children}</div>
    </div>
  )
}
