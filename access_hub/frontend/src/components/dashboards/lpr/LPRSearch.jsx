import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Search, ArrowLeft, ShieldAlert, Crown, ChevronLeft, ChevronRight, FileSearch } from 'lucide-react';
import DashboardHeader from '../../common/dashboard/DashboardHeader';
import { Button, EmptyState } from '../../ui';
import { useToast } from '../../../contexts/ToastContext';
import { lprService } from '../../../services/lprService';
import {
  useLprContext, StatusBadge, Plate, NoOrganization, formatTime, formatDuration, normalizePlate,
} from './lprShared';

const PER_PAGE = 20;

const LPRSearch = () => {
  const navigate = useNavigate();
  const { user, orgId } = useLprContext();
  const { error: showError } = useToast();

  const [query, setQuery] = useState({ plate: '', date: '' });
  const [applied, setApplied] = useState({ plate: '', date: '' });
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState([]);
  const [pages, setPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [lists, setLists] = useState({ hotlist: [], whitelist: [] });

  // Block/allow lists are small; load once to flag the searched plate.
  useEffect(() => {
    if (!orgId) return;
    Promise.all([lprService.getHotlist(orgId), lprService.getWhitelist(orgId)])
      .then(([h, w]) => setLists({ hotlist: h.data?.data || [], whitelist: w.data?.data || [] }))
      .catch(() => {});
  }, [orgId]);

  const load = useCallback(async () => {
    if (!orgId) return;
    setLoading(true);
    try {
      const res = await lprService.getLogs(orgId, {
        search: applied.plate || undefined,
        date: applied.date || undefined,
        page,
        per_page: PER_PAGE,
      });
      setRows(res.data?.data || []);
      setPages(res.data?.pagination?.pages || 1);
      setTotal(res.data?.pagination?.total || 0);
    } catch (err) {
      showError(err.response?.data?.message || 'Search failed');
    } finally {
      setLoading(false);
    }
  }, [orgId, applied, page, showError]);

  useEffect(() => { load(); }, [load]);

  const submit = (e) => {
    e.preventDefault();
    setPage(1);
    setApplied({ ...query });
  };

  const searched = normalizePlate(applied.plate);
  const onHotlist = searched && lists.hotlist.find((x) => normalizePlate(x.vehicle_number) === searched);
  const onWhitelist = searched && lists.whitelist.find((x) => normalizePlate(x.vehicle_number) === searched);

  return (
    <div className="min-h-full bg-canvas">
      <DashboardHeader title="Search plates" subtitle="Find any vehicle in the gate register" user={user} />

      <div className="w-full px-4 sm:px-6 lg:px-8 py-6 space-y-5">
        <button type="button" onClick={() => navigate('/org-admin/lpr/dashboard')} className="flex w-fit items-center gap-1.5 text-sm font-semibold text-fg-muted hover:text-fg">
          <ArrowLeft className="w-4 h-4" /> Vehicle access
        </button>

        {!orgId ? <NoOrganization /> : (
          <>
            <form onSubmit={submit} className="ah-card p-4 sm:p-5 flex flex-col sm:flex-row gap-3 sm:items-end">
              <div className="flex-1">
                <label htmlFor="plate" className="ah-label">Number plate</label>
                <input
                  id="plate"
                  className="ah-input font-mono uppercase placeholder:normal-case placeholder:font-sans"
                  placeholder="e.g. KA 01 AB 1234 — partial plates work too"
                  value={query.plate}
                  onChange={(e) => setQuery((q) => ({ ...q, plate: e.target.value }))}
                />
              </div>
              <div className="sm:w-48">
                <label htmlFor="date" className="ah-label">Date</label>
                <input id="date" type="date" className="ah-input" value={query.date} onChange={(e) => setQuery((q) => ({ ...q, date: e.target.value }))} />
              </div>
              <Button type="submit" icon={Search} iconPosition="left">Search</Button>
            </form>

            {onHotlist && (
              <div role="alert" className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
                <ShieldAlert className="w-5 h-5 shrink-0 text-red-600" />
                <span><span className="font-bold">{onHotlist.vehicle_number}</span> is on the block list ({onHotlist.severity}): {onHotlist.reason}</span>
              </div>
            )}
            {onWhitelist && (
              <div className="flex items-start gap-3 rounded-xl border border-iris-200 bg-iris-50 px-4 py-3 text-sm text-iris-800">
                <Crown className="w-5 h-5 shrink-0 text-iris-600" />
                <span><span className="font-bold">{onWhitelist.vehicle_number}</span> is on the allow list — {onWhitelist.owner_name}{onWhitelist.designation ? `, ${onWhitelist.designation}` : ''}</span>
              </div>
            )}

            <section className="ah-card overflow-hidden">
              <div className="ah-card-header">
                <h2 className="ah-section-title"><FileSearch /> Register</h2>
                <span className="text-xs text-fg-subtle">{total} {total === 1 ? 'entry' : 'entries'}</span>
              </div>

              {loading ? (
                <div className="p-5 space-y-3">{[0, 1, 2, 3].map((i) => <div key={i} className="ah-skeleton h-10" />)}</div>
              ) : rows.length === 0 ? (
                <EmptyState icon={FileSearch} title="No matching vehicles" description="Try part of the plate, or clear the date filter." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-xs uppercase tracking-wide text-fg-subtle border-b border-line">
                        <th className="px-5 py-3 font-semibold">Plate</th>
                        <th className="px-5 py-3 font-semibold">Gate</th>
                        <th className="px-5 py-3 font-semibold">Entry</th>
                        <th className="px-5 py-3 font-semibold">Exit</th>
                        <th className="px-5 py-3 font-semibold">Time on site</th>
                        <th className="px-5 py-3 font-semibold">Driver</th>
                        <th className="px-5 py-3 font-semibold">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {rows.map((log) => (
                        <tr key={log.id} className="hover:bg-surface-muted/60">
                          <td className="px-5 py-3 whitespace-nowrap"><Plate value={log.vehicle_number} /></td>
                          <td className="px-5 py-3 text-fg-muted">{log.gate_name || '—'}</td>
                          <td className="px-5 py-3 whitespace-nowrap text-fg-muted">{formatTime(log.timestamp)}</td>
                          <td className="px-5 py-3 whitespace-nowrap text-fg-muted">{log.exit_time ? formatTime(log.exit_time) : 'On site'}</td>
                          <td className="px-5 py-3 whitespace-nowrap text-fg-muted">{formatDuration(log.duration_minutes)}</td>
                          <td className="px-5 py-3 text-fg-muted">{log.driver_name || '—'}</td>
                          <td className="px-5 py-3"><StatusBadge log={log} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {pages > 1 && (
                <div className="flex items-center justify-between px-5 py-3 border-t border-line text-sm">
                  <span className="text-fg-subtle">Page {page} of {pages}</span>
                  <div className="flex gap-2">
                    <Button size="sm" variant="secondary" icon={ChevronLeft} iconPosition="left" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                    <Button size="sm" variant="secondary" icon={ChevronRight} disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</Button>
                  </div>
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </div>
  );
};

export default LPRSearch;
