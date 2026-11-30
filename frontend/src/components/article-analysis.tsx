import { useState } from "react"
import { Button } from "@/components/ui/button"
import { fetchExplanation, type ArticleAnalysis, type ArticleExplanation, type Citation, type ExplanationDepth } from "@/lib/api"

const statusLabels = {
  pending: "Summary pending",
  processing: "Analyzing",
  retrying: "Analysis deferred",
  summarized: "Summarized",
  analyzed: "Analysis ready",
  failed: "Analysis unavailable",
}

function Citations({ items }: { items: Citation[] }) {
  return items.length > 0 && (
    <ul className="analysis-citations" aria-label="Analysis sources">
      {items.map(({ source, url }) => (
        <li key={url}><a href={url} target="_blank" rel="noopener noreferrer">{source}</a></li>
      ))}
    </ul>
  )
}

function ExplanationControls({ articleId, existing }: {
  articleId: string
  existing?: Partial<Record<ExplanationDepth, ArticleExplanation>>
}) {
  const [pending, setPending] = useState<ExplanationDepth>()
  const [mode, setMode] = useState<ExplanationDepth>()
  const [generated, setGenerated] = useState<Partial<Record<ExplanationDepth, ArticleExplanation>>>({})
  const [error, setError] = useState("")
  const explanations = { ...existing, ...generated }
  const result = mode ? explanations[mode] : undefined

  async function explain(depth: ExplanationDepth) {
    if (pending) return
    setError("")
    setMode(depth)
    if (explanations[depth]) return
    setPending(depth)
    try {
      const next = await fetchExplanation(articleId, depth)
      setGenerated((previous) => ({ ...previous, [depth]: next }))
    } catch (error) {
      setError(error instanceof Error ? error.message : "Could not generate an explanation.")
    } finally {
      setPending(undefined)
    }
  }

  return (
    <div className="analysis-explanations">
      <div className="analysis-actions">
        {<Button variant="outline" type="button" disabled={Boolean(pending)}
          aria-pressed={mode === "technical"} onClick={() => void explain("technical")}>Technical explanation</Button>}
        {<Button variant="outline" type="button" disabled={Boolean(pending)}
          aria-pressed={mode === "simplified"} onClick={() => void explain("simplified")}>Plain-language explanation</Button>}
      </div>
      {pending && <p role="status">Generating explanation…</p>}
      {error && <p role="alert">{error}</p>}
      {result && <div aria-live="polite"><p>{result.explanation}</p><Citations items={result.citations} /></div>}
    </div>
  )
}

export function ArticleAnalysisPanel({ articleId, analysis, explanations }: {
  articleId: string
  analysis?: ArticleAnalysis
  explanations?: Partial<Record<ExplanationDepth, ArticleExplanation>>
}) {
  return (
    <section className="article-analysis" aria-label="AI analysis">
      <div className="analysis-status">
        <span>{analysis ? statusLabels[analysis.status] : "Not analyzed"}</span>
        {analysis && (
          <time dateTime={analysis.updated_at}>
            Updated {new Date(analysis.updated_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
          </time>
        )}
        {analysis?.importance != null && <span className="news-category">Importance {analysis.importance}/100</span>}
      </div>
      {analysis?.summary && <div><h4>AI summary</h4><p>{analysis.summary}</p></div>}
      {Boolean(analysis?.tags.length) && <ul className="analysis-tags" aria-label="AI tags">
        {analysis?.tags.map((tag, index) => <li className="news-category" key={`${index}:${tag}`}>{tag}</li>)}
      </ul>}
      {Boolean(analysis?.takeaways.length) && <div>
        <h4>Key takeaways</h4>
        <ul className="analysis-bullets">{analysis?.takeaways.map((point, index) => <li key={index}>{point}</li>)}</ul>
      </div>}
      {(
        <details>
          <summary>{analysis?.why_it_matters ? "Why it matters" : "Story explanations"}</summary>
          {analysis?.why_it_matters && <p>{analysis.why_it_matters}</p>}
          {Boolean(analysis?.risks.length) && <div>
            <h4>Security risks</h4><ul className="analysis-bullets">{analysis?.risks.map((point, index) => <li key={index}>{point}</li>)}</ul>
          </div>}
          {Boolean(analysis?.mitigations.length) && <div>
            <h4>Documented mitigations</h4><ul className="analysis-bullets">{analysis?.mitigations.map((point, index) => <li key={index}>{point}</li>)}</ul>
          </div>}
          <ExplanationControls key={articleId} articleId={articleId} existing={explanations} />
        </details>
      )}
      {analysis && <Citations items={analysis.citations} />}
    </section>
  )
}

