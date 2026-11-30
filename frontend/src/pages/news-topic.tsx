import { NewsFeed } from "@/components/news-feed"
import { SecurityDesk, TechnologyDesk } from "@/components/intelligence"
import type { Category } from "@/lib/api"

export function NewsTopic({ category, label, description }: { category: Category; label: string; description: string }) {
  return (
    <>
      <h1>{label}</h1>
      <p className="page-description">{description}</p>
      {category === "ai-security" ? <SecurityDesk /> : <TechnologyDesk />}
      <NewsFeed key={category} fixedCategory={category} />
    </>
  )
}

