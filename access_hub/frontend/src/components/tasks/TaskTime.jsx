import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../../services/api';

function duration(seconds) {
  const pad = (value) => String(value).padStart(2, '0');
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map(pad).join(':');
}

export function TaskTimer() {
  const [data, setData] = useState(null);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [elapsed, setElapsed] = useState(0);
  const revision = useRef(0);
  const running = data?.running;

  const load = useCallback(async (action = '', body) => {
    const current = ++revision.current;
    if (action) setBusy(true);
    try {
      const response = action
        ? await api.post(`/api/employee/tasks/${action}`, body)
        : await api.get('/api/employee/tasks');
      if (current !== revision.current) return;
      setError('');
      setData(response.data);
      if (action === 'start') setName('');
    } catch (err) {
      if (current !== revision.current) return;
      setError(err.response?.data?.message || 'Could not sync the task timer. Refresh to check its status.');
      if (action) setData(null);
    } finally {
      if (action) setBusy(false);
    }
  }, []);

  useEffect(() => {
    load();
    const refresh = () => load();
    window.addEventListener('focus', refresh);
    return () => window.removeEventListener('focus', refresh);
  }, [load]);

  useEffect(() => {
    if (!running) return undefined;
    const since = performance.now();
    const tick = () => setElapsed(running.elapsed + Math.floor((performance.now() - since) / 1000));
    tick();
    const interval = setInterval(tick, 1000);
    return () => clearInterval(interval);
  }, [running]);

  return (
    <section className="mb-4 rounded-xl border border-line bg-surface p-4">
      <h2 className="font-semibold text-ink-900">Task timer</h2>
      {error && <p role="alert" className="text-sm text-red-600">{error} <button className="underline" onClick={() => load()}>Refresh</button></p>}
      {data && (running ? (
        <div className="mt-3 flex items-center gap-3">
          <span className="flex-1 break-words min-w-0">{running.task}</span>
          <time className="font-mono">{duration(elapsed)}</time>
          <button className="ah-btn bg-red-600 text-white" disabled={busy} onClick={() => load('stop', { id: running.id })}>Stop</button>
        </div>
      ) : (
        <form className="mt-3 flex gap-2" onSubmit={(event) => {
          event.preventDefault();
          if (!busy && name.trim()) load('start', { task: name.trim() });
        }}>
          <input aria-label="Task name" placeholder="What are you working on?" className="min-w-0 flex-1 rounded-lg border border-line bg-surface px-3"
            value={name} maxLength={160} onChange={(event) => setName(event.target.value)} />
          <button className="ah-btn ah-btn-primary" disabled={busy || !name.trim()}>Start timer</button>
        </form>
      ))}
      {data?.recent.length > 0 && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer">Recent sessions</summary>
          {data.recent.map((row) => (
            <div key={row.id} className="flex gap-3 border-t border-line py-2">
              <button className="flex-1 min-w-0 break-words text-left" disabled={busy || !!running}
                onClick={() => setName(row.task)}>{row.task}</button>
              <span>{new Date(row.started_at).toLocaleString()}</span>
              <span className="font-mono">{duration(row.seconds)}</span>
            </div>
          ))}
        </details>
      )}
    </section>
  );
}

export function TaskReport({ period }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let current = true;
    setError(false);
    api.get('/api/v2/manager/reports/tasks', { params: { period } })
      .then((response) => { if (current) setData(response.data); })
      .catch(() => { if (current) setError(true); });
    return () => { current = false; };
  }, [period, refresh]);

  return (
    <section className="rounded-xl border border-line bg-surface p-5">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">Logged task time</h2>
        <button className="ah-btn" onClick={() => setRefresh(refresh + 1)}>Refresh</button>
      </div>
      {error ? <p role="alert">Could not load task time. Please try again.</p> : !data ? <p>Loading…</p> : (
        <>
          <p className="text-2xl font-mono">{duration(data.seconds)}</p>
          <p className="text-sm text-ink-600">{data.start_date} – {data.end_date} ({data.timezone}). Running timers count once stopped.</p>
          {!data.rows.length ? <p className="mt-4">No task sessions in this period.</p> : (
            <div className="overflow-x-auto">
              <table className="mt-4 w-full text-left text-sm">
                <thead><tr><th>Employee</th><th>Task</th><th>Stopped sessions</th><th>Time (hh:mm:ss)</th></tr></thead>
                <tbody>{data.rows.map((row) => (
                  <tr className="border-t border-line" key={JSON.stringify([row.code, row.task])}>
                    <td className="py-3">{row.employee} ({row.code})</td>
                    <td className="break-words">{row.task}{row.running && <span className="ml-2 text-green-700">Running</span>}</td>
                    <td>{row.sessions}</td><td className="font-mono">{duration(row.seconds)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
