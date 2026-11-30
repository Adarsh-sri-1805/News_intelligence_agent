import type { Article, ArticleAnalysis, Category } from "@/lib/api"

export const categoryLabels: Record<Category, string> = {
  "ai-technology": "AI Technology",
  "ai-security": "AI Security",
}

export const articlePath = (id: string) => `/articles/${id}`

export function formatPublication(value: string) {
  return new Date(value).toLocaleDateString(undefined, { dateStyle: "medium", timeZone: "UTC" })
}

const topicPatterns = [
  ["AI agents", /\b(?:ai agents?|agentic|coding agents?)\b/i],
  ["Language models", /\b(?:language models?|llms?)\b/i],
  ["Open source", /\bopen[- ](?:source|weight)\b/i],
  ["Model releases", /\b(?:models? (?:launch|release)|releases? (?:a |its )?(?:new )?models?)\b/i],
  ["AI safety", /\b(?:ai safety|alignment|guardrails?)\b/i],
  ["Prompt injection", /\bprompt injection\b/i],
  ["Cybersecurity", /\b(?:cybersecurity|security vulnerabilit\w*|malware)\b/i],
  ["AI infrastructure", /\b(?:ai infrastructure|gpus?|inference|data cent(?:er|re)s?)\b/i],
  ["Benchmarks", /\bbenchmarks?\b/i],
  ["Robotics", /\brobot(?:ic|ics|s)?\b/i],
] as const

export function trendingTopics(articles: Article[], analyses: Record<string, ArticleAnalysis> = {}) {
  const counts = new Map<string, number>()
  for (const article of articles) {
    const text = `${article.title} ${article.description}`
    const topics = new Map<string, string>()
    for (const [label, pattern] of topicPatterns) {
      if (pattern.test(text)) topics.set(label.toLowerCase(), label)
    }
    for (const tag of analyses[article.id]?.tags ?? []) {
      const label = tag.trim()
      if (label.length >= 3 && label.length <= 40) topics.set(label.toLowerCase(), label)
    }
    for (const [key] of topics) counts.set(key, (counts.get(key) ?? 0) + 1)
  }
  const display = new Map<string, string>(topicPatterns.map(([label]) => [label.toLowerCase(), label]))
  for (const analysis of Object.values(analyses)) {
    for (const tag of analysis.tags) {
      const key = tag.trim().toLowerCase()
      if (!display.has(key)) display.set(key, tag.trim())
    }
  }
  return [...counts]
    .filter(([, count]) => count > 1)
    .sort(([a, countA], [b, countB]) => countB - countA || a.localeCompare(b))
    .slice(0, 6)
    .map(([key, count]) => ({ label: display.get(key) ?? key, count }))
}

const ignored = new Set(["about", "after", "from", "have", "into", "latest", "more", "news", "that", "their", "these", "this", "with", "will", "your"])

export function relatedStories(article: Article, candidates: Article[]) {
  const words = (title: string) => new Set(title.toLowerCase().match(/[a-z0-9]{4,}/g)?.filter((word) => !ignored.has(word)) ?? [])
  const title = words(article.title)
  const score = (candidate: Article) => [...words(candidate.title)].filter((word) => title.has(word)).length
  return candidates.filter((candidate) => candidate.id !== article.id)
    .map((candidate) => ({ candidate, score: score(candidate) }))
    .sort((a, b) => b.score - a.score)
    .slice(0, 4).map(({ candidate }) => candidate)
}

