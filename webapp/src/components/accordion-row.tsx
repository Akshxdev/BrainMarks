import { type ReactNode } from "react"
import { cn } from "@/lib/utils"

/** Single collapse row: a compact header that expands in place to reveal detail.
 * Keyboard accessible (native button: Enter/Space), aria-expanded/controls wired. */
export function AccordionRow({
  id,
  open,
  onToggle,
  header,
  children,
  className,
}: {
  id: string
  open: boolean
  onToggle: () => void
  header: ReactNode
  children: ReactNode
  className?: string
}) {
  const panelId = `${id}-panel`
  return (
    <div
      className={cn(
        "rounded border border-border/50 bg-muted/20",
        open && "border-border/80 bg-muted/30",
        className,
      )}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={onToggle}
        className="flex w-full items-center gap-2 rounded p-2 text-left focus-visible:ring-1 focus-visible:ring-accent focus:outline-none"
      >
        <span
          aria-hidden="true"
          className={cn("shrink-0 text-[10px] leading-none text-muted-foreground transition-transform", open && "rotate-90")}
        >
          ▸
        </span>
        <span className="min-w-0 flex-1">{header}</span>
      </button>
      {open && (
        <div id={panelId} className="mx-1.5 mb-1.5 mt-1 rounded border border-border/40 bg-background/60 p-2">
          {children}
        </div>
      )}
    </div>
  )
}
