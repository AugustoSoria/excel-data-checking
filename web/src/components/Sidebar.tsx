// Panel lateral: subir un archivo, elegir datos de prueba o una corrida grabada, y el pie con la
// cuota del día, "Cómo funciona" y el código. En celulares es un cajón que se abre desde la barra.

import { AnimatePresence, motion } from 'motion/react'
import { Code2, FileSpreadsheet, HelpCircle, Loader2, PlayCircle, Upload, X } from 'lucide-react'
import { useRef, useState } from 'react'
import type { Example, Info } from '../api'
import type { Live, Source } from '../useLive'
import { Logo } from './Chat'

export type View = { kind: 'live' } | { kind: 'example'; id: string }

interface Props {
  info: Info | null
  examples: Example[] | null
  view: View
  live: Live
  open: boolean
  onClose: () => void
  onPick: (src: Source, file?: File) => void
  onExample: (id: string) => void
  onLive: () => void // volver a la conversación con el archivo ya cargado
  onHelp: () => void
}

export function Sidebar(props: Props) {
  return (
    <>
      <aside className="hidden w-72 shrink-0 border-r border-line bg-surface/50 md:flex">
        <Content {...props} />
      </aside>
      <AnimatePresence>
        {props.open && (
          <div className="fixed inset-0 z-40 md:hidden">
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-0 bg-black/60" onClick={props.onClose} />
            <motion.aside
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'spring', stiffness: 400, damping: 40 }}
              className="absolute inset-y-0 left-0 flex w-72 border-r border-line bg-surface"
            >
              <Content {...props} />
              <button type="button" onClick={props.onClose} className="absolute top-3.5 right-3 rounded-md p-1 text-ink-3 hover:text-ink" aria-label="Cerrar">
                <X className="size-4" />
              </button>
            </motion.aside>
          </div>
        )}
      </AnimatePresence>
    </>
  )
}

function Content({ info, examples, view, live, onPick, onExample, onLive, onHelp }: Props) {
  const src = view.kind === 'live' ? live.source : null
  const isOn = (s: Source) => !!src && src.kind === s.kind && (s.kind === 'up' ? true : src.kind === 'ej' && src.slug === s.slug)
  const repo = info?.repo ?? 'https://github.com/AugustoSoria/excel-data-checking'
  const left = info?.preguntas_restantes

  return (
    <div className="flex min-h-0 w-full flex-col">
      <div className="flex items-center gap-2.5 px-4 pt-4 pb-3">
        <Logo size={28} />
        <div className="min-w-0">
          <div className="text-sm font-semibold text-ink">Analista multi-agente</div>
          <div className="text-xs text-ink-3">Preguntale a tu planilla</div>
        </div>
      </div>

      <div className="px-3">
        <UploadZone info={info} loading={live.loading && live.source?.kind === 'up'} onFile={(f) => onPick({ kind: 'up', name: f.name }, f)} />
      </div>

      <nav className="scroll-thin mt-4 min-h-0 flex-1 space-y-5 overflow-y-auto px-3 pb-4">
        {live.source?.kind === 'up' && live.data && (
          <Group title="Tus datos">
            <Item active={isOn(live.source)} icon={FileSpreadsheet} title={live.source.name} onClick={onLive} />
          </Group>
        )}
        {!!info?.datasets.length && (
          <Group title="Datos de prueba">
            {info.datasets.map((d) => {
              const s: Source = { kind: 'ej', slug: d.slug }
              return (
                <Item
                  key={d.slug}
                  active={isOn(s)}
                  loading={live.loading && live.source?.kind === 'ej' && live.source.slug === d.slug}
                  icon={FileSpreadsheet}
                  title={d.titulo}
                  sub={d.descripcion}
                  onClick={() => onPick(s)}
                />
              )
            })}
          </Group>
        )}
        {!!examples?.length && (
          <Group title="Corridas grabadas">
            {examples.map((e) => (
              <Item
                key={e.id}
                active={view.kind === 'example' && view.id === e.id}
                icon={PlayCircle}
                title={e.pregunta}
                sub={e.titulo}
                onClick={() => onExample(e.id)}
              />
            ))}
          </Group>
        )}
      </nav>

      <div className="space-y-2 border-t border-line px-4 py-3 text-xs text-ink-3">
        {left !== undefined && (
          <p>
            Te {left === 1 ? 'queda' : 'quedan'} <b className="text-ink-2">{left}</b> {left === 1 ? 'pregunta' : 'preguntas'} hoy. Los archivos se borran a las pocas horas.
          </p>
        )}
        <div className="flex items-center gap-4">
          <button type="button" onClick={onHelp} className="flex items-center gap-1.5 hover:text-ink">
            <HelpCircle className="size-3.5" /> Cómo funciona
          </button>
          <a href={repo} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 hover:text-ink">
            <Code2 className="size-3.5" /> Código
          </a>
        </div>
      </div>
    </div>
  )
}

function UploadZone({ info, loading, onFile }: { info: Info | null; loading: boolean; onFile: (f: File) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => input.current?.click()}
      onKeyDown={(e) => e.key === 'Enter' && input.current?.click()}
      onDragOver={(e) => {
        e.preventDefault()
        setDrag(true)
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDrag(false)
        const f = e.dataTransfer.files[0]
        if (f) onFile(f)
      }}
      className={`flex cursor-pointer items-center gap-3 rounded-lg border border-dashed px-3 py-2.5 transition-colors ${
        drag ? 'border-analyst bg-analyst/10' : 'border-line-strong hover:border-ink-3'
      }`}
    >
      {loading ? <Loader2 className="size-4 animate-spin text-analyst" /> : <Upload className="size-4 text-ink-3" />}
      <div>
        <div className="text-[13px] font-medium text-ink">Subí un CSV o Excel</div>
        <div className="text-[11px] text-ink-3">Hasta {info?.max_mb ?? 10} MB</div>
      </div>
      <input
        ref={input}
        type="file"
        className="hidden"
        accept={info?.extensiones.join(',')}
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) onFile(f)
          e.target.value = ''
        }}
      />
    </div>
  )
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="mb-1 px-2 text-[11px] font-medium tracking-wide text-ink-3 uppercase">{title}</h3>
      <ul className="space-y-0.5">{children}</ul>
    </section>
  )
}

interface ItemProps {
  active: boolean
  loading?: boolean
  icon: typeof Upload
  title: string
  sub?: string
  onClick: () => void
}

function Item({ active, loading, icon: Icon, title, sub, onClick }: ItemProps) {
  return (
    <li>
      <button
        type="button"
        onClick={onClick}
        className={`flex w-full items-start gap-2.5 rounded-lg px-2 py-2 text-left transition-colors ${active ? 'bg-surface-2' : 'hover:bg-white/[0.03]'}`}
      >
        {loading ? (
          <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin text-analyst" />
        ) : (
          <Icon className={`mt-0.5 size-4 shrink-0 ${active ? 'text-analyst' : 'text-ink-3'}`} />
        )}
        <span className="min-w-0">
          <span className={`line-clamp-2 text-[13px] leading-snug ${active ? 'text-ink' : 'text-ink-2'}`}>{title}</span>
          {sub && <span className="mt-0.5 line-clamp-1 text-[11.5px] text-ink-3">{sub}</span>}
        </span>
      </button>
    </li>
  )
}
