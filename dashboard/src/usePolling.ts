import { useEffect, useEffectEvent } from 'react';

export function usePolling(
  enabled: boolean,
  scope: string,
  load: (signal: AbortSignal) => Promise<void>,
  period = 4_000,
) {
  const poll = useEffectEvent(load);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function run() {
      try {
        await poll(controller.signal);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(run, period);
      }
    }
    void run();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [enabled, scope, period]);
}
