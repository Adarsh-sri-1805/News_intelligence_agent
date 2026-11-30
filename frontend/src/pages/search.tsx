import { useSearchParams } from "react-router"
import { NewsFeed } from "@/components/news-feed"

export function SearchPage() {
  const [params] = useSearchParams()
  const query = params.get("q")?.slice(0, 160)
  return (
    <>
      <header className="briefing-header">
        <h1>Search news</h1>
        {query && <p>Results for “{query}”</p>}
      </header>
      <NewsFeed heading="Search results" globalResults />
    </>
  )
}

