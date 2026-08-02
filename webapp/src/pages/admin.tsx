import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Switch } from "@/components/ui/switch"
import { Topbar } from "@/components/layout"
import { getHealth } from "@/lib/api"

const PROVIDERS = [
  { id: "ollama", name: "Ollama (Local)", url: "http://localhost:11434/v1", isCloud: false },
  { id: "openai", name: "OpenAI (Cloud)", url: "https://api.openai.com/v1", isCloud: true },
  { id: "groq", name: "Groq (Cloud)", url: "https://api.groq.com/openai/v1", isCloud: true },
  { id: "anthropic", name: "Anthropic (Cloud)", url: "https://api.anthropic.com/v1", isCloud: true },
  { id: "openrouter", name: "OpenRouter (Cloud)", url: "https://openrouter.ai/api/v1", isCloud: true },
  { id: "custom", name: "Custom Endpoint", url: "", isCloud: false },
]

export function AdminView() {
  const [provider, setProvider] = useState<string>("ollama")
  const [baseUrl, setBaseUrl] = useState<string>("http://localhost:11434/v1")
  const [apiKey, setApiKey] = useState<string>("ollama")
  const [model, setModel] = useState<string>("llama3.2:3b")
  const [strict, setStrict] = useState<boolean>(true)
  const [tagging, setTagging] = useState<boolean>(true)
  const [saved, setSaved] = useState<boolean>(false)

  useEffect(() => {
    getHealth()
      .then((h) => {
        setStrict(h.privacy_mode === "strict")
        if (h.provider) setProvider(h.provider)
        if (h.llm_base_url) setBaseUrl(h.llm_base_url)
        if (h.llm_model) setModel(h.llm_model)
      })
      .catch(() => {})
  }, [])

  function handleProviderChange(val: string) {
    setProvider(val)
    const found = PROVIDERS.find((p) => p.id === val)
    if (found && found.id !== "custom") {
      setBaseUrl(found.url)
    }
  }

  const selectedPreset = PROVIDERS.find((p) => p.id === provider)
  const isCloudSelected = selectedPreset?.isCloud ?? false

  return (
    <>
      <Topbar title="Admin">
        <Button variant="outline" size="sm">
          Re-index all
        </Button>
        <Button size="sm" onClick={() => setSaved(true)}>
          {saved ? "Saved" : "Save changes"}
        </Button>
      </Topbar>
      <ScrollArea className="flex-1">
        <div className="mx-auto max-w-2xl p-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">LLM Provider</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">Provider Preset</Label>
                <select
                  value={provider}
                  onChange={(e) => handleProviderChange(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground outline-none focus:ring-1 focus:ring-accent"
                >
                  {PROVIDERS.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">Base URL</Label>
                {provider === "custom" ? (
                  <Input
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                    placeholder="https://my-custom-llm.com/v1"
                    spellCheck={false}
                  />
                ) : (
                  <Input
                    value={baseUrl}
                    disabled
                    className="bg-muted/40 text-muted-foreground cursor-not-allowed"
                    spellCheck={false}
                  />
                )}
                <p className="text-[11px] text-muted-foreground/70">
                  {provider === "custom"
                    ? "Specify your custom OpenAI-compatible base URL."
                    : `Resolved automatically for ${selectedPreset?.name}.`}
                </p>
              </div>

              {strict && isCloudSelected && (
                <div className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive">
                  <strong>Strict Privacy Warning:</strong> Cloud provider ({selectedPreset?.name}) chosen while
                  Strict Privacy Mode is active. The backend will refuse requests to cloud endpoints unless PRIVACY_MODE is set to disabled.
                </div>
              )}

              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">API key</Label>
                <Input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder="ollama or your API key"
                  spellCheck={false}
                />
              </div>

              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">Model Name</Label>
                <Input
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  placeholder="e.g. llama3.2:3b, gpt-4o, llama-3.3-70b-versatile"
                  spellCheck={false}
                />
              </div>
            </CardContent>
          </Card>

          <Card className="mt-4">
            <CardHeader>
              <CardTitle className="text-sm">Tagging</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="rounded-md border border-warning/30 bg-warning/5 px-3 py-2 text-xs text-warning">
                Tagging runs on your LLM — a small local model via Ollama is free and recommended.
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
