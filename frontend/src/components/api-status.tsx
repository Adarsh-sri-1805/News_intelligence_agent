import { useEffect, useState } from "react"
import { Activity, RefreshCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { checkHealth } from "@/lib/api"

type Status = "checking" | "online" | "offline"
const messages: Record<Status, string> = {
  checking: "Checking connection",
  online: "API connected",
  offline: "API unavailable",
}

export function ApiStatus() {
  const [status, setStatus] = useState<Status>("checking")
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 5000)
    let active = true
    checkHealth(controller.signal)
      .then((healthy) => { if (active) setStatus(healthy ? "online" : "offline") })
      .catch(() => { if (active) setStatus("offline") })
      .finally(() => window.clearTimeout(timeout))
    return () => {
      active = false
      controller.abort()
      window.clearTimeout(timeout)
    }
  }, [attempt])

  return (
    <div className="status-row">
      <span className="tile-icon"><Activity size={20} /></span>
      <div className="status-copy">
        <h3>FastAPI backend</h3>
        <p role="status"><span className={`status-dot ${status}`} />{messages[status]}</p>
      </div>
      <Button variant="outline" size="icon" type="button" aria-label="Refresh API status"
        title="Refresh API status" disabled={status === "checking"} onClick={() => {
          setStatus("checking")
          setAttempt(attempt + 1)
        }}>
        <RefreshCw />
      </Button>
    </div>
  )
}

