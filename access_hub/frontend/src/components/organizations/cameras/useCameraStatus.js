import { useCallback, useEffect, useRef, useState } from 'react';
import { camerasService } from '../../../services/organizationsService';

/**
 * Live status of all cameras of an organization: one request per interval regardless of
 * how many cameras there are, paused while the tab is hidden. State only changes when a
 * camera's status actually changed, so table rows don't re-render on every poll.
 *
 * @returns {{ statuses: Object<string, Object>, refresh: Function, error: any, now: number }}
 */
export default function useCameraStatus(organizationId, { intervalMs = 10000, enabled = true } = {}) {
  const [statuses, setStatuses] = useState({});
  const [error, setError] = useState(null);
  const [now, setNow] = useState(() => Date.now());
  const timerRef = useRef(null);
  const abortRef = useRef(null);
  const lastJsonRef = useRef({});

  const fetchStatus = useCallback(async () => {
    if (!organizationId) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const res = await camerasService.listStatus(organizationId, { signal: controller.signal });
      const items = res?.data?.items || [];
      setStatuses((prev) => {
        let changed = Object.keys(prev).length !== items.length;
        const next = {};
        items.forEach((item) => {
          const json = JSON.stringify(item);
          if (lastJsonRef.current[item.id] === json && prev[item.id]) {
            next[item.id] = prev[item.id];
          } else {
            next[item.id] = item;
            lastJsonRef.current[item.id] = json;
            changed = true;
          }
        });
        return changed ? next : prev;
      });
      setError(null);
    } catch (e) {
      if (e?.name !== 'CanceledError' && e?.code !== 'ERR_CANCELED') setError(e);
    } finally {
      setNow(Date.now());
    }
  }, [organizationId]);

  useEffect(() => {
    if (!enabled || !organizationId) return undefined;
    let stopped = false;

    const loop = async () => {
      if (stopped) return;
      if (!document.hidden) await fetchStatus();
      if (!stopped) timerRef.current = setTimeout(loop, intervalMs);
    };
    const onVisible = () => {
      if (!document.hidden) {
        clearTimeout(timerRef.current);
        loop();
      }
    };

    loop();
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      stopped = true;
      clearTimeout(timerRef.current);
      abortRef.current?.abort();
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [enabled, organizationId, intervalMs, fetchStatus]);

  // Keeps "x s ago" labels moving between polls without refetching
  useEffect(() => {
    const id = setInterval(() => !document.hidden && setNow(Date.now()), 5000);
    return () => clearInterval(id);
  }, []);

  return { statuses, refresh: fetchStatus, error, now };
}
