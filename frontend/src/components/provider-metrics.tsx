import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import { fetchProviderMetrics, type ProviderMetrics } from "@/lib/api"

const providerNames = { groq: "Groq", gemini: "Google Gemini" }
const availabilityLabels = {
  disabled: "Disabled",
  unverified: "Awaiting first request",
  available: "Available",
  degraded: "Last request failed",
  cooldown: "Rate-limited",
}

const number = new Intl.NumberFormat()
const percent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 })

function QuotaMeter({ label, used, limit }: { label: string; used: number; limit: number }) {
  return (
    <div className="quota-meter">
      <div><span>{label}</span><span>{number.format(used)} / {number.format(limit)}</span></div>
      <progress aria-label={label} aria-valuetext={`${number.format(used)} of ${number.format(limit)}`}
        max={limit} value={Math.min(used, limit)} />
    </div>
  )
}

function ProviderCard({ data }: { data: ProviderMetrics }) {
  return (
    <article className="provider-card">
      <div className="provider-heading">
        <div><h3>{providerNames[data.provider]}</h3><p>{data.model}</p></div>
        <span className="news-category">{availabilityLabels[data.availability]}</span>
      </div>
      <dl className="provider-values">
        <div><dt>Requests today</dt><dd>{number.format(data.requests_today)}</dd></div>
        <div><dt>Failed requests</dt><dd>{number.format(data.failed_requests_today)}</dd></div>
        <div><dt>Provider-reported tokens</dt><dd>{number.format(data.total_tokens_today)}</dd>
          <small>{number.format(data.input_tokens_today)} input · {number.format(data.output_tokens_today)} output</small></div>
        <div><dt>Average response latency</dt><dd>{data.average_latency_ms === null ? "—" : `${number.format(Math.round(data.average_latency_ms))} ms`}</dd></div>
        <div><dt>Cache hit rate</dt><dd>{data.cache_hit_rate === null ? "—" : percent.format(data.cache_hit_rate)}</dd></div>
        <div><dt>Fallback requests</dt><dd>{number.format(data.fallback_requests_today)}</dd></div>
      </dl>
      {data.last_error && (
        <p className="news-count">
          Latest error {data.last_error.reason} ? {data.last_error.task.replaceAll("_", " ")} ?{" "}
          <time dateTime={data.last_error.occurred_at}>{new Date(data.last_error.occurred_at).toLocaleString()}</time>
        </p>
      )}
      <QuotaMeter label="Daily request quota" used={data.requests_today} limit={data.requests_per_day} />
      {data.pipeline_requests_per_day > 0 ? (
        <QuotaMeter label="Daily pipeline request quota" used={data.pipeline_requests_today} limit={data.pipeline_requests_per_day} />
      ) : <p className="news-count">Pipeline requests disabled</p>}
      <QuotaMeter label="Daily token quota" used={data.quota_tokens_today} limit={data.tokens_per_day} />
      <QuotaMeter label="Rolling minute request quota" used={data.requests_last_minute} limit={data.requests_per_minute} />
      <QuotaMeter label="Rolling minute token quota" used={data.quota_tokens_last_minute} limit={data.tokens_per_minute} />
      <p className="news-count">Queued requests {number.format(data.queued)}</p>
    </article>
  )
}

export function ProviderMetricsPanel() {
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ revision: number; data?: ProviderMetrics[] }>()

  useEffect(() => {
    const controller = new AbortController()
    fetchProviderMetrics(controller.signal)
      .then((data) => { if (!controller.signal.aborted) setResult({ revision, data }) })
      .catch(() => { if (!controller.signal.aborted) setResult({ revision }) })
    return () => controller.abort()
  }, [revision])

  const loading = result?.revision !== revision
  const data = loading ? undefined : result.data

  return (
    <section className="account-panel" aria-labelledby="provider-metrics-heading">
      <div className="provider-heading">
        <div><h2 id="provider-metrics-heading">AI providers</h2><p>Daily totals reset at midnight UTC.</p></div>
        <Button variant="outline" type="button" disabled={loading} onClick={() => setRevision((value) => value + 1)}>
          Refresh metrics
        </Button>
      </div>
      {loading ? <p className="mt-3" role="status">Loading provider metrics…</p> : data ? (
        <div className="provider-grid">
          {data.map((provider) => <ProviderCard key={provider.provider} data={provider} />)}
        </div>
      ) : <p className="mt-3" role="alert">Could not load provider metrics.</p>}
    </section>
  )
}

