// La app: panel lateral (datos y corridas grabadas) y, al centro, la conversación en vivo o la
// reproducción de una corrida grabada.

import { useCallback, useEffect, useState } from 'react'
import { api, type Example, type Info } from './api'
import { ExampleView } from './components/ExampleView'
import { HowItWorks } from './components/HowItWorks'
import { LiveChat } from './components/LiveChat'
import { Sidebar, type View } from './components/Sidebar'
import { useLive, type Source } from './useLive'

export default function App() {
  const [info, setInfo] = useState<Info | null>(null)
  const [examples, setExamples] = useState<Example[] | null>(null)
  const [view, setView] = useState<View>({ kind: 'live' })
  const [drawer, setDrawer] = useState(false)
  const [help, setHelp] = useState(false)

  const refresh = useCallback(() => {
    api.info().then(setInfo).catch(() => setInfo(null))
  }, [])
  useEffect(refresh, [refresh])
  useEffect(() => {
    api.examples().then(setExamples).catch(() => setExamples([]))
  }, [])

  const live = useLive(refresh)

  function pick(src: Source, file?: File) {
    setView({ kind: 'live' })
    setDrawer(false)
    // Volver a los datos de prueba que ya están cargados no borra la conversación.
    const same = src.kind === 'ej' && live.source?.kind === 'ej' && live.source.slug === src.slug && live.data
    if (!same) live.load(src, file)
  }

  function showExample(id?: string) {
    const target = id ?? examples?.find((e) => e.eventos)?.id ?? examples?.[0]?.id
    if (!target) return
    setView({ kind: 'example', id: target })
    setDrawer(false)
  }

  const example = view.kind === 'example' ? examples?.find((e) => e.id === view.id) : undefined
  const closeHelp = useCallback(() => setHelp(false), [])

  return (
    <div className="flex h-dvh overflow-hidden">
      <Sidebar
        info={info}
        examples={examples}
        view={view}
        live={live}
        open={drawer}
        onClose={() => setDrawer(false)}
        onPick={pick}
        onExample={showExample}
        onLive={() => {
          setView({ kind: 'live' })
          setDrawer(false)
        }}
        onHelp={() => setHelp(true)}
      />
      <main className="flex min-w-0 flex-1 flex-col">
        {example ? (
          <ExampleView example={example} info={info} onMenu={() => setDrawer(true)} onTry={() => setView({ kind: 'live' })} />
        ) : (
          <LiveChat live={live} info={info} onMenu={() => setDrawer(true)} onPick={pick} onExample={() => showExample()} />
        )}
      </main>
      <HowItWorks open={help} info={info} onClose={closeHelp} />
    </div>
  )
}
