import { useState } from "react"
import { ProviderMetricsPanel } from "@/components/provider-metrics"
import { ProviderKeys } from "@/components/provider-keys"
import { Button } from "@/components/ui/button"
import { refreshNews } from "@/lib/api"

export function Admin() {
  const [busy, setBusy] = useState(false)
  const [keyRevision, setKeyRevision] = useState(0)
  const [result, setResult] = useState<{ message: string; error: boolean }>()

  async function refresh() {
    if (busy) return
    setBusy(true)
    setResult(undefined)
    try {
      const sources = await refreshNews()
      const failures = sources.filter((source) => source.state === "error").length
      setResult({ message: `Collection finished. ${failures} of ${sources.length} feeds failed.`, error: false })
    } catch (error) {
      setResult({ message: error instanceof Error ? error.message : "Collection failed.", error: true })
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <h1>Admin</h1>
      <ProviderKeys onSaved={() => setKeyRevision(value => value + 1)} />
      <ProviderMetricsPanel key={keyRevision} />
            <section className="account-panel">
              <h2>News collection</h2>
              <Button className="mt-3" disabled={busy} onClick={() => void refresh()}>
                {busy ? "Collecting…" : "Refresh feeds"}
              </Button>
              {result && <p className="mt-3" role={result.error ? "alert" : "status"}>{result.message}</p>}
            </section>

    </>
  )
}

