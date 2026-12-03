// "Cómo funciona": los agentes, qué pasa con los datos y la evaluación, en un diálogo.

import { AnimatePresence, motion } from 'motion/react'
import { X } from 'lucide-react'
import { useEffect } from 'react'
import { AGENTS, DEFAULT_ROLES, shortModel } from '../agents'
import type { Info } from '../api'

const POINTS = [
  ['El modelo nunca ve el archivo.', 'Ve un perfil (columnas, tipos, algunas filas) y los resultados de las consultas que decide hacer.'],
  ['SQL en una caja cerrada.', 'DuckDB en modo solo lectura, sin internet ni acceso a otros archivos.'],
  ['Cada cifra se verifica.', 'Cita su consulta y se compara contra el resultado antes de publicarse; el Critic revisa además la lógica.'],
  ['Tus datos, tu sesión.', 'Las celdas se tratan como datos, nunca como instrucciones, y el archivo se borra a las pocas horas.'],
]

export function HowItWorks({ open, info, onClose }: { open: boolean; info: Info | null; onClose: () => void }) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  const repo = info?.repo ?? 'https://github.com/AugustoSoria/excel-data-checking'
  const roles = info?.roles ?? DEFAULT_ROLES

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
          <motion.div
            role="dialog"
            aria-modal
            aria-label="Cómo funciona"
            initial={{ opacity: 0, scale: 0.97, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: 8 }}
            className="scroll-thin relative max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-line-strong bg-surface p-6 shadow-2xl"
          >
            <button type="button" onClick={onClose} className="absolute top-4 right-4 rounded-md p-1 text-ink-3 hover:text-ink" aria-label="Cerrar">
              <X className="size-4" />
            </button>
            <h2 className="text-base font-semibold text-ink">Cómo funciona</h2>

            <ol className="mt-4 space-y-2">
              {AGENTS.map((a) => (
                <li key={a.id} className="flex items-baseline gap-3 text-[13px]">
                  <span className="w-20 shrink-0 font-medium" style={{ color: a.color }}>
                    {a.name}
                  </span>
                  <span className="flex-1 text-ink-2">{a.role}</span>
                  <span className="shrink-0 font-mono text-[11px] text-ink-3">
                    {roles[a.id]
                      .map((r) => info?.modelos?.[r])
                      .filter((m): m is string => !!m)
                      .map(shortModel)
                      .join(' / ')}
                  </span>
                </li>
              ))}
            </ol>

            <ul className="mt-5 space-y-2 border-t border-line pt-4 text-[13px] leading-relaxed text-ink-3">
              {POINTS.map(([title, text]) => (
                <li key={title}>
                  <span className="text-ink">{title}</span> {text}
                </li>
              ))}
            </ul>

            <p className="mt-5 border-t border-line pt-4 text-[13px] leading-relaxed text-ink-3">
              Evaluado con datos sintéticos de respuesta conocida: <span className="text-ink">9/9 respuestas correctas</span> (un solo agente: 8/9) y{' '}
              <span className="text-ink">100 % de las anomalías encontradas</span> (un solo agente: 50 %).{' '}
              <a href={`${repo}#resultados-de-la-evaluación`} target="_blank" rel="noreferrer" className="text-analyst hover:underline">
                Ver la evaluación
              </a>
            </p>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  )
}
