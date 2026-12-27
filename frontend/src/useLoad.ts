import { useEffect, useState } from "react";
import { api, message } from "./api";

/** Load something from the API, and drop the reply if the page has moved on before it arrives. */
export function useLoad<T>(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({ path: null });
  useEffect(() => {
    if (!path) return;
    const stop = new AbortController();
    api<T>(path, "GET", undefined, stop.signal)
      .then((data) => setState({ path, data }))
      .catch((error) => stop.signal.aborted || setState({ path, error: message(error) }));
    return () => stop.abort();
  }, [path]);
  const current = state.path === path;
  return {
    data: state.data,
    error: current ? state.error : undefined,
    loading: Boolean(path) && !current,
    replace: (data: T) => setState({ path, data }),
  };
}
