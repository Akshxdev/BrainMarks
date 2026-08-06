import { type ReactNode } from "react"

/** Dependency-free markdown renderer (regex tokenizer) — renders the constructs
 * the LLM actually emits: headers, lists, bold, italic, code, links. Content is
 * treated as data: links are https-only, everything else is plain text
 * (XSS-safe by construction). Shared by chat + dashboard trace dropdowns. */
export function renderInline(text: string, keyBase: string): ReactNode[] {
  const tokens: ReactNode[] = []
  let lastIdx = 0
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s\)]+\))/g
  let m: RegExpExecArray | null
  let i = 0
  while ((m = re.exec(text)) !== null) {
    if (m.index > lastIdx) tokens.push(text.substring(lastIdx, m.index))
    const tok = m[1]
    if (tok.startsWith("**")) {
      tokens.push(<strong key={`${keyBase}-${i}`}>{tok.slice(2, -2)}</strong>)
    } else if (tok.startsWith("`")) {
      tokens.push(
        <code key={`${keyBase}-${i}`} className="rounded bg-muted/40 px-1 py-0.5 font-mono text-[12px]">
          {tok.slice(1, -1)}
        </code>,
      )
    } else if (tok.startsWith("[")) {
      const lm = /^\[([^\]]+)\]\((https?:\/\/[^\s\)]+)\)$/.exec(tok)
      if (lm) {
        tokens.push(
          <a key={`${keyBase}-${i}`} href={lm[2]} target="_blank" rel="noreferrer" className="text-accent underline hover:text-accent/80">
            {lm[1]}
          </a>,
        )
      } else {
        tokens.push(tok)
      }
    } else if (tok.startsWith("*")) {
      tokens.push(<em key={`${keyBase}-${i}`}>{tok.slice(1, -1)}</em>)
    } else {
      tokens.push(tok)
    }
    i++
    lastIdx = m.index + tok.length
  }
  if (lastIdx < text.length) tokens.push(text.substring(lastIdx))
  return tokens
}

export function Markdown({ text, className }: { text: string; className?: string }) {
  const lines = text.split("\n")
  const out: ReactNode[] = []
  let inList: "ul" | "ol" | null = null
  let listItems: string[] = []
  let key = 0

  function flushList() {
    if (!inList || listItems.length === 0) return
    const Tag = inList === "ul" ? "ul" : "ol"
    out.push(
      <Tag key={`list-${key++}`} className="my-1 list-inside list-disc space-y-0.5 pl-1">
        {listItems.map((li, liKey) => (
          <li key={liKey}>{renderInline(li, `li-${key}-${liKey}`)}</li>
        ))}
      </Tag>,
    )
    inList = null
    listItems = []
  }

  for (const line of lines) {
    const trimmed = line.trim()
    const h = /^(#{1,3})\s+(.*)$/.exec(trimmed)
    if (h) {
      flushList()
      const level = h[1].length
      const Tag = (level === 1 ? "h1" : level === 2 ? "h2" : "h3") as "h1"
      out.push(
        <Tag key={`h-${key++}`} className="mt-3 mb-1 font-semibold text-foreground" style={{ fontSize: level === 1 ? "15px" : level === 2 ? "14px" : "13px" }}>
          {renderInline(h[2], `h-${key}`)}
        </Tag>,
      )
      continue
    }
    const ul = /^[-*]\s+(.*)$/.exec(trimmed)
    if (ul) {
      if (inList !== "ul") {
        flushList()
        inList = "ul"
      }
      listItems.push(ul[1])
      continue
    }
    const ol = /^\d+[.)]\s+(.*)$/.exec(trimmed)
    if (ol) {
      if (inList !== "ol") {
        flushList()
        inList = "ol"
      }
      listItems.push(ol[1])
      continue
    }
    flushList()
    if (trimmed === "---" || trimmed === "***" || trimmed === "___") {
      out.push(<hr key={`hr-${key++}`} className="my-2 border-border/60" />)
      continue
    }
    if (trimmed === "") {
      out.push(<div key={`gap-${key++}`} className="h-2" />)
      continue
    }
    out.push(
      <p key={`p-${key++}`} className="my-1 leading-relaxed">
        {renderInline(line, `p-${key}`)}
      </p>,
    )
  }
  flushList()
  return <div className={className}>{out}</div>
}
