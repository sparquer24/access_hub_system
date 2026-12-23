import React, { useState, useEffect, useCallback } from 'react';
import { Modal, Image, Popconfirm, Button, Spin } from 'antd';
import moment from 'moment';
import { Camera as CameraIcon, LogIn, LogOut, Trash2, ImageOff } from 'lucide-react';
import { attendanceService } from '../../../services/organizationsService';
import { useToast } from '../../../contexts/ToastContext';
import SnapshotImage from '../../common/SnapshotImage';

const EVENT_STYLE = {
    CHECK_IN: { label: 'Check in', icon: LogIn, className: 'bg-green-50 text-green-700 border-green-100' },
    CHECK_OUT: { label: 'Check out', icon: LogOut, className: 'bg-brand-50 text-brand-700 border-brand-100' },
};

const formatTime = (value) => (value ? moment(value).format('HH:mm:ss') : '—');

// The event that set a log time: the one at that time, else the nearest of that type
const eventFor = (events, type, time) => {
    const ofType = events.filter((e) => e.event_type === type);
    if (!ofType.length) return null;
    if (!time) return type === 'CHECK_IN' ? ofType[0] : ofType[ofType.length - 1];
    const target = moment(time).valueOf();
    return ofType.reduce((best, e) => (
        Math.abs(moment(e.timestamp).valueOf() - target) < Math.abs(moment(best.timestamp).valueOf() - target) ? e : best
    ));
};

const Snapshot = ({ event, label, time }) => (
    <div className="rounded-xl border border-ink-200 overflow-hidden bg-white">
        <div className="aspect-[4/5] bg-ink-50 flex items-center justify-center">
            {event?.image ? (
                <SnapshotImage src={event.image} alt={`${label} snapshot`} fit="cover" />
            ) : (
                <div className="flex flex-col items-center gap-2 text-ink-500 text-xs px-4 text-center">
                    <ImageOff className="w-6 h-6" aria-hidden="true" />
                    {event ? 'No snapshot for this capture' : `No camera capture for ${label.toLowerCase()}`}
                </div>
            )}
        </div>
        <div className="px-3 py-2 flex items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-fg-subtle">{label}</span>
            <span className="font-mono text-sm text-ink-900">{formatTime(time)}</span>
        </div>
        {event?.camera?.name && (
            <div className="px-3 pb-2 -mt-1 text-xs text-ink-500 truncate">{event.camera.name}</div>
        )}
    </div>
);

