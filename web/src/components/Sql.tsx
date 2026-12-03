// Resaltado de SQL mínimo (palabras clave, funciones, textos y números).

const KEYWORDS = new Set(
  ('select from where group by order having limit as and or not in is null case when then else end join left right ' +
    'inner outer on distinct over partition with union all asc desc between like ilike filter interval true false cast')
    .split(' '),
)

const TOKEN = /('(?:[^']|'')*')|("(?:[^"]|"")*")|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z0-9_]*)(\s*\()?|(\s+)|(.)/g

export function SqlCode({ sql, className = '' }: { sql: string; className?: string }) {
  const parts: React.ReactNode[] = []
  const re = new RegExp(TOKEN.source, 'g')
  let m: RegExpExecArray | null
  let i = 0
  while ((m = re.exec(sql))) {
    const [all, str, ident, num, word, paren] = m
    if (str) parts.push(<span key={i++} className="sql-str">{str}</span>)
    else if (ident) parts.push(<span key={i++}>{ident}</span>)
    else if (num) parts.push(<span key={i++} className="sql-num">{num}</span>)
    else if (word) {
      const lower = word.toLowerCase()
      if (KEYWORDS.has(lower)) parts.push(<span key={i++} className="sql-kw">{word}</span>)
      else if (paren) parts.push(<span key={i++} className="sql-fn">{word}</span>)
      else parts.push(<span key={i++}>{word}</span>)
      if (paren) parts.push(<span key={i++}>{paren}</span>)
    } else parts.push(all)
  }
  return (
    <pre className={`scroll-thin overflow-x-auto font-mono text-[12.5px] leading-relaxed whitespace-pre-wrap text-ink-2 ${className}`}>
      <code>{parts}</code>
    </pre>
  )
}
