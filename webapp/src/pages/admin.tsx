import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Switch } from "@/components/ui/switch"
import { Topbar } from "@/components/layout"

export function AdminView() {
  const [strict, setStrict] = useState(true)
  const [tagging, setTagging] = useState(true)

  return (
    <>
      <Topbar title="Admin">
        <Button variant="outline" size="sm">
          Re-index all
        </Button>
        <Button size="sm">Save changes</Button>
      </Topbar>
      <ScrollArea className="flex-1">
        <div className="mx-auto max-w-2xl p-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">LLM</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">Base URL</Label>
                <Input defaultValue="http://localhost:11434/v1" spellCheck={false} />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">API key</Label>
                <Input type="password" defaultValue="ollama" spellCheck={false} />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">Model</Label>
                <Input defaultValue="llama3.2:3b" spellCheck={false} />
              </div>
            </CardContent>
          </Card>
          <Card className="mt-4">
            <CardHeader>
              <CardTitle className="text-sm">Tagging</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="rounded-md border border-warning/30 bg-warning/5 px-3 py-2 text-xs text-warning">
                Tagging runs on your cloud model — a small local model via Ollama is free and
                recommended.
              </p>
              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">
                  Tagger model <span className="text-muted-foreground/60">(empty = main LLM)</span>
                </Label>
                <Input placeholder="qwen2.5:1.5b" spellCheck={false} />
              </div>
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-sm">Enable tagging</div>
                  <div className="text-xs text-muted-foreground">LLM tags bookmarks at ingestion</div>
                </div>
                <Switch checked={tagging} onCheckedChange={setTagging} />
              </div>
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-sm">Strict privacy mode</div>
                  <div className="text-xs text-muted-foreground">
                    Refuse non-localhost LLM/embedding endpoints
                  </div>
                </div>
                <Switch checked={strict} onCheckedChange={setStrict} />
              </div>
            </CardContent>
          </Card>
          <Card className="mt-4">
            <CardHeader>
              <CardTitle className="text-sm">Danger zone</CardTitle>
            </CardHeader>
            <CardContent className="flex gap-2">
              <Button variant="outline" size="sm" className="border-destructive/40 text-destructive">
                Re-index everything
              </Button>
              <Button variant="outline" size="sm" className="border-destructive/40 text-destructive">
                Clear memory
              </Button>
            </CardContent>
          </Card>
        </div>
      </ScrollArea>
    </>
  )
}
