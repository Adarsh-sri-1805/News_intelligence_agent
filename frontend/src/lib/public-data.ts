import { useEffect, useState } from "react"
import { publicData } from "@/lib/api"

export function usePublicData<T>(path: string) {
  const [result, setResult] = useState<{ path: string; data?: T }>()
  useEffect(() => {
    const controller = new AbortController()
    publicData<T>(path, controller.signal).then(data => {
      if (!controller.signal.aborted) setResult({ path, data })
    }).catch(() => {
      if (!controller.signal.aborted) setResult({ path })
    })
    return () => controller.abort()
  }, [path])
  return result?.path === path ? { data: result.data, loading: false } : { data: undefined, loading: true }
}