const AttendanceLogDetail = ({ record, open, onClose, onDeleted }) => {
    const { success, error: showError } = useToast();
    const [events, setEvents] = useState([]);
    const [loading, setLoading] = useState(false);
    const [deleting, setDeleting] = useState(false);

    const load = useCallback(async () => {
        if (!record?.id) return;
        setLoading(true);
        try {
            const response = await attendanceService.getEvents(record.id);
            setEvents(response.success ? response.data || [] : []);
        } catch (err) {
            setEvents([]);
            showError(err.response?.status === 403 ? "You don't have access to this log." : 'Failed to load camera captures');
        } finally {
            setLoading(false);
        }
    }, [record?.id, showError]);

    useEffect(() => {
        if (open) load();
        else setEvents([]);
    }, [open, load]);

    const deleteEvent = async (eventId) => {
        try {
            await attendanceService.deleteEvent(eventId);
            setEvents((prev) => prev.filter((e) => e.id !== eventId));
            success('Capture deleted');
        } catch (err) {
            showError(err.response?.status === 403 ? "You don't have permission to delete captures." : 'Failed to delete capture');
        }
    };

    const deleteLog = async () => {
        setDeleting(true);
        try {
            await attendanceService.delete(record.id);
            success('Attendance log deleted');
            onDeleted?.(record.id);
            onClose();
        } catch (err) {
            showError(err.response?.status === 403 ? "You don't have permission to delete logs." : 'Failed to delete attendance log');
        } finally {
            setDeleting(false);
        }
    };

    if (!record) return null;
    const employee = record.employee || {};
    const checkInEvent = eventFor(events, 'CHECK_IN', record.check_in_time);
    const checkOutEvent = eventFor(events, 'CHECK_OUT', record.check_out_time);

    return (
        <Modal
            open={open}
            onCancel={onClose}
            width={570}
            title={
                <div className="pr-8">
                    <div className="font-display text-lg font-bold text-fg">{employee.full_name || 'Attendance log'}</div>
                    <div className="text-xs font-normal text-ink-500">
                        {employee.employee_code ? `${employee.employee_code} · ` : ''}
                        {moment(record.date).format('dddd, MMM DD, YYYY')}
                    </div>
                </div>
            }
            footer={
                <div className="flex items-center justify-between">
                    <Popconfirm
                        title="Delete this attendance log?"
                        description="Its camera captures and snapshots are deleted too."
                        okText="Delete"
                        okButtonProps={{ danger: true }}
                        onConfirm={deleteLog}
                    >
                        <Button danger loading={deleting} icon={<Trash2 className="w-4 h-4" />}>Delete log</Button>
                    </Popconfirm>
                    <Button onClick={onClose}>Close</Button>
                </div>
            }
        >
            <Spin spinning={loading}>
                <div className="grid grid-cols-2 gap-4">
                    <Snapshot event={checkInEvent} label="Check in" time={record.check_in_time} />
                    <Snapshot event={checkOutEvent} label="Check out" time={record.check_out_time} />
                </div>

                <div className="mt-5">
                    <div className="flex items-center justify-between mb-2">
                        <div className="text-xs font-semibold uppercase tracking-wider text-fg-subtle">All camera captures</div>
                        {record.work_hours != null && (
                            <div className="text-xs text-ink-500" title="Time from first entry to last exit, breaks included">First in to last out {Number(record.work_hours).toFixed(2)} h</div>
                        )}
                    </div>
                    {!loading && events.length === 0 ? (
                        <p className="text-sm text-ink-500 py-3">
                            No camera captures for this log. Captures are saved from now on, each time a camera recognises this person.
                        </p>
                    ) : (
                        <ul className="divide-y divide-ink-100 rounded-xl border border-ink-200 max-h-72 overflow-y-auto">
                            {events.map((e) => {
                                const style = EVENT_STYLE[e.event_type] || EVENT_STYLE.CHECK_IN;
                                const Icon = style.icon;
                                return (
                                    <li key={e.id} className="flex items-center gap-3 px-3 py-2">
                                        <div className="w-12 h-12 rounded-lg overflow-hidden bg-ink-50 shrink-0 flex items-center justify-center">
                                            {e.image ? (
                                                <Image src={e.image} alt="Capture" width={36} height={36} style={{ objectFit: 'cover' }} />
                                            ) : (
                                                <CameraIcon className="w-4 h-4 text-ink-500" aria-hidden="true" />
                                            )}
                                        </div>
                                        <div className="min-w-0 flex-1">
                                            <div className="flex items-center gap-2">
                                                <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-xs font-medium ${style.className}`}>
                                                    <Icon className="w-3 h-3" aria-hidden="true" />{style.label}
                                                </span>
                                                <span className="font-mono text-sm text-ink-900">{formatTime(e.timestamp)}</span>
                                            </div>
                                            <div className="text-xs text-ink-500 truncate mt-0.5">
                                                {[e.camera?.name, e.location].filter(Boolean).join(' · ') || 'Unknown camera'}
                                                {e.confidence != null && ` · ${(e.confidence * 100).toFixed(0)}% match`}
                                            </div>
                                        </div>
                                        <Popconfirm
                                            title="Delete this capture?"
                                            description="The attendance times are not changed."
                                            okText="Delete"
                                            okButtonProps={{ danger: true }}
                                            onConfirm={() => deleteEvent(e.id)}
                                        >
                                            <button type="button" title="Delete capture"
                                                className="w-8 h-8 inline-flex items-center justify-center rounded-lg text-ink-500 hover:text-red-600 hover:bg-red-50">
                                                <Trash2 className="w-4 h-4" />
                                            </button>
                                        </Popconfirm>
                                    </li>
                                );
                            })}
                        </ul>
                    )}
                </div>
            </Spin>
        </Modal>
    );
};

export default AttendanceLogDetail;
