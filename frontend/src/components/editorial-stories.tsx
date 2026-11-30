import { useState } from "react"
import { Cpu, Shield } from "lucide-react"
import { Link } from "react-router"
import type { Article } from "@/lib/api"
import { articlePath, categoryLabels, formatPublication } from "@/lib/editorial"

export function StoryImage({ article, eager = false }: { article: Article; eager?: boolean }) {
  const [failed, setFailed] = useState(false)
  const Icon = article.category === "ai-security" ? Shield : Cpu
  return (
    <div className={`story-art ${article.category}`} aria-hidden="true">
      {article.image_url && !failed ? (
        <img src={article.image_url} alt="" loading={eager ? "eager" : "lazy"} referrerPolicy="no-referrer"
          onError={() => setFailed(true)} />
      ) : <Icon size={56} strokeWidth={1.15} />}
    </div>
  )
}

export function StoryList({ articles }: { articles: Article[] }) {
  return articles.length ? (
    <ul className="editorial-list">
      {articles.map((article) => (
        <li key={article.id}>
          <Link to={articlePath(article.id)}>{article.title}</Link>
          <p>{article.source}{article.published_at && <> · <time dateTime={article.published_at}>{formatPublication(article.published_at)}</time></>}</p>
        </li>
      ))}
    </ul>
  ) : <p className="editorial-muted">No stories available yet.</p>
}

export function StoryCategory({ article }: { article: Article }) {
  return <span className={`news-category ${article.category}`}>{categoryLabels[article.category]}</span>
}

