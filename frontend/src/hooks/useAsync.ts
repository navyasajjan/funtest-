import { useCallback, useEffect, useState } from "react";

/** Load a value; keeps the last good data while reloading. Ignores answers from a superseded call. */
export function useAsync<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);

  const run = useCallback(load, deps);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setError(null);
    run()
      .then((d) => current && setData(d))
      .catch((e) => current && setError(e))
      .finally(() => current && setLoading(false));
    return () => { current = false; };
  }, [run, tick]);

  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { data, error, loading, reload, setData };
}
