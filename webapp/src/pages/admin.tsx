import { useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Switch } from "@/components/ui/switch"
import { Topbar } from "@/components/layout"
import { getAdminConfig, updateAdminConfig, getModelStatus, pullOllamaModel, deleteOllamaModel, reindexAll, getAccessToken, regenerateAccessToken, setApiToken, API_BASE, getCategories, saveCategories, suggestCategories, renameCategory, mergeCategories, deleteCategory, retagAllSources, getRetagStatus, getCacheStats, clearCaches, type McpServerConfig, type CategoryInfo, type ModelStatus } from "@/lib/api"
import { isReadOnly } from "@/lib/remote"

const PROVIDERS = [
  { id: "ollama", name: "Ollama (Local)", url: "http://localhost:11434/v1", isCloud: false },
  { id: "openai", name: "OpenAI (Cloud)", url: "https://api.openai.com/v1", isCloud: true },
  { id: "groq", name: "Groq (Cloud)", url: "https://api.groq.com/openai/v1", isCloud: true },
  { id: "anthropic", name: "Anthropic (Cloud)", url: "https://api.anthropic.com/v1", isCloud: true },
  { id: "openrouter", name: "OpenRouter (Cloud)", url: "https://openrouter.ai/api/v1", isCloud: true },
  { id: "custom", name: "Custom Endpoint", url: "", isCloud: false },
]

const EMBEDDING_PROVIDERS = [
  { id: "local", name: "Local (sentence-transformers, runs in-process)", isCloud: false },
  { id: "openai", name: "OpenAI Embeddings (Cloud)", isCloud: true },
  { id: "voyage", name: "Voyage AI (Cloud)", isCloud: true },
  { id: "custom", name: "Custom Embedding API", isCloud: false },
]

