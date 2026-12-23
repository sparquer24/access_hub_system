import React, { useCallback, useEffect, useState } from 'react';
import { Button, Segmented, Empty } from 'antd';
import { Check, X } from 'lucide-react';
import { useToast } from '../../../contexts/ToastContext';
import { entrancesService, CROSSING_STATUS, UNCERTAIN_REASONS } from '../../../services/entrancesService';
import StatusPill from './StatusPill';
import { seconds } from './EntrancesPanel';

const REFRESH_MS = 10000;
const apiError = (e, fallback) => e?.response?.data?.message || fallback;
const localTime = (iso) => (iso ? new Date(`${iso}Z`).toLocaleString() : '—');

/**
 * Door crossings, by default the ones that need a person's decision (the cameras
 * disagreed, very late footage, ...): record them as an entry / exit or dismiss them.
 */
const CrossingsPanel = ({ organizationId, canEdit = true, onChanged }) => {
  const { success, error: showError } = useToast();
  const [crossings, setCrossings] = useState([]);
  const [filter, setFilter] = useState('uncertain');
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await entrancesService.crossings(organizationId, {
        status: filter === 'all' ? 'pending,recorded,uncertain,dismissed,ignored' : filter, limit: 100,
      });
      setCrossings(res.data || []);
    } catch (e) { /* keep the last list */ } finally {
      setLoaded(true);
    }
  }, [organizationId, filter]);

  useEffect(() => {
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  const review = async (crossing, action, direction) => {
    try {
      await entrancesService.review(organizationId, crossing.id, { action, direction });
      success(action === 'approve' ? 'Recorded' : 'Dismissed');
      load();
      onChanged?.();
    } catch (e) {
      showError(apiError(e, 'Could not update the crossing.'));
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-ink-600">Each time someone crossed a door line. Uncertain ones wait here for you.</p>
        <Segmented size="small" value={filter} onChange={setFilter}
          options={[{ value: 'uncertain', label: 'Needs review' }, { value: 'recorded', label: 'Recorded' }, { value: 'all', label: 'All' }]} />
      </div>
      {crossings.length === 0 ? (
        <Empty className="py-6" image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={!loaded ? 'Loading…' : filter === 'uncertain' ? 'Nothing to review' : 'No crossings yet'} />
      ) : (
        <div className="overflow-x-auto rounded-xl border border-ink-200">
          <table className="w-full text-sm">
            <thead className="bg-ink-50 text-left text-xs uppercase tracking-wide text-ink-500">
              <tr>
                <th className="px-4 py-2">Crossed at</th>
                <th className="px-4 py-2">Person</th>
                <th className="px-4 py-2">Direction</th>
                <th className="px-4 py-2">Door</th>
                <th className="px-4 py-2">Seen by</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-ink-100">
              {crossings.map((c) => (
                <tr key={c.id}>
                  <td className="px-4 py-2">
                    {localTime(c.capture_time)}
                    {c.delayed && <div className="text-xs text-amber-700">delayed footage ({seconds(c.delay_seconds)})</div>}
                  </td>
                  <td className="px-4 py-2">{c.employee_name || '—'}</td>
                  <td className="px-4 py-2 font-medium">{c.direction}</td>
                  <td className="px-4 py-2">{c.entrance_name}</td>
                  <td className="px-4 py-2 text-xs">
                    {[...new Set((c.observations || []).map((o) => `${o.camera_name || 'camera'} (${o.direction})`))].join(', ')}
                  </td>
                  <td className="px-4 py-2">
                    <StatusPill status={c.status} meta={CROSSING_STATUS} />
                    {c.uncertain_reason && (
                      <div className="mt-0.5 text-xs text-ink-500">{UNCERTAIN_REASONS[c.uncertain_reason] || c.uncertain_reason}</div>
                    )}
                  </td>
                  <td className="px-4 py-2 text-right">
                    {c.status === 'uncertain' && canEdit && (
                      <div className="flex justify-end gap-1">
                        {c.attendance_record_id ? (
                          <Button size="small" icon={<Check className="h-3.5 w-3.5" />} onClick={() => review(c, 'approve')}>Confirm</Button>
                        ) : (
                          <>
                            <Button size="small" onClick={() => review(c, 'approve', 'ENTRY')}>Record entry</Button>
                            <Button size="small" onClick={() => review(c, 'approve', 'EXIT')}>Record exit</Button>
                          </>
                        )}
                        <Button size="small" icon={<X className="h-3.5 w-3.5" />} onClick={() => review(c, 'dismiss')}>Dismiss</Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

export default CrossingsPanel;
