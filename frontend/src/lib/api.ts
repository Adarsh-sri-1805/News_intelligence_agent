const apiBase = "/api"

export async function localFetch(path: string, options: RequestInit = {}) {
  const headers = new Headers(options.headers)
  headers.set("X-Local-Client", "1")
  const response = await fetch(`${apiBase}${path}`, { ...options, headers, cache: "no-store" })
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail
    const message = typeof detail === "string" ? detail : response.status === 429 ? "Request limit reached. Try again later." :
      response.status === 503 ? "Local storage or provider unavailable. Check backend setup." : "Request could not be completed."
    throw new Error(message)
  }
  return response
}

export async function publicData<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, { signal })
  if (!response.ok) throw new Error("Data unavailable")
  return response.json()
}

export async function checkHealth(signal: AbortSignal) {
  const response = await fetch(`${apiBase}/health`, {
    signal,
    cache: "no-store",
    headers: { Accept: "application/json" },
  })
  if (!response.ok) throw new Error("Health request failed")
  const result: unknown = await response.json()
  return typeof result === "object" && result !== null && "status" in result && result.status === "ok"
}

export type Category = "ai-technology" | "ai-security"

export type Article = {
  id: string
  title: string
  description: string
  source: string
  original_url: string
  image_url: string | null
  published_at: string | null
  category: Category
  collected_at: string
}

export type NewsPage = {
  items: Article[]
  total: number
  page: number
  page_size: number
  failed_sources: number
  checked_sources: number
  analyses?: Record<string, ArticleAnalysis>
}

export type Citation = { source: string; url: string }
export type ExplanationDepth = "technical" | "simplified"
export type ArticleExplanation = { explanation: string; citations: Citation[]; updated_at: string }

export type ArticleAnalysis = {
  status: "pending" | "processing" | "retrying" | "summarized" | "analyzed" | "failed"
  updated_at: string
  summary: string | null
  tags: string[]
  takeaways: string[]
  importance: number | null
  why_it_matters: string | null
  risks: string[]
  mitigations: string[]
  citations: Citation[]
}

const explanationRequests = new Map<string, Promise<ArticleExplanation>>()

export function fetchExplanation(articleId: string, depth: ExplanationDepth): Promise<ArticleExplanation> {
  const key = `${articleId}:${depth}`
  const pending = explanationRequests.get(key)
  if (pending) return pending

  const request = requestExplanation(articleId, depth).finally(() => explanationRequests.delete(key))
  explanationRequests.set(key, request)
  return request
}

async function requestExplanation(articleId: string, depth: ExplanationDepth): Promise<ArticleExplanation> {
  const response = await fetch(`${apiBase}/analysis/${encodeURIComponent(articleId)}/explanation?depth=${depth}`, {
    method: "POST",
    headers: { "X-Local-Client": "1", Accept: "application/json" },
  })
  if (response.status === 429) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === "string" ? body.detail : "AI is busy. Try again shortly.")
  }
  if (!response.ok) throw new Error("Could not load this explanation.")
  return response.json()
}

export async function fetchNews(query: string, signal: AbortSignal): Promise<NewsPage> {
  const response = await fetch(`${apiBase}/news?${query}`, { signal, headers: { Accept: "application/json" } })
  if (!response.ok) throw new Error("News request failed")
  return response.json()
}

export type NewsSource = { source: { id: string; name: string; category: Category } }
export type ArticleDetail = Article & {
  analysis?: ArticleAnalysis | null
  explanations?: Partial<Record<ExplanationDepth, ArticleExplanation>>
}

export async function fetchNewsSources(signal: AbortSignal): Promise<NewsSource[]> {
  const response = await fetch(`${apiBase}/news/sources`, { signal })
  if (!response.ok) throw new Error("Sources unavailable")
  return response.json()
}

export async function fetchArticle(id: string, signal: AbortSignal): Promise<ArticleDetail | null> {
  const response = await fetch(`${apiBase}/news/${encodeURIComponent(id)}`, { signal })
  if (response.status === 404) return null
  if (!response.ok) throw new Error("Article unavailable")
  return response.json()
}

export async function refreshNews(): Promise<{ state: string }[]> {
  const response = await fetch(`${apiBase}/news/refresh`, {
    method: "POST",
    headers: { "X-Local-Client": "1", Accept: "application/json" },
  })
  if (response.status === 429) throw new Error(`Try again in ${response.headers.get("Retry-After") ?? "a few"} seconds.`)
  if (!response.ok) throw new Error("Could not refresh news.")
  return response.json()
}

export type ProviderMetrics = {
  provider: "groq" | "gemini"
  model: string
  availability: "disabled" | "unverified" | "available" | "degraded" | "cooldown"
  requests_today: number
  failed_requests_today: number
  pipeline_requests_today: number
  pipeline_requests_per_day: number
  last_error: { task: string; reason: string; occurred_at: string } | null
  input_tokens_today: number
  output_tokens_today: number
  total_tokens_today: number
  quota_tokens_today: number
  average_latency_ms: number | null
  cache_hit_rate: number | null
  fallback_requests_today: number
  requests_per_day: number
  tokens_per_day: number
  requests_per_minute: number
  tokens_per_minute: number
  requests_last_minute: number
  quota_tokens_last_minute: number
  queued: number
}

export async function fetchProviderMetrics(signal: AbortSignal): Promise<ProviderMetrics[]> {
  const response = await fetch(`${apiBase}/llm/metrics`, {
    headers: { "X-Local-Client": "1", Accept: "application/json" },
    cache: "no-store",
    signal,
  })
  if (!response.ok) throw new Error("Metrics request failed")
  return response.json()
}

export async function ownerData<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await localFetch(path, { signal })
  return response.json()
}

export async function ownerWrite(path: string, method: string, data?: object) {
  return localFetch(path, {
    method,
    ...(data === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }),
  })
}

export type OwnerPreferences = {
  display_name: string; track_reading_history: boolean; topics: string[]
  companies: string[]; news_alerts: boolean; briefing_length: number
}

