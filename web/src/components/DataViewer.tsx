// Visor de los datos cargados: la tabla tal como la consultan los agentes (ya limpia), de a 100
// filas, con orden por columna y búsqueda. La búsqueda también encuentra una cifra escrita como
// en el informe ("11.241.221,22"), para comprobar una respuesta. Y la descarga del original.

import { AnimatePresence, motion } from 'motion/react'
import { AlertCircle, ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Download, Loader2, Search, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type DataSummary, type TablePage } from '../api'

interface Props {
  open: boolean
  sid: string | null
  data: DataSummary | null
  onClose: () => void
}

export function DataViewer({ open, sid, data, onClose }: Props) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  return (
    <AnimatePresence>
      {open && sid && data && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-6">
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
          <motion.div
            role="dialog"
            aria-modal
            aria-label={`Datos de ${data.archivo}`}
            initial={{ opacity: 0, scale: 0.98, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.98, y: 8 }}
            className="relative flex h-full max-h-[90vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-line-strong bg-surface shadow-2xl"
          >
            {/* Una tabla nueva (otra hoja u otro archivo) arranca de cero. */}
            <Viewer key={`${sid}:${data.archivo}`} sid={sid} data={data} onClose={onClose} />
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  )
}

function Viewer({ sid, data, onClose }: { sid: string; data: DataSummary; onClose: () => void }) {
  const [table, setTable] = useState(data.tablas[0]?.nombre ?? '')
  const [query, setQuery] = useState({ desde: 0, orden: null as string | null, desc: false, buscar: '' })
  const [typed, setTyped] = useState('')
  const [page, setPage] = useState<TablePage | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Qué pedido respondió por última vez: si no es el actual, se está cargando.
  const key = JSON.stringify([table, query])
  const [answered, setAnswered] = useState<string | null>(null)
  const loading = answered !== key

  // La búsqueda se manda cuando se deja de escribir.
  useEffect(() => {
    const t = window.setTimeout(() => setQuery((q) => (q.buscar === typed ? q : { ...q, buscar: typed, desde: 0 })), 300)
    return () => window.clearTimeout(t)
  }, [typed])

  useEffect(() => {
    const ctrl = new AbortController()
    const asked = JSON.stringify([table, query])
    api
      .table(sid, table, query, ctrl.signal)
      .then((p) => {
        setPage(p)
        setError(null)
        setAnswered(asked)
      })
      .catch((e: Error) => {
        if (e.name === 'AbortError') return
        setError(e.message)
        setAnswered(asked)
      })
    return () => ctrl.abort()
  }, [sid, table, query])

  function sortBy(col: string) {
    // Ascendente → descendente → sin orden.
    setQuery((q) =>
      q.orden !== col ? { ...q, orden: col, desc: false, desde: 0 } : !q.desc ? { ...q, desc: true, desde: 0 } : { ...q, orden: null, desc: false, desde: 0 },
    )
  }

  const info = data.tablas.find((t) => t.nombre === table)
  const total = page?.total ?? 0
  const from = page && total ? page.desde + 1 : 0
  const to = page ? page.desde + page.filas.length : 0
  const step = 100

  return (
    <>
      <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-sm font-semibold text-ink">{data.archivo}</h2>
          <p className="text-[11.5px] text-ink-3">Los datos tal como los consultan los agentes: sin títulos, notas ni filas de Total.</p>
        </div>
        <a
          href={api.originalUrl(sid)}
          download
          className="flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-xs text-ink-2 hover:border-line-strong hover:text-ink"
        >
          <Download className="size-3.5" /> Descargar original
        </a>
        <button type="button" onClick={onClose} className="rounded-md p-1 text-ink-3 hover:text-ink" aria-label="Cerrar">
          <X className="size-4" />
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2">
        {data.tablas.length > 1 &&
          data.tablas.map((t) => (
            <button
              key={t.nombre}
              type="button"
              onClick={() => {
                setTable(t.nombre)
                setQuery({ desde: 0, orden: null, desc: false, buscar: typed })
              }}
              className={`rounded-md px-2 py-1 font-mono text-xs ${t.nombre === table ? 'bg-surface-2 text-ink' : 'text-ink-3 hover:text-ink-2'}`}
            >
              {t.nombre}
            </button>
          ))}
        <label className="ml-auto flex w-full items-center gap-2 rounded-lg border border-line bg-bg/50 px-2.5 py-1.5 focus-within:border-analyst/50 sm:w-72">
          <Search className="size-3.5 shrink-0 text-ink-3" />
          <input
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder="Buscar un texto o una cifra (ej. 1.234,56)"
            className="min-w-0 flex-1 bg-transparent text-[13px] text-ink placeholder:text-ink-3 focus:outline-none"
          />
          {loading && <Loader2 className="size-3.5 shrink-0 animate-spin text-ink-3" />}
        </label>
      </div>

      <div className="scroll-thin min-h-0 flex-1 overflow-auto">
        {error ? (
          <div className="flex items-center gap-2 p-6 text-sm text-red-300">
            <AlertCircle className="size-4" /> {error}
          </div>
        ) : (
          <table className="w-full border-separate border-spacing-0 text-[12.5px]">
            <thead className="sticky top-0 z-10 bg-surface-2">
              <tr>
                <th className="border-b border-line px-3 py-2 text-right font-normal text-ink-3">#</th>
                {(page?.columnas ?? info?.columnas ?? []).map((c) => {
                  const on = query.orden === c.nombre
                  const Arrow = query.desc ? ArrowDown : ArrowUp
                  const numeric = c.tipo === 'integer' || c.tipo === 'float'
                  return (
                    <th key={c.nombre} className={`border-b border-line px-3 py-2 font-medium whitespace-nowrap ${numeric ? 'text-right' : 'text-left'}`}>
                      <button
                        type="button"
                        onClick={() => sortBy(c.nombre)}
                        title={`Columna SQL: ${c.nombre}. Clic para ordenar.`}
                        className={`inline-flex items-center gap-1 hover:text-ink ${on ? 'text-analyst' : 'text-ink-2'}`}
                      >
                        {c.original}
                        {on && <Arrow className="size-3" />}
                      </button>
                    </th>
                  )
                })}
              </tr>
            </thead>
            <tbody className={loading ? 'opacity-60' : ''}>
              {page?.filas.map((row) => (
                <tr key={String(row[0])} className="hover:bg-white/[0.03]">
                  {row.map((v, i) => {
                    const col = i > 0 ? page.columnas[i - 1] : null
                    const numeric = i === 0 || col?.tipo === 'integer' || col?.tipo === 'float'
                    return (
                      <td
                        key={i}
                        className={`border-b border-line/60 px-3 py-1.5 whitespace-nowrap ${numeric ? 'text-right tabular-nums' : ''} ${
                          i === 0 ? 'text-ink-3' : v === null ? 'text-ink-3 italic' : 'text-ink-2'
                        }`}
                      >
                        {i === 0 ? String(v) : show(v, col?.tipo, col?.unidad)}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {page && page.total === 0 && !error && <p className="p-6 text-center text-sm text-ink-3">No hay filas que coincidan con «{query.buscar}».</p>}
      </div>

      <div className="flex items-center gap-3 border-t border-line px-4 py-2 text-xs text-ink-3">
        <span>
          {total ? `${from.toLocaleString('es-AR')}–${to.toLocaleString('es-AR')} de ${total.toLocaleString('es-AR')} filas` : '0 filas'}
          {query.buscar && ` que coinciden con «${query.buscar}»`}
        </span>
        <div className="ml-auto flex items-center gap-1">
          <button
            type="button"
            disabled={!page || page.desde === 0}
            onClick={() => setQuery((q) => ({ ...q, desde: Math.max(0, q.desde - step) }))}
            className="rounded-md p-1 hover:bg-white/5 hover:text-ink disabled:opacity-30"
            aria-label="Página anterior"
          >
            <ChevronLeft className="size-4" />
          </button>
          <button
            type="button"
            disabled={!page || to >= total}
            onClick={() => setQuery((q) => ({ ...q, desde: q.desde + step }))}
            className="rounded-md p-1 hover:bg-white/5 hover:text-ink disabled:opacity-30"
            aria-label="Página siguiente"
          >
            <ChevronRight className="size-4" />
          </button>
        </div>
      </div>
    </>
  )
}

/** Valores en formato argentino: 1.234,56 · 05/01/2025 · 12,5 %. */
function show(v: string | number | boolean | null, tipo?: string, unidad?: string | null): string {
  if (v === null) return 'vacío'
  if (typeof v === 'boolean') return v ? 'sí' : 'no'
  if (typeof v === 'number') {
    const s = v.toLocaleString('es-AR', { maximumFractionDigits: 4 })
    return unidad === '%' ? `${s} %` : s
  }
  if ((tipo === 'date' || tipo === 'datetime') && /^\d{4}-\d{2}-\d{2}/.test(v)) {
    const [d, t] = v.split('T')
    const [y, m, day] = d.split('-')
    return `${day}/${m}/${y}${t ? ` ${t.slice(0, 5)}` : ''}`
  }
  return v
}
