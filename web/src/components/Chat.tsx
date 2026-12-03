// Piezas comunes del panel principal: barra superior, hilo con desplazamiento y pregunta del usuario.

import { motion } from 'motion/react'
import { Menu } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { AGENTS } from '../agents'

export function TopBar({ onMenu, children, actions }: { onMenu: () => void; children: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <header className="relative z-10 flex h-13 shrink-0 items-center gap-3 border-b border-line px-4">
      <button type="button" onClick={onMenu} className="-ml-1 rounded-md p-1.5 text-ink-3 hover:bg-white/5 hover:text-ink md:hidden" aria-label="Abrir el panel">
        <Menu className="size-5" />
      </button>
      <div className="flex min-w-0 flex-1 items-center gap-2 text-sm">{children}</div>
      {actions}
    </header>
  )
}

/** Contenedor desplazable; baja al final cuando cambia `follow` (p. ej. una pregunta nueva). */
export function Thread({ follow, children, ...rest }: { follow: unknown; children: React.ReactNode } & React.HTMLAttributes<HTMLDivElement>) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = box.current
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [follow])
  return (
    <div ref={box} className="scroll-thin min-h-0 flex-1 overflow-y-auto" {...rest}>
      <div className="mx-auto max-w-3xl space-y-5 px-4 py-6 sm:px-6">{children}</div>
    </div>
  )
}

export function Question({ text }: { text: string }) {
  return (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-surface-2 px-4 py-2.5 text-[14.5px] text-ink">{text}</div>
    </motion.div>
  )
}

export function Logo({ size = 24 }: { size?: number }) {
  return (
    <span className="grid shrink-0 grid-cols-2 gap-0.5 rounded-md p-0.5" style={{ width: size, height: size }}>
      {AGENTS.slice(0, 4).map((a) => (
        <span key={a.id} className="rounded-[3px]" style={{ background: a.color }} />
      ))}
    </span>
  )
}
