import { useState } from "react"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { cn } from "@/lib/utils"

export type ScopeOption = { name: string; count: number }

/**
 * ScopeSelector — terminal-style category scope picker (v5).
 *
 * Renders a `--scope` flag trigger; opening it shows the category list with
 * counts and an "Uncategorized" bucket. `multi` (library) uses checkbox
 * semantics (spec: "select one or more → scoped to ONLY those categories");
 * chat uses single-select radio semantics.
 *
 * `value` is the selected scope name(s); an empty selection means "All".
 * "Uncategorized" is a virtual bucket (selection stored as that string).
 */
export function ScopeSelector({
  label = "scope",
  options,
  uncategorized = 0,
  value,
  onChange,
  multi = false,
}: {
  label?: string
  options: ScopeOption[]
  uncategorized?: number
  value: string[]
  onChange: (next: string[]) => void
  multi?: boolean
}) {
  const [open, setOpen] = useState(false)

  function isSelected(name: string) {
    return value.includes(name)
  }

  function toggle(name: string) {
    onChange(isSelected(name) ? value.filter((v) => v !== name) : [...value, name])
  }

  function clear() {
    onChange([])
    setOpen(false)
  }

  const summary =
    value.length === 0
      ? "all"
      : value.length === 1
        ? value[0]
        : `${value.length} scopes`

  return (
    <div className="flex items-center gap-1.5 text-[11px]">
      <span className="shrink-0 font-mono text-muted-foreground/70">--{label}</span>
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger
          aria-label={`Scope: ${summary}`}
          className={cn(
            "flex min-w-0 items-center gap-1 rounded-sm border border-border/70 bg-background/60 px-1.5 py-0.5 font-mono text-[11px] transition-colors outline-none",
            value.length > 0
              ? "border-accent/50 text-accent"
              : "text-muted-foreground hover:border-accent/40 hover:text-foreground",
            "data-open:border-accent/60 data-open:text-accent",
          )}
        >
          <span className="truncate max-w-40">{summary}</span>
          <span className="text-muted-foreground/50">{open ? "▾" : "▸"}</span>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="min-w-52">
          <DropdownMenuLabel className="font-mono uppercase tracking-wider text-[10px]">
            {label} · scope retrieval
          </DropdownMenuLabel>
          <DropdownMenuItem
            onClick={clear}
            data-state={value.length === 0 ? "checked" : undefined}
            className={cn(
              "font-mono text-xs",
              value.length === 0 ? "text-accent" : "text-muted-foreground",
            )}
          >
            <span className="mr-1.5 text-accent">{value.length === 0 ? "▣" : "·"}</span>
            <span className="flex-1">all</span>
            <span className="text-muted-foreground/50">full library</span>
          </DropdownMenuItem>
          {options.map((opt) => (
            <DropdownMenuItem
              key={opt.name}
              onSelect={(e) => {
                if (multi) e.preventDefault()
                toggle(opt.name)
              }}
              data-state={isSelected(opt.name) ? "checked" : undefined}
              className={cn(
                "font-mono text-xs",
                isSelected(opt.name) ? "text-accent" : "text-muted-foreground",
              )}
            >
              <span className="mr-1.5">{isSelected(opt.name) ? "▣" : "·"}</span>
              <span className="min-w-0 flex-1 truncate">{opt.name}</span>
              <span className="text-muted-foreground/50">{opt.count}</span>
            </DropdownMenuItem>
          ))}
          <DropdownMenuItem
            onSelect={(e) => {
              if (multi) e.preventDefault()
              toggle("Uncategorized")
            }}
            data-state={isSelected("Uncategorized") ? "checked" : undefined}
            className={cn(
              "font-mono text-xs",
              isSelected("Uncategorized") ? "text-accent" : "text-muted-foreground",
            )}
          >
            <span className="mr-1.5">{isSelected("Uncategorized") ? "▣" : "·"}</span>
            <span className="min-w-0 flex-1 truncate">Uncategorized</span>
            <span className="text-muted-foreground/50">{uncategorized}</span>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}