export function AdminView({ readOnly: readOnlyProp = false, section = "models" }: { readOnly?: boolean; section?: string }) {
  const readOnly = readOnlyProp || isReadOnly()
  const [provider, setProvider] = useState<string>("ollama")
  const [baseUrl, setBaseUrl] = useState<string>("http://localhost:11434/v1")
  const [apiKey, setApiKey] = useState<string>("")
  const [hasExistingKey, setHasExistingKey] = useState<boolean>(false)
  const [model, setModel] = useState<string>("gemma4:e2b")
  const [customModel, setCustomModel] = useState<boolean>(false)
  const [embeddingProvider, setEmbeddingProvider] = useState<string>("local")
  const [embeddingModel, setEmbeddingModel] = useState<string>("all-MiniLM-L6-v2")
  const [embeddingBaseUrl, setEmbeddingBaseUrl] = useState<string>("")
  const [embeddingApiKey, setEmbeddingApiKey] = useState<string>("")
  const [hasEmbeddingKey, setHasEmbeddingKey] = useState<boolean>(false)
  const [strict, setStrict] = useState<boolean>(true)
  const [tagging, setTagging] = useState<boolean>(true)
  const [memoryEnabled, setMemoryEnabled] = useState<boolean>(true)
  const [memoryBackend, setMemoryBackend] = useState<string>("local")
  const [mem0Installed, setMem0Installed] = useState<boolean>(true)
  const [cogneeEnabled, setCogneeEnabled] = useState<boolean>(false)
  const [cogneeInstalled, setCogneeInstalled] = useState<boolean>(true)
  const [mcpHttpEnabled, setMcpHttpEnabled] = useState<boolean>(false)
  const [mcpPort, setMcpPort] = useState<number>(8900)
  const [accessToken, setAccessToken] = useState<string>("")
  const [tokenLoading, setTokenLoading] = useState<boolean>(false)
  const [backendUrl, setBackendUrl] = useState<string>("http://127.0.0.1:8008")
  const [tokenSaved, setTokenSaved] = useState<boolean>(false)
  const [mcpServers, setMcpServers] = useState<McpServerConfig[]>([])
  const [toolPolicies, setToolPolicies] = useState<Record<string, string>>({})
  const [modelStatus, setModelStatus] = useState<ModelStatus | null>(null)
  const [modelStatusLoading, setModelStatusLoading] = useState<boolean>(false)
  const [pullingModel, setPullingModel] = useState<{ name: string; percent: number | null; status: string } | null>(null)
  const [deletingModel, setDeletingModel] = useState<string | null>(null)
  const [probeEnabled, setProbeEnabled] = useState<boolean>(false)
  const [probeInterval, setProbeInterval] = useState<number>(168)
  const [digestEnabled, setDigestEnabled] = useState<boolean>(false)
  const [digestTopics, setDigestTopics] = useState<string>("")
  const [digestInterval, setDigestInterval] = useState<number>(168)
  const [cacheEmbedding, setCacheEmbedding] = useState<boolean>(true)
  const [cacheRetrieval, setCacheRetrieval] = useState<boolean>(true)
  const [cacheAnswer, setCacheAnswer] = useState<boolean>(true)
  const [cacheTtlHours, setCacheTtlHours] = useState<number>(24)
  const [cacheLiveTools, setCacheLiveTools] = useState<boolean>(true)
  const [cacheLiveTtlHours, setCacheLiveTtlHours] = useState<number>(1)
  const [langfuseHost, setLangfuseHost] = useState<string>("")
  const [langfusePublicKey, setLangfusePublicKey] = useState<string>("")
  const [langfuseSecretKey, setLangfuseSecretKey] = useState<string>("")
  const [hasLangfuseKey, setHasLangfuseKey] = useState<boolean>(false)
  const [langfuseInstalled, setLangfuseInstalled] = useState<boolean>(true)
  const [evalAgentMetrics, setEvalAgentMetrics] = useState<boolean>(false)
  const [evalRagMetrics, setEvalRagMetrics] = useState<boolean>(false)
  const [evalLlmJudge, setEvalLlmJudge] = useState<boolean>(false)
  const [evalLiveSampling, setEvalLiveSampling] = useState<string>("off")
  const [cacheStats, setCacheStats] = useState<{ embeddings: number; retrieval: number; answers: number }>({ embeddings: 0, retrieval: 0, answers: 0 })
  const [clearingCache, setClearingCache] = useState(false)
  const [newServerName, setNewServerName] = useState("")
  const [newServerUrl, setNewServerUrl] = useState("")
  const [newServerAuth, setNewServerAuth] = useState("")
  const [categories, setCategories] = useState<CategoryInfo[]>([])
  const [catLoading, setCatLoading] = useState(false)
  const [suggesting, setSuggesting] = useState(false)
  const [retagging, setRetagging] = useState(false)
  const [retagProgress, setRetagProgress] = useState<string>("")

  const [loading, setLoading] = useState<boolean>(true)
  const [saving, setSaving] = useState<boolean>(false)
  const [saved, setSaved] = useState<boolean>(false)
  const [reindexing, setReindexing] = useState<boolean>(false)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [dirty, setDirty] = useState<boolean>(false)
  const snapshotRef = useRef<string>("")
  const baselineCaptured = useRef(false)

  // Capture the "clean" baseline once the config finishes loading and the
  // state has flushed, then track changes against it.
  useEffect(() => {
    if (loading || catLoading || baselineCaptured.current) return
    baselineCaptured.current = true
    snapshotRef.current = JSON.stringify([
      provider, baseUrl, apiKey, model,
      embeddingProvider, embeddingModel, embeddingBaseUrl, embeddingApiKey,
      tagging, memoryEnabled, cogneeEnabled,
      mcpHttpEnabled, mcpPort, mcpServers,
      strict, backendUrl, toolPolicies,
      probeEnabled, probeInterval,
      digestEnabled, digestTopics, digestInterval, cacheEmbedding, cacheRetrieval, cacheAnswer, cacheTtlHours, cacheLiveTools, cacheLiveTtlHours,
      langfuseHost, langfusePublicKey,
      evalAgentMetrics, evalRagMetrics, evalLlmJudge, evalLiveSampling,
      categories.map((c) => c.name),
    ])
    setDirty(false)
  })

  // Dirty-state: compare the current form fields against the loaded baseline.
  useEffect(() => {
    if (loading || !baselineCaptured.current) return
    const current = JSON.stringify([
      provider, baseUrl, apiKey, model,
      embeddingProvider, embeddingModel, embeddingBaseUrl, embeddingApiKey,
      tagging, memoryEnabled, cogneeEnabled,
      mcpHttpEnabled, mcpPort, mcpServers,
      strict, backendUrl, toolPolicies,
      probeEnabled, probeInterval,
      digestEnabled, digestTopics, digestInterval, cacheEmbedding, cacheRetrieval, cacheAnswer, cacheTtlHours, cacheLiveTools, cacheLiveTtlHours,
      langfuseHost, langfusePublicKey,
      evalAgentMetrics, evalRagMetrics, evalLlmJudge, evalLiveSampling,
      categories.map((c) => c.name),
    ])
    setDirty(current !== snapshotRef.current)
  })

  useEffect(() => {
    if (!saved) return
    const timer = setTimeout(() => setSaved(false), 3000)
    return () => clearTimeout(timer)
  }, [saved])

  useEffect(() => {
    getAdminConfig()
      .then((cfg: any) => {
        setProvider(cfg.llm_provider ?? "ollama")
        setBaseUrl(cfg.llm_base_url ?? "http://localhost:11434/v1")
        if (cfg.llm_api_key) setHasExistingKey(true)
        setApiKey("") // Always start blank, never prefill with current key
        setModel(cfg.llm_model ?? "gemma4:e2b")
        setEmbeddingProvider(cfg.embedding_provider ?? "local")
        setEmbeddingModel(cfg.embedding_model ?? "all-MiniLM-L6-v2")
        if (cfg.embedding_api_key) setHasEmbeddingKey(true)
        setEmbeddingBaseUrl(cfg.embedding_base_url ?? "")
        setEmbeddingApiKey("") // never prefill the key
        setTagging(cfg.tagging_enabled ?? true)
        setMemoryEnabled(cfg.memory_enabled ?? true)
        setMemoryBackend(cfg.memory_backend ?? "local")
        setMem0Installed(cfg.mem0_installed ?? true)
        setCogneeEnabled(cfg.cognee_enabled ?? false)
        setCogneeInstalled(cfg.cognee_installed ?? true)
        setMcpHttpEnabled(cfg.mcp_http_enabled ?? false)
        setMcpPort(cfg.mcp_http_port ?? 8900)
        setStrict(cfg.privacy_mode === "strict")
        setBackendUrl(cfg.backend_url ?? window.location.origin ?? "http://127.0.0.1:8008")
        setMcpServers(cfg.mcp_servers ?? [])
        setToolPolicies(cfg.tool_policies ?? {})
        setProbeEnabled(cfg.dead_link_probe_enabled ?? false)
        setProbeInterval(cfg.dead_link_probe_interval_hours ?? 168)
        setDigestEnabled(cfg.digest_enabled ?? false)
        setDigestTopics((cfg.digest_topics ?? []).join(", "))
        setDigestInterval(cfg.digest_interval_hours ?? 168)
        setCacheEmbedding(cfg.cache_embedding ?? true)
        setCacheRetrieval(cfg.cache_retrieval ?? true)
        setCacheAnswer(cfg.cache_answer ?? true)
        setCacheTtlHours(cfg.cache_answer_ttl_hours ?? 24)
        setCacheLiveTools(cfg.cache_live_tools ?? true)
        setCacheLiveTtlHours(cfg.cache_live_tools_ttl_hours ?? 1)
        setLangfuseHost(cfg.langfuse_host ?? "")
        setLangfusePublicKey(cfg.langfuse_public_key ?? "")
        if (cfg.langfuse_secret_key) setHasLangfuseKey(true)
        setLangfuseSecretKey("")
        setLangfuseInstalled(cfg.langfuse_installed ?? true)
        setEvalAgentMetrics(cfg.eval_agent_metrics ?? false)
        setEvalRagMetrics(cfg.eval_rag_metrics ?? false)
        setEvalLlmJudge(cfg.eval_llm_judge ?? false)
        setEvalLiveSampling(cfg.eval_live_sampling ?? "off")
        if (cfg.tagging_enabled) void loadCategories()
        void loadCacheStats()
        // If Ollama is the active provider, show whether the configured model is
        // downloaded / ready (#260).
        if ((cfg.llm_provider ?? "ollama") === "ollama") void refreshModelStatus(cfg.llm_provider ?? "ollama")
      })
      .catch(() => setErrorMsg("Failed to load admin config"))
      .finally(() => setLoading(false))
  }, [])

  async function loadToken() {
    setTokenLoading(true)
    try {
      setAccessToken(await getAccessToken())
    } catch {
      setAccessToken("")
    } finally {
      setTokenLoading(false)
    }
  }

  useEffect(() => {
    void loadToken()
  }, [])

  async function handleRegenerate() {
    if (!window.confirm("Regenerate the access token? The old token will stop working immediately.")) return
    setTokenLoading(true)
    try {
      const token = await regenerateAccessToken()
      setAccessToken(token)
      setTokenSaved(true)
    } catch {
      setErrorMsg("Failed to regenerate token")
    } finally {
      setTokenLoading(false)
    }
  }

  function handleUseTokenHere() {
    setApiToken(accessToken)
    setTokenSaved(true)
  }

  function addMcpServer() {
    const name = newServerName.trim()
    if (!name) return
    const server: McpServerConfig = {
      name,
      url: newServerUrl.trim() || null,
      auth_token: newServerAuth.trim() || null,
      enabled: true,
    }
    setMcpServers((prev) => [...prev, server])
    setNewServerName(""); setNewServerUrl(""); setNewServerAuth("")
  }

  function updateMcpServer(idx: number, patch: Partial<McpServerConfig>) {
    setMcpServers((prev) => prev.map((s, i) => (i === idx ? { ...s, ...patch } : s)))
  }

  function removeMcpServer(idx: number) {
    setMcpServers((prev) => prev.filter((_, i) => i !== idx))
  }

  function   handleProviderChange(val: string) {
    setProvider(val)
    setCustomModel(false)
    const found = PROVIDERS.find((p) => p.id === val)
    if (found && found.id !== "custom") {
      setBaseUrl(found.url)
    }
    // Ollama's OpenAI-compatible API key is the literal string 'ollama' — the
    // backend default. Auto-fill it so the user doesn't have to know this (#260).
    if (val === "ollama" && !apiKey) {
      setApiKey("ollama")
    }
    setModelStatus(null)
    void refreshModelStatus(val)
  }

  async function refreshModelStatus(forProvider?: string, forModel?: string) {
    const p = forProvider ?? provider
    if (p !== "ollama") {
      setModelStatus(null)
      return
    }
    setModelStatusLoading(true)
    try {
      const st = await getModelStatus({ provider: p, model: forModel ?? model, baseUrl })
      setModelStatus(st)
      // If the configured model is now installed (e.g. after install), show the
      // select again instead of the custom-model input.
      if (st.installed_models?.includes(model)) setCustomModel(false)
    } catch {
      setModelStatus({ provider: p, model: forModel ?? model, kind: "ollama", ready: null, installed_models: null, message: "Could not check model status." })
    } finally {
      setModelStatusLoading(false)
    }
  }

  async function handleInstallModel() {
    if (!model.trim()) return
    if (!window.confirm(`Download '${model}' into Ollama? This pulls the model over the network (can take a few minutes).`)) return
    setPullingModel({ name: model, percent: null, status: "starting…" })
    try {
      const stream = await pullOllamaModel(model, baseUrl)
      const reader = stream.getReader()
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        if (value.error) {
          setErrorMsg(`Ollama pull failed: ${value.error}`)
          break
        }
        setPullingModel({ name: model, percent: value.percent, status: value.status })
      }
      setStatusMsg(`Model '${model}' installed.`)
      void refreshModelStatus(provider, model)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Ollama pull failed")
    } finally {
      setPullingModel(null)
    }
  }

  async function handleUninstallModel() {
    if (!model.trim()) return
    if (!window.confirm(`Uninstall '${model}' from Ollama? This removes the downloaded model (can be re-downloaded later).`)) return
    setDeletingModel(model)
    try {
      await deleteOllamaModel(model, baseUrl)
      setStatusMsg(`Model '${model}' uninstalled.`)
      void refreshModelStatus(provider, model)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Ollama delete failed")
    } finally {
      setDeletingModel(null)
    }
  }

  function handleRestoreLocalDefaults() {
    if (!window.confirm("Reset LLM + embedding to fully-local defaults? Ollama gemma4:e2b + all-MiniLM-L6-v2.")) return
    setProvider("ollama")
    setBaseUrl("http://localhost:11434/v1")
    setApiKey("")
    setModel("gemma4:e2b")
    setEmbeddingProvider("local")
    setEmbeddingModel("all-MiniLM-L6-v2")
    setEmbeddingBaseUrl("")
    setEmbeddingApiKey("")
    setStrict(true)
    if (hasExistingKey) setHasExistingKey(false)
    if (hasEmbeddingKey) setHasEmbeddingKey(false)
    void refreshModelStatus("ollama", "gemma4:e2b")
    setStatusMsg("Local defaults set — click 'Save config' to persist.")
  }

  async function handleSave() {
    setSaving(true)
    setSaved(false)
    setErrorMsg(null)
    setStatusMsg(null)

    try {
      const res = await updateAdminConfig({
        llm_provider: provider,
        llm_base_url: baseUrl,
        llm_api_key: apiKey.trim() ? apiKey.trim() : undefined,
        llm_model: model,
        embedding_provider: embeddingProvider,
        embedding_model: embeddingModel,
        embedding_base_url: embeddingBaseUrl || null,
        embedding_api_key: embeddingApiKey.trim() ? embeddingApiKey.trim() : undefined,
        tagging_enabled: tagging,
        memory_enabled: memoryEnabled,
        memory_backend: memoryBackend,
        cognee_enabled: cogneeEnabled,
        mcp_http_enabled: mcpHttpEnabled,
        mcp_http_port: mcpPort,
        mcp_servers: mcpServers,
        backend_url: backendUrl,
        tool_policies: toolPolicies,
        dead_link_probe_enabled: probeEnabled,
        dead_link_probe_interval_hours: probeInterval,
        digest_enabled: digestEnabled,
        digest_topics: digestTopics.split(",").map((t) => t.trim()).filter(Boolean),
        digest_interval_hours: digestInterval,
        privacy_mode: strict ? "strict" : "disabled",
        langfuse_host: langfuseHost.trim() || null,
        langfuse_public_key: langfusePublicKey.trim() || null,
        langfuse_secret_key: langfuseSecretKey.trim() || undefined,
        cache_embedding: cacheEmbedding,
        cache_retrieval: cacheRetrieval,
        cache_answer: cacheAnswer,
        cache_answer_ttl_hours: cacheTtlHours,
        cache_live_tools: cacheLiveTools,
        cache_live_tools_ttl_hours: cacheLiveTtlHours,
        eval_agent_metrics: evalAgentMetrics,
        eval_rag_metrics: evalRagMetrics,
        eval_llm_judge: evalLlmJudge,
        eval_live_sampling: evalLiveSampling,
      })
      setSaved(true)
      if (res.llm_api_key) setHasExistingKey(true)
      setApiKey("") // Reset to blank after save
      if (res.embedding_api_key) setHasEmbeddingKey(true)
      setEmbeddingApiKey("")
      if (provider === "ollama") void refreshModelStatus()
      snapshotRef.current = JSON.stringify([
        provider, baseUrl, "", model,
        embeddingProvider, embeddingModel, embeddingBaseUrl, "",
        tagging, memoryEnabled, cogneeEnabled,
        mcpHttpEnabled, mcpPort, mcpServers,
        strict, backendUrl, toolPolicies,
      probeEnabled, probeInterval,
      digestEnabled, digestTopics, digestInterval, cacheEmbedding, cacheRetrieval, cacheAnswer, cacheTtlHours, cacheLiveTools, cacheLiveTtlHours,
      langfuseHost, langfusePublicKey,
      evalAgentMetrics, evalRagMetrics, evalLlmJudge, evalLiveSampling,
      categories.map((c) => c.name),
      ])
      setDirty(false)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Failed to save configuration")
    } finally {
      setSaving(false)
    }
  }

  async function handleReindex(confirmFirst = false) {
    if (confirmFirst && !window.confirm("Are you sure you want to drop and re-index all bookmark chunks?")) {
      return
    }

    setReindexing(true)
    setErrorMsg(null)
    setStatusMsg("Re-indexing in progress…")

    try {
      const res = await reindexAll()
      setStatusMsg(`Re-index complete! Re-indexed ${res.reindexed_count} bookmarks.`)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Re-index failed")
      setStatusMsg(null)
    } finally {
      setReindexing(false)
    }
  }

  const selectedPreset = PROVIDERS.find((p) => p.id === provider)
  const isCloudSelected = selectedPreset?.isCloud ?? false

  async function loadCacheStats() {
    try {
      const s = await getCacheStats()
      setCacheStats(s.entries ?? { embeddings: 0, retrieval: 0, answers: 0 })
    } catch {
      /* ignore */
    }
  }

  async function handleClearCaches() {
    setClearingCache(true)
    try {
      const res = await clearCaches()
      setCacheStats({ embeddings: 0, retrieval: 0, answers: 0 })
      setStatusMsg(`Caches cleared (${res.cleared.embeddings} embeddings, ${res.cleared.retrieval} retrieval, ${res.cleared.answers} answers).`)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Failed to clear caches")
    } finally {
      setClearingCache(false)
    }
  }

  const selectedEmbPreset = EMBEDDING_PROVIDERS.find((p) => p.id === embeddingProvider)
  const isEmbCloudSelected = selectedEmbPreset?.isCloud ?? false

  async function loadCategories() {
    setCatLoading(true)
    try {
      const cats = await getCategories()
      setCategories(cats.categories ?? [])
    } catch {
      setCategories([])
    } finally {
      setCatLoading(false)
    }
  }

  async function handleSuggest() {
    setSuggesting(true)
    setErrorMsg(null)
    try {
      const proposed = await suggestCategories()
      setCategories(proposed.map((name) => ({ name, count: 0 })))
      setStatusMsg("Starter taxonomy suggested — review below, then Save.")
    } catch (e: any) {
      setErrorMsg(e.message ?? "Taxonomy suggestion failed")
    } finally {
      setSuggesting(false)
    }
  }

  async function handleSaveCategories() {
    setSaving(true)
    setErrorMsg(null)
    try {
      const names = categories.map((c) => c.name).filter((n) => n.trim())
      await saveCategories(names)
      await loadCategories()
      setStatusMsg("Categories saved. Existing sources are not re-assigned until you re-tag.")
      setDirty(false)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Failed to save categories")
    } finally {
      setSaving(false)
    }
  }

  async function handleRenameCategory(name: string) {
    const next = window.prompt(`Rename "${name}" to:`, name)
    if (!next || next.trim() === name) return
    setErrorMsg(null)
    try {
      await renameCategory(name, next.trim())
      await loadCategories()
    } catch (e: any) {
      setErrorMsg(e.message ?? "Rename failed")
    }
  }

  async function handleMergeCategory(source: string) {
    const target = window.prompt(`Merge "${source}" into which category?`, "")
    if (!target || target.trim() === source) return
    setErrorMsg(null)
    try {
      await mergeCategories(source, target.trim())
      await loadCategories()
      setStatusMsg(`Merged "${source}" into "${target.trim()}"`)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Merge failed")
    }
  }

  async function handleDeleteCategory(name: string) {
    if (!window.confirm(`Delete category "${name}"? Its sources move to Uncategorized.`)) return
    setErrorMsg(null)
    try {
      const res = await deleteCategory(name)
      await loadCategories()
      setStatusMsg(`Deleted "${name}" — ${res.moved_to_uncategorized} source(s) moved to Uncategorized.`)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Delete failed")
    }
  }

  async function handleRetag() {
    if (!window.confirm("Re-tag ALL existing sources against the current taxonomy? This makes LLM calls for every active source.")) return
    setRetagging(true)
    setRetagProgress("starting…")
    setErrorMsg(null)
    try {
      await retagAllSources()
      const poll = setInterval(async () => {
        try {
          const st = await getRetagStatus()
          if (st.status === "done") {
            clearInterval(poll)
            setRetagProgress(`done — ${st.moved ?? 0} source(s) re-assigned`)
            setRetagging(false)
            await loadCategories()
          } else if (st.status === "error") {
            clearInterval(poll)
            setRetagProgress(`failed — ${st.error ?? "unknown"}`)
            setRetagging(false)
          } else if (st.total) {
            setRetagProgress(`${st.current ?? 0}/${st.total}`)
          }
        } catch {
          clearInterval(poll)
          setRetagging(false)
        }
      }, 1200)
    } catch (e: any) {
      setErrorMsg(e.message ?? "Re-tag failed to start")
      setRetagging(false)
    }
  }

  return (
    <>
      <Topbar title="Admin">
        {readOnly && (
          <span className="rounded bg-accent/10 px-1.5 py-0.5 text-[10px] text-accent">read-only</span>
        )}
        <Button size="sm" onClick={() => void handleSave()} disabled={saving || readOnly} className={dirty ? "ring-1 ring-accent/50" : ""}>
          {saving ? "Saving…" : saved ? "Saved ✓" : dirty ? "Save config · unsaved" : "Save config"}
        </Button>
      </Topbar>
      <ScrollArea className="flex-1">
        <div className="mx-auto max-w-2xl p-6">
          {errorMsg && (
            <div className="mb-4 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive">
              <strong>Error:</strong> {errorMsg}
            </div>
          )}

          {statusMsg && (
            <div className="mb-4 rounded-md border border-accent/40 bg-accent/10 p-3 text-xs text-accent">
              {statusMsg}
            </div>
          )}

          {loading ? (
            <p className="p-6 text-xs text-muted-foreground">Loading configuration…</p>
          ) : (
            <>
              {section === "models" && (
              <>
              <Card id="sec-llm">
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-sm font-semibold text-foreground">LLM Provider</CardTitle>
                    {!readOnly && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-6 px-2 text-[11px] border-accent/50 text-accent hover:bg-accent/10"
                        onClick={handleRestoreLocalDefaults}
                        title="Reset LLM + embedding to fully-local defaults (Ollama gemma4:e2b + all-MiniLM-L6-v2)"
                      >
                        ↺ Restore local defaults
                      </Button>
                    )}
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="space-y-1.5">
                    <Label className="text-xs text-muted-foreground">Provider Preset</Label>
                    <select
                      name="provider"
                      aria-label="Provider preset"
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
                        name="baseUrl"
                        aria-label="Base URL"
                        value={baseUrl}
                        onChange={(e) => setBaseUrl(e.target.value)}
                        placeholder="https://my-custom-llm.com/v1"
                        spellCheck={false}
                      />
                    ) : (
                      <Input
                        name="baseUrl"
                        aria-label="Base URL"
                        value={baseUrl}
                        disabled
                        className="bg-muted/40 text-muted-foreground cursor-not-allowed"
                        spellCheck={false}
                      />
                    )}
                  </div>

                  {strict && isCloudSelected && (
                    <div className="rounded-md border border-warning/40 bg-warning/10 p-3 text-xs text-warning">
                      <strong>Privacy Warning:</strong> Cloud provider selected with Strict Privacy mode active.
                      Cloud requests will be rejected by backend unless privacy mode is set to disabled.
                    </div>
                  )}

                  <div className="space-y-1.5">
                    <Label className="text-xs text-muted-foreground">API key</Label>
                    <Input
                      name="apiKey"
                      aria-label="API key"
                      type="password"
                      value={apiKey}
                      onChange={(e) => setApiKey(e.target.value)}
                      placeholder={
                        hasExistingKey
                          ? "key set (******) · leave blank to keep current"
                          : "ollama or your API key · leave blank to keep current"
                      }
                      spellCheck={false}
                    />
                  </div>

                  {provider === "ollama" && (
                    <div className="rounded-md border border-accent/30 bg-accent/5 px-2.5 py-1.5 text-[11px] text-accent-foreground">
                      <strong>Local model</strong> — private &amp; free, runs on your machine. Local models are slower and simpler than
                      cloud models. For faster, higher-quality answers, consider a cloud provider (deepseek, gpt, claude, etc.).
                    </div>
                  )}

                  <div className="space-y-1.5">
                    <Label className="text-xs text-muted-foreground">Model Name</Label>
                    {provider === "ollama" && (modelStatus?.installed_models?.length ?? 0) > 0 && !customModel ? (
                      <select
                        name="model"
                        aria-label="Model Name"
                        value={modelStatus?.installed_models?.includes(model) ? model : "__custom__"}
                        onChange={(e) => {
                          const v = e.target.value
                          if (v === "__custom__") {
                            setCustomModel(true)
                            return
                          }
                          setModel(v)
                          void refreshModelStatus(provider, v)
                        }}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground outline-none focus:ring-1 focus:ring-accent"
                      >
                        {(modelStatus?.installed_models ?? []).map((m) => (
                          <option key={m} value={m}>{m}</option>
                        ))}
                        <option value="__custom__">custom model…</option>
                      </select>
                    ) : (
                      <Input
                        name="model"
                        aria-label="Model Name"
                        value={model}
                        onChange={(e) => {
                          setModel(e.target.value)
                          if (provider === "ollama") void refreshModelStatus(provider, e.target.value)
                        }}
                        placeholder={provider === "ollama" ? "type an Ollama model name (e.g. gemma4:e2b)" : "e.g. gpt-4o, llama-3.3-70b-versatile"}
                        spellCheck={false}
                      />
                    )}
                    {provider === "ollama" && (
                      <div className="mt-1.5">
                        {modelStatusLoading ? (
                          <p className="text-[11px] text-muted-foreground">Checking model status…</p>
                        ) : pullingModel ? (
                          <div className="rounded-md border border-accent/40 bg-accent/10 px-2.5 py-1.5 text-[11px] text-accent">
                            <div className="flex items-center justify-between gap-2">
                              <span>Installing {pullingModel.name}…</span>
                              <span className="font-mono">{pullingModel.percent != null ? `${pullingModel.percent}%` : pullingModel.status}</span>
                            </div>
                            {pullingModel.percent != null && (
                              <div className="mt-1 h-1 w-full overflow-hidden rounded bg-muted/40">
                                <div className="h-full bg-accent transition-all" style={{ width: `${pullingModel.percent}%` }} />
                              </div>
                            )}
                          </div>
                        ) : modelStatus ? (
                          <div className={`rounded-md border px-2.5 py-1.5 text-[11px] ${modelStatus.ready === true ? "border-success/40 bg-success/10 text-success" : modelStatus.ready === false ? "border-warning/40 bg-warning/10 text-warning" : "border-muted bg-muted/40 text-muted-foreground"}`}>
                            <div className="flex items-center justify-between gap-2">
                              <span>{modelStatus.ready === true ? "✓ " : modelStatus.ready === false ? "↓ " : ""}{modelStatus.message}</span>
                              {modelStatus.ready === false && !readOnly && !deletingModel && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  className="h-6 shrink-0 px-2 text-[10px] border-accent/50 text-accent hover:bg-accent/10"
                                  onClick={() => void handleInstallModel()}
                                >
                                  Install
                                </Button>
                              )}
                              {modelStatus.ready === true && !readOnly && !pullingModel && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  className="h-6 shrink-0 px-2 text-[10px] border-destructive/40 text-destructive hover:bg-destructive/10"
                                  onClick={() => void handleUninstallModel()}
                                  disabled={deletingModel !== null}
                                >
                                  {deletingModel === model ? "Uninstalling…" : "Uninstall"}
                                </Button>
                              )}
                            </div>
                            {modelStatus.tools_capable === false && (
                              <div className="mt-1.5 rounded border border-warning/40 bg-warning/10 px-2 py-1 text-[10px] text-warning">
                                ⚠ This model does not support tool calling — the agent can't search/retrieve your bookmarks. Pick a tool-capable model (e.g. qwen2.5, llama3.2, qwen3).
                              </div>
                            )}
                            {modelStatus.installed_models && modelStatus.installed_models.length > 0 && (
                              <span className="block text-[10px] text-muted-foreground mt-0.5">
                                Installed: {modelStatus.installed_models.slice(0, 8).join(", ")}{modelStatus.installed_models.length > 8 ? "…" : ""}
                              </span>
                            )}
                          </div>
                        ) : null}
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>

              <Card id="sec-embedding" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Embedding Provider & Model</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="space-y-1.5">
                    <Label className="text-xs text-muted-foreground">Embedding Provider</Label>
                    <select
                      name="embeddingProvider"
                      aria-label="Embedding Provider"
                      value={embeddingProvider}
                      onChange={(e) => setEmbeddingProvider(e.target.value)}
                      className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground outline-none focus:ring-1 focus:ring-accent"
                    >
                      {EMBEDDING_PROVIDERS.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  {strict && isEmbCloudSelected && (
                    <div className="rounded-md border border-warning/40 bg-warning/10 p-3 text-xs text-warning">
                      <strong>Privacy Warning:</strong> Cloud embedding provider selected with Strict Privacy mode active.
                      Cloud requests will be rejected by backend unless privacy mode is set to disabled.
                    </div>
                  )}

                  <div className="space-y-1.5">
                    <Label className="text-xs text-muted-foreground">Embedding Model</Label>
                    <Input
                      name="embeddingModel"
                      aria-label="Embedding Model"
                      value={embeddingModel}
                      onChange={(e) => setEmbeddingModel(e.target.value)}
                      placeholder="all-MiniLM-L6-v2"
                      spellCheck={false}
                    />
                    <p className="text-[11px] text-muted-foreground/80">
                      {embeddingProvider === "local"
                        ? "Downloads once from HuggingFace on first use; no API key required. Changing the model requires a full re-index (dimension mismatch)."
                        : "Model name as the provider expects (e.g. text-embedding-3-small). Changing it requires a full re-index (dimension mismatch)."}
                    </p>
                  </div>

                  {embeddingProvider !== "local" && (
                    <>
                      <div className="space-y-1.5">
                        <Label className="text-xs text-muted-foreground">Embedding Base URL</Label>
                        {embeddingProvider === "custom" ? (
                          <Input
                            name="embeddingBaseUrl"
                            aria-label="Embedding Base URL"
                            value={embeddingBaseUrl}
                            onChange={(e) => setEmbeddingBaseUrl(e.target.value)}
                            placeholder="https://my-embedding-endpoint.com/v1"
                            spellCheck={false}
                          />
                        ) : (
                          <Input
                            name="embeddingBaseUrl"
                            aria-label="Embedding Base URL"
                            value={embeddingBaseUrl}
                            onChange={(e) => setEmbeddingBaseUrl(e.target.value)}
                            placeholder={embeddingProvider === "openai" ? "https://api.openai.com/v1" : "provider endpoint"}
                            spellCheck={false}
                          />
                        )}
                        <p className="text-[11px] text-muted-foreground/80">
                          Leave blank to use the provider default.
                        </p>
                      </div>

                      <div className="space-y-1.5">
                        <Label className="text-xs text-muted-foreground">Embedding API key</Label>
                        <Input
                          name="embeddingApiKey"
                          aria-label="Embedding API key"
                          type="password"
                          value={embeddingApiKey}
                          onChange={(e) => setEmbeddingApiKey(e.target.value)}
                          placeholder={
                            hasEmbeddingKey
                              ? "key set (******) · leave blank to keep current"
                              : "your embedding provider API key"
                          }
                          spellCheck={false}
                        />
                      </div>
                    </>
                  )}
                </CardContent>
              </Card>
              </>
              )}

              {section === "categories" && (
              <>
              <Card id="sec-categories" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Categories & Taxonomy</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm">Enable categories</div>
                      <div className="text-xs text-muted-foreground">One category per source, across bookmarks, web sources & documents. Off by default (zero LLM calls).</div>
                    </div>
                    <Switch
                      aria-label="Enable categories"
                      checked={tagging}
                      onCheckedChange={(v) => {
                        setTagging(v)
                        if (v) void loadCategories()
                      }}
                    />
                  </div>

                  {tagging && (
                    <div className="rounded-md border border-border/60 bg-muted/20 p-3">
                      <p className="mb-2 text-[11px] text-muted-foreground/80">
                        Categorization uses your main LLM (title + URL only — fast and free/cheap per source).
                      </p>
                      <div className="mb-2 flex items-center justify-between">
                        <div className="text-xs font-medium text-foreground">Taxonomy</div>
                        <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]" onClick={() => void handleSuggest()} disabled={suggesting || catLoading}>
                          {suggesting ? "Suggesting…" : "✨ Suggest starter taxonomy"}
                        </Button>
                      </div>
                      {catLoading ? (
                        <p className="py-1 text-[11px] text-muted-foreground">Loading…</p>
                      ) : categories.length === 0 ? (
                        <p className="py-1 text-[11px] text-muted-foreground">No categories yet — suggest a starter taxonomy, or add your own below.</p>
                      ) : (
                        <div className="space-y-1">
                          {categories.map((c) => (
                            <div key={c.name} className="flex items-center gap-2 rounded border border-border/50 bg-background/60 px-2 py-1 text-xs">
                              <span className="min-w-0 flex-1 truncate text-foreground">{c.name}</span>
                              <span className="text-muted-foreground/60">{c.count}</span>
                              <button
                                onClick={() => void handleRenameCategory(c.name)}
                                className="rounded border border-border/50 px-1.5 py-0.5 text-[10px] text-muted-foreground hover:border-accent/50 hover:text-accent"
                                aria-label={`Rename ${c.name}`}
                              >
                                rename
                              </button>
                              <button
                                onClick={() => void handleMergeCategory(c.name)}
                                className="rounded border border-border/50 px-1.5 py-0.5 text-[10px] text-muted-foreground hover:border-accent/50 hover:text-accent"
                                aria-label={`Merge ${c.name}`}
                              >
                                merge
                              </button>
                              <button
                                onClick={() => void handleDeleteCategory(c.name)}
                                className="rounded border border-border/50 px-1.5 py-0.5 text-[10px] text-muted-foreground hover:border-destructive/50 hover:text-destructive"
                                aria-label={`Delete ${c.name}`}
                              >
                                delete
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                      <div className="mt-2 flex items-center gap-2">
                        <Input
                          placeholder="+ add category"
                          className="flex-1 bg-muted/30 text-xs"
                          onKeyDown={(e) => {
                            if (e.key !== "Enter") return
                            const v = (e.target as HTMLInputElement).value.trim()
                            if (!v) return
                            setCategories((prev) => [...prev, { name: v, count: 0 }])
                            ;(e.target as HTMLInputElement).value = ""
                          }}
                        />
                        <Button size="sm" variant="outline" className="h-6 px-2 text-[11px] border-accent/50 text-accent hover:bg-accent/10" onClick={() => void handleSaveCategories()} disabled={saving}>
                          Save taxonomy
                        </Button>
                      </div>
                      {retagProgress && (
                        <p className="mt-2 text-[11px] text-accent">re-tag: {retagProgress}</p>
                      )}
                      {categories.length > 0 && (
                        <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-border/40 pt-2">
                          <span className="text-[11px] text-muted-foreground/80">
                            Taxonomy changed? Existing sources won't move until you re-tag them.
                          </span>
                          <Button size="sm" variant="outline" className="h-6 px-2 text-[11px] border-warning/40 text-warning hover:bg-warning/10" onClick={() => void handleRetag()} disabled={retagging}>
                            {retagging ? "Re-tagging…" : "Re-tag existing sources now"}
                          </Button>
                        </div>
                      )}
                    </div>
                   )}
                </CardContent>
              </Card>
              </>
              )}

              {section === "memory" && (
              <>
              <Card id="sec-memory" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Memory</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm">Memory (local)</div>
                      <div className="text-xs text-muted-foreground">
                        Agent remembers facts across sessions (SQLite + vectors, air-gapped)
                      </div>
                    </div>
                    <Switch aria-label="Memory (local)" checked={memoryEnabled} onCheckedChange={setMemoryEnabled} />
                  </div>
                  <div>
                    <Label className="text-xs text-muted-foreground">Memory backend</Label>
                    <select
                      name="memoryBackend"
                      aria-label="Memory backend"
                      value={memoryBackend}
                      onChange={(e) => setMemoryBackend(e.target.value)}
                      className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground outline-none focus:ring-1 focus:ring-accent"
                    >
                      <option value="local">Local (air-gapped, SQLite + vectors)</option>
                      <option value="mem0">Mem0 (LLM-based extraction, opt-in)</option>
                    </select>
                    {memoryBackend === "mem0" && (
                      <p className="mt-1 text-[11px] text-muted-foreground">
                        Mem0 uses the configured LLM to extract and update facts on save. Requires the LLM to be reachable.
                      </p>
                    )}
                    {memoryBackend === "mem0" && !mem0Installed && (
                      <div className="mt-1.5 rounded-md border border-warning/40 bg-warning/10 px-2.5 py-2 text-[11px] text-warning">
                        <strong>Mem0 SDK not installed</strong> — install the extra to enable it:
                        <code className="mt-1 block rounded bg-black/30 px-2 py-1 font-mono text-[10px] text-warning-foreground">
                          uv tool install --force brainmarks-agent[mem0]
                        </code>
                        <span className="mt-1 block text-[10px] text-warning/80">Then restart the server. Until then, Local memory is used.</span>
                      </div>
                    )}
                  </div>
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm">Graph memory (Cognee)</div>
                      <div className="text-xs text-muted-foreground">
                        Entity-level relational retrieval — extra storage + processing. Off by default.
                      </div>
                    </div>
                    <Switch
                      aria-label="Graph memory (Cognee)"
                      checked={cogneeEnabled}
                      onCheckedChange={(v) => {
                        if (cogneeEnabled && !v && !window.confirm("Disabling graph memory removes the graph store. Continue?")) {
                          return
                        }
                        setCogneeEnabled(v)
                      }}
                    />
                  </div>
                  {cogneeEnabled && (
                    <p className="rounded-md border border-warning/40 bg-warning/10 p-2 text-[11px] text-warning">
                      Graph memory enabled: entity-relation store grows with each remembered fact.
                      Requires additional local storage and processing; reversible from here.
                    </p>
                  )}
                  {cogneeEnabled && !cogneeInstalled && (
                    <div className="rounded-md border border-warning/40 bg-warning/10 px-2.5 py-2 text-[11px] text-warning">
                      <strong>Cognee SDK not installed</strong> — install the extra to enable graph memory:
                      <code className="mt-1 block rounded bg-black/30 px-2 py-1 font-mono text-[10px] text-warning-foreground">
                        uv tool install --force brainmarks-agent[cognee]
                      </code>
                      <span className="mt-1 block text-[10px] text-warning/80">Then restart the server.</span>
                    </div>
                  )}
                </CardContent>
              </Card>
              </>
              )}

              {section === "mcp" && (
              <Card id="sec-mcp-http" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">MCP Server (HTTP)</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm">Streamable HTTP server</div>
                      <div className="text-xs text-muted-foreground">
                        Expose BrainMarks tools to external AI apps. Localhost only; stdio available via <code>brainmarks mcp</code>.
                      </div>
                    </div>
                    <Switch aria-label="MCP server (Streamable HTTP)" checked={mcpHttpEnabled} onCheckedChange={setMcpHttpEnabled} />
                  </div>
                  {mcpHttpEnabled && (
                    <div className="space-y-1.5">
                      <Label className="text-xs text-muted-foreground">MCP HTTP port</Label>
                      <Input
                        type="number"
                        value={mcpPort}
                        onChange={(e) => setMcpPort(parseInt(e.target.value) || 8900)}
                        className="w-40 bg-muted/30 text-xs"
                      />
                      <p className="text-[11px] text-muted-foreground/80">
                        Restart the backend for the HTTP MCP server to start.
                      </p>
                    </div>
                  )}
                </CardContent>
              </Card>
              )}

              {section === "privacy" && (
              <>
              <Card id="sec-privacy" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Privacy</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm">Strict privacy mode</div>
                      <div className="text-xs text-muted-foreground">
                        Refuse non-localhost LLM/embedding endpoints
                      </div>
                    </div>
                    <Switch aria-label="Strict privacy mode" checked={strict} onCheckedChange={setStrict} />
                  </div>
                </CardContent>
              </Card>
              </>
              )}

              {section === "remote" && (
              <>
              <Card id="sec-remote" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Remote Access</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-[11px] text-muted-foreground/80">
                    Access your library from another device. Requests to non-localhost hosts require the token below
                    (localhost stays zero-auth). Share this URL + token with clients.
                  </p>
                  <div className="space-y-1.5">
                    <Label className="text-xs text-muted-foreground">Backend URL (what clients use)</Label>
                    <div className="flex items-center gap-2">
                      <Input
                        value={backendUrl}
                        onChange={(e) => setBackendUrl(e.target.value)}
                        className="flex-1 bg-muted/30 text-xs"
                        spellCheck={false}
                      />
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          window.localStorage.setItem("brainmarks.apiBase", backendUrl)
                          setTokenSaved(true)
                        }}
                      >
                        Use here
                      </Button>
                    </div>
                    <p className="text-[11px] text-muted-foreground/80">
                      Saves <code>brainmarks.apiBase</code> in this browser so the webapp points at this backend;
                      combine with the token below for remote access. Extension: use this URL + token in its settings.
                    </p>
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs text-muted-foreground">Access token</Label>
                    <div className="flex items-center gap-2">
                      <Input
                        value={accessToken}
                        readOnly
                        className="flex-1 bg-muted/40 font-mono text-xs"
                        spellCheck={false}
                        placeholder={tokenLoading ? "Loading…" : "not available"}
                      />
                      <Button size="sm" variant="outline" onClick={() => void handleRegenerate()} disabled={tokenLoading}>
                        Regenerate
                      </Button>
                      <Button size="sm" onClick={handleUseTokenHere} disabled={!accessToken}>
                        Use here
                      </Button>
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs text-muted-foreground">API base for this browser</Label>
                    <Input
                      value={window.localStorage.getItem("brainmarks.apiBase") ?? API_BASE}
                      readOnly
                      className="bg-muted/40 text-xs"
                      spellCheck={false}
                    />
                    <p className="text-[11px] text-muted-foreground/80">
                      Set <code>brainmarks.apiBase</code> in localStorage to point this browser at a remote backend;
                      the token above is then attached to every request.
                    </p>
                  </div>
                  {tokenSaved && (
                    <p className="rounded-md border border-accent/40 bg-accent/10 p-2 text-[11px] text-accent">
                      Token saved for this browser.
                    </p>
                  )}
                </CardContent>
              </Card>
              </>
              )}

              {section === "mcp" && (
              <Card id="sec-mcp" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">MCP Servers (external tools)</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-[11px] text-muted-foreground/80">
                    Tools from these servers join the agent loop, prefixed <code>mcp__&lt;server&gt;__&lt;tool&gt;</code>.
                    Connect over HTTP to a Streamable MCP endpoint; provide an auth key if the server requires one.
                    Mutating tools will prompt for approval.
                  </p>
                  {mcpServers.map((s, idx) => (
                    <div key={idx} className="flex items-center gap-2 rounded border border-border/60 bg-muted/20 px-2 py-1.5 text-xs">
                      <span className="min-w-0 flex-1 truncate text-foreground">{s.name}</span>
                      <span className="truncate text-muted-foreground/70">
                        {s.url ? s.url : "(no endpoint)"}
                        {s.auth_token ? " · auth ✓" : ""}
                      </span>
                      <Switch
                        checked={s.enabled}
                        onCheckedChange={(v) => updateMcpServer(idx, { enabled: v })}
                        aria-label={`Enable ${s.name}`}
                      />
                      <button
                        onClick={() => removeMcpServer(idx)}
                        aria-label={`Remove ${s.name}`}
                        className="rounded p-0.5 text-muted-foreground/60 hover:text-destructive"
                      >
                        ✕
                      </button>
                    </div>
                  ))}
                  <div className="flex flex-col gap-1.5 rounded border border-border/40 p-2 text-xs">
                    <Input
                      name="mcpServerName"
                      aria-label="MCP server name"
                      value={newServerName}
                      onChange={(e) => setNewServerName(e.target.value)}
                      placeholder="Server name (e.g. filesystem)"
                      className="bg-muted/30 text-xs"
                    />
                    <Input
                      name="mcpServerUrl"
                      aria-label="MCP endpoint URL"
                      value={newServerUrl}
                      onChange={(e) => setNewServerUrl(e.target.value)}
                      placeholder="Endpoint URL (e.g. https://mcp.example.com/mcp)"
                      className="bg-muted/30 text-xs"
                      spellCheck={false}
                    />
                    <Input
                      name="mcpServerAuth"
                      aria-label="MCP auth key"
                      value={newServerAuth}
                      onChange={(e) => setNewServerAuth(e.target.value)}
                      type="password"
                      placeholder="Auth key (optional)"
                      className="bg-muted/30 text-xs"
                      spellCheck={false}
                    />
                    <Button size="sm" variant="outline" onClick={addMcpServer} disabled={!newServerName.trim()}>
                      + Add server
                    </Button>
                    <p className="text-[10px] text-muted-foreground/70">Restart the backend to load newly added servers.</p>
                  </div>
                </CardContent>
              </Card>
              )}

              {section === "maintenance" && (
              <>
              <Card id="sec-maintenance" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Dead-link Probe</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-[11px] text-muted-foreground/80">
                    Periodically probe stored sources and mark unreachable ones dead. This makes network requests to
                    each stored URL (opt-in; default off).
                  </p>
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm">Background probe</div>
                      <div className="text-xs text-muted-foreground">Check sources on a schedule</div>
                    </div>
                    <Switch aria-label="Background dead-link probe" checked={probeEnabled} onCheckedChange={setProbeEnabled} />
                  </div>
                  {probeEnabled && (
                    <div className="space-y-1.5">
                      <Label className="text-xs text-muted-foreground">Interval (hours)</Label>
                      <Input
                        type="number"
                        value={probeInterval}
                        onChange={(e) => setProbeInterval(parseInt(e.target.value) || 168)}
                        className="w-40 bg-muted/30 text-xs"
                      />
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Scheduled Digests</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-[11px] text-muted-foreground/80">
                    Opt into a periodic, local summary of your saved topics (agent-synthesized, cited). Generated
                    locally; view past digests on the Dashboard.
                  </p>
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm">Digests</div>
                      <div className="text-xs text-muted-foreground">Generate on a schedule</div>
                    </div>
                    <Switch aria-label="Scheduled digests" checked={digestEnabled} onCheckedChange={setDigestEnabled} />
                  </div>
                  {digestEnabled && (
                    <div className="space-y-1.5">
                      <Label className="text-xs text-muted-foreground">Topics (comma-separated; empty = top tags)</Label>
                      <Input
                        value={digestTopics}
                        onChange={(e) => setDigestTopics(e.target.value)}
                        placeholder="python, ai, system-design"
                        className="bg-muted/30 text-xs"
                      />
                      <Label className="text-xs text-muted-foreground">Interval (hours)</Label>
                      <Input
                        type="number"
                        value={digestInterval}
                        onChange={(e) => setDigestInterval(parseInt(e.target.value) || 168)}
                        className="w-40 bg-muted/30 text-xs"
                      />
                    </div>
                  )}
                </CardContent>
              </Card>
              </>
              )}

              {section === "caching" && (
              <Card id="sec-caching" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Caching (cost optimization)</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-[11px] text-muted-foreground/80">
                    Transparent, quality-preserving caches reduce LLM/embedding spend for repeated work. All local (SQLite); nothing leaves your machine.
                  </p>
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-sm">Embedding cache</div>
                        <div className="text-xs text-muted-foreground">Reuse embeddings for repeated text (saves cloud-embedding cost + latency)</div>
                      </div>
                      <Switch aria-label="Embedding cache" checked={cacheEmbedding} onCheckedChange={setCacheEmbedding} />
                    </div>
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-sm">Retrieval cache</div>
                        <div className="text-xs text-muted-foreground">Cache search results for repeated queries (TTL + cleared on new content)</div>
                      </div>
                      <Switch aria-label="Retrieval cache" checked={cacheRetrieval} onCheckedChange={setCacheRetrieval} />
                    </div>
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-sm">Exact-answer cache</div>
                        <div className="text-xs text-muted-foreground">Serve a prior good answer for an identical question (skips the whole run)</div>
                      </div>
                      <Switch aria-label="Exact-answer cache" checked={cacheAnswer} onCheckedChange={setCacheAnswer} />
                    </div>
                    {cacheAnswer && (
                      <div className="space-y-1.5">
                        <Label className="text-xs text-muted-foreground">Answer cache TTL (hours)</Label>
                        <Input
                          type="number"
                          value={cacheTtlHours}
                          onChange={(e) => setCacheTtlHours(parseInt(e.target.value) || 24)}
                          className="w-40 bg-muted/30 text-xs"
                        />
                      </div>
                    )}
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-sm">Live-tool answer cache</div>
                        <div className="text-xs text-muted-foreground">Cache answers from web_search / fetch_page with a short TTL (web content goes stale)</div>
                      </div>
                      <Switch aria-label="Live-tool answer cache" checked={cacheLiveTools} onCheckedChange={setCacheLiveTools} />
                    </div>
                    {cacheLiveTools && (
                      <div className="space-y-1.5">
                        <Label className="text-xs text-muted-foreground">Live-tool answer TTL (hours)</Label>
                        <Input
                          type="number"
                          value={cacheLiveTtlHours}
                          onChange={(e) => setCacheLiveTtlHours(parseInt(e.target.value) || 1)}
                          className="w-40 bg-muted/30 text-xs"
                        />
                      </div>
                    )}
                  </div>
                  <div className="flex items-center justify-between border-t border-border/40 pt-3">
                    <span className="text-[11px] text-muted-foreground/80">
                      entries: {cacheStats.embeddings} embeddings · {cacheStats.retrieval} retrieval · {cacheStats.answers} answers
                    </span>
                    <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]" onClick={() => void handleClearCaches()} disabled={clearingCache}>
                      {clearingCache ? "Clearing…" : "Clear caches"}
                    </Button>
                  </div>
                </CardContent>
              </Card>
              )}

              {section === "evaluations" && (
              <Card id="sec-evaluations" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Evaluations</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-[11px] text-muted-foreground/80">
                    Metric families for the golden-set harness (on-demand) and sampled live responses. DeepEval metrics need the
                    <code> deepeval </code> extra; the judge runs on your configured LLM. All local.
                  </p>
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-sm">Agent metrics</div>
                        <div className="text-xs text-muted-foreground">Tool-correctness + agent trajectory (DeepEval)</div>
                      </div>
                      <Switch aria-label="Eval agent metrics" checked={evalAgentMetrics} onCheckedChange={setEvalAgentMetrics} />
                    </div>
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-sm">RAG metrics</div>
                        <div className="text-xs text-muted-foreground">Faithfulness + answer relevancy (DeepEval)</div>
                      </div>
                      <Switch aria-label="Eval RAG metrics" checked={evalRagMetrics} onCheckedChange={setEvalRagMetrics} />
                    </div>
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-sm">LLM-as-judge</div>
                        <div className="text-xs text-muted-foreground">Score answer quality 0-1 with the configured LLM</div>
                      </div>
                      <Switch aria-label="Eval LLM judge" checked={evalLlmJudge} onCheckedChange={setEvalLlmJudge} />
                    </div>
                    <div className="flex items-center justify-between border-t border-border/40 pt-2">
                      <div>
                        <div className="text-sm">Live auto-eval sampling</div>
                        <div className="text-xs text-muted-foreground">
                          Automatically run judge + faithfulness + answer-relevancy on a sample of real chat responses (cost-bounded)
                        </div>
                      </div>
                      <select
                        aria-label="Live eval sampling rate"
                        value={evalLiveSampling}
                        onChange={(e) => setEvalLiveSampling(e.target.value)}
                        className="rounded border border-input bg-background px-2 py-1 text-xs text-foreground outline-none focus:ring-1 focus:ring-accent"
                      >
                        <option value="off">off</option>
                        <option value="1-in-5">1 in 5</option>
                        <option value="1-in-10">1 in 10</option>
                        <option value="1-in-20">1 in 20</option>
                      </select>
                    </div>
                  </div>
                </CardContent>
              </Card>
              )}

              {section === "permissions" && (
              <Card id="sec-permissions" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Tool Permissions</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-[11px] text-muted-foreground/80">
                    Mutating tools (remember, delete, clear memory, external MCP tools) ask for approval by default;
                    read-only tools auto-run. Per-tool policy: <code>allow</code> (auto), <code>ask</code> (interrupt), <code>deny</code> (refuse).
                  </p>
                  {(["remember", "delete_source", "clear_memory", "add_document", "mcp__* (external)"]).map((t) => {
                    const key = t === "mcp__* (external)" ? "mcp__*" : t
                    const val = toolPolicies[key] ?? "ask"
                    return (
                      <div key={t} className="flex items-center gap-2 text-xs">
                        <span className="min-w-0 flex-1 truncate font-mono text-foreground">{t}</span>
                        <select
                          value={val}
                          onChange={(e) => setToolPolicies((prev) => ({ ...prev, [key]: e.target.value }))}
                          className="rounded border border-input bg-background px-2 py-1 text-xs outline-none focus:ring-1 focus:ring-accent"
                        >
                          <option value="allow">allow</option>
                          <option value="ask">ask</option>
                          <option value="deny">deny</option>
                        </select>
                      </div>
                    )
                  })}
                  <p className="text-[10px] text-muted-foreground/70">
                    External MCP tools are treated as mutating (ask) unless a policy is set. Save to persist.
                  </p>
                </CardContent>
              </Card>
              )}

              {section === "observability" && (
              <Card id="sec-observability" className="mt-6 border-t-2 border-t-accent/30">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-foreground">Observability & Tracing</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-[11px] text-muted-foreground/80">
                    Every agent run is traced locally (session-scoped SQLite) — see runs under
                    Dashboard → Observability / Traceability. Optionally export traces to your own
                    <strong> Langfuse </strong> instance for durable cross-session analytics.
                  </p>
                  {!langfuseInstalled && (
                    <div className="rounded-md border border-warning/40 bg-warning/10 px-2.5 py-2 text-[11px] text-warning">
                      <strong>Langfuse SDK not installed</strong> — traces stay local until you install the extra:
                      <code className="mt-1 block rounded bg-black/30 px-2 py-1 font-mono text-[10px] text-warning-foreground">
                        uv tool install --force brainmarks-agent[langfuse]
                      </code>
                      <span className="mt-1 block text-[10px] text-warning/80">Then restart the server and re-save your Langfuse keys.</span>
                    </div>
                  )}
                  <div className="space-y-1.5">
                    <Label htmlFor="langfuse-host" className="text-xs text-muted-foreground">Langfuse host</Label>
                    <Input
                      id="langfuse-host"
                      name="langfuseHost"
                      aria-label="Langfuse host"
                      value={langfuseHost}
                      onChange={(e) => setLangfuseHost(e.target.value)}
                      placeholder="https://cloud.langfuse.com"
                      spellCheck={false}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="langfuse-public-key" className="text-xs text-muted-foreground">Public key</Label>
                    <Input
                      id="langfuse-public-key"
                      name="langfusePublicKey"
                      aria-label="Langfuse public key"
                      value={langfusePublicKey}
                      onChange={(e) => setLangfusePublicKey(e.target.value)}
                      placeholder="pk-…"
                      spellCheck={false}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="langfuse-secret-key" className="text-xs text-muted-foreground">Secret key</Label>
                    <Input
                      id="langfuse-secret-key"
                      name="langfuseSecretKey"
                      aria-label="Langfuse secret key"
                      type="password"
                      value={langfuseSecretKey}
                      onChange={(e) => setLangfuseSecretKey(e.target.value)}
                      placeholder={hasLangfuseKey ? "key set (******) · leave blank to keep current" : "sk-…"}
                      spellCheck={false}
                    />
                  </div>
                  <p className="text-[11px] text-muted-foreground/80">
                    Saving the host + keys enables Langfuse export. Leave blank to keep traces local only.
                  </p>
                </CardContent>
              </Card>
              )}

              {section === "danger" && (
              <Card id="sec-danger" className="mt-6 border-t border-destructive/40 bg-destructive/5">
                <CardHeader>
                  <CardTitle className="text-sm font-semibold text-destructive">Danger Zone</CardTitle>
                </CardHeader>
                <CardContent className="flex gap-2">
                  {readOnly ? (
                    <p className="text-xs text-muted-foreground">
                      Read-only session — destructive actions (re-index, clear memory, token rotation) are disabled.
                    </p>
                  ) : (
                    <>
                  <Button
                    variant="outline"
                    size="sm"
                    className="border-destructive/40 text-destructive hover:bg-destructive/10"
                    onClick={() => void handleReindex(true)}
                    disabled={reindexing}
                  >
                    {reindexing ? "Re-indexing…" : "Re-index everything"}
                  </Button>
                    </>
                  )}
                </CardContent>
              </Card>
              )}
            </>
          )}
        </div>
      </ScrollArea>
    </>
  )
}
