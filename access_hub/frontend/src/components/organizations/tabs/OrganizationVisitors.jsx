import React, { useState } from 'react';
import PropTypes from 'prop-types';
import VisitorEntryForm from './VisitorEntryForm';
import VisitorLogsList from './VisitorLogsList';
import VisitorOverview from './VisitorOverview';
import VisitorPreRegistration from './VisitorPreRegistration';
import VisitorDirectoryList from './VisitorDirectoryList';
import VisitorEditModal from './VisitorEditModal';
import { Users, UserRound, BarChart3, UserCheck, RefreshCw, MapPin, QrCode } from 'lucide-react';
import { getOrgModules } from '../../../utils/modules';

// Ids are URL segments (kept for old links); labels say what you can do there
const VISITOR_TABS = [
  { id: 'activeVisitors', label: 'Inside Now', hint: 'Visitors who are currently on site', icon: Users },
  { id: 'visitors', label: 'Visitors List', hint: 'All visitors, face status, and editing', icon: UserRound },
  { id: 'checkin', label: 'Check In a Visitor', hint: 'Register a guest who has just arrived', icon: UserCheck },
  { id: 'preRegistration', label: 'Expected Visitors', hint: 'Invite guests ahead of time and send them a pass', icon: QrCode },
  { id: 'floorLogs', label: 'Visit History', hint: 'Every visit, past and present', icon: MapPin },
  { id: 'overview', label: 'Summary', hint: 'Visitor numbers and trends', icon: BarChart3 },
];

const OrganizationVisitors = ({
  organizationId,
  organization,
  activeSubTab = 'activeVisitors',
  onSubTabChange,
  onOpenEntryLog
}) => {
  const [internalActiveSubTab, setInternalActiveSubTab] = useState('activeVisitors');
  const [refreshTrigger, setRefreshTrigger] = useState(0);
  const [editingVisitor, setEditingVisitor] = useState(null);
  const modules = getOrgModules(organization);

  const visitorTabs = ['activeVisitors', 'visitors', 'preRegistration', 'floorLogs', 'overview', 'checkin'];
  const selectedSubTab = visitorTabs.includes(activeSubTab) ? activeSubTab : internalActiveSubTab;

  const setActiveSubTab = (subTabId) => {
    if (typeof onSubTabChange === 'function') {
      onSubTabChange(subTabId);
      return;
    }

    setInternalActiveSubTab(subTabId);
  };

  const handleVisitorCreated = () => {
    setRefreshTrigger(prev => prev + 1);
    setActiveSubTab('floorLogs');
  };

  return (
    <div className="space-y-3 flex-1">
      {/* Header */}
      <div className="ah-card overflow-visible relative">
        <div className="px-4 py-3.5 sm:px-5 sm:py-4 flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between relative z-30">
          <div className="min-w-0">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 ring-1 ring-inset ring-brand-100">
                <Users className="w-[1.2857rem] h-[1.2857rem] text-brand-700" />
              </span>
              <h2 className="font-display text-lg sm:text-xl font-bold tracking-tight text-fg">
                Visitors
              </h2>
            </div>
            <p className="mt-1 text-xs sm:text-sm text-ink-600">
              Check guests in when they arrive, invite them in advance, and see who is inside right now.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 xl:justify-end w-full xl:w-auto">
            {/* Refresh button for overview */}
            {selectedSubTab === 'overview' && (
              <button
                onClick={() => setRefreshTrigger(prev => prev + 1)}
                className="h-10 w-10 inline-flex items-center justify-center text-ink-500 hover:text-brand-600 hover:bg-ink-100 rounded-lg transition-colors border border-ink-200 bg-white shadow-sm"
                title="Refresh the numbers"
                type="button"
              >
                <RefreshCw className="w-4 h-4" />
              </button>
            )}

            {/* Sub-tabs: named after what you want to do */}
            <div className="ah-segmented overflow-x-auto no-scrollbar max-w-full" role="tablist" aria-label="Visitors">
              {VISITOR_TABS.map(({ id, label, hint, icon: Icon }) => (
                <button
                  key={id}
                  onClick={() => setActiveSubTab(id)}
                  role="tab"
                  aria-selected={selectedSubTab === id}
                  title={hint}
                  className={`ah-segment ${selectedSubTab === id ? 'ah-segment-active' : 'ah-segment-idle'}`}
                  type="button"
                >
                  <Icon className="w-4 h-4" /> {label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Content */}
      <div>
        {(selectedSubTab === 'activeVisitors' || selectedSubTab === 'floorLogs') && (
          <VisitorLogsList
            organizationId={organizationId}
            refreshTrigger={refreshTrigger}
            selectedTabKey={selectedSubTab === 'activeVisitors' ? 'active' : 'logs'}
            showTabs={false}
            modules={modules}
            onOpenEntryLog={onOpenEntryLog}
            onEditVisitor={setEditingVisitor}
          />
        )}

        {selectedSubTab === 'visitors' && (
          <VisitorDirectoryList
            organizationId={organizationId}
            refreshTrigger={refreshTrigger}
            onEditVisitor={setEditingVisitor}
          />
        )}

        {selectedSubTab === 'overview' && (
          <VisitorOverview
            organizationId={organizationId}
            refreshTrigger={refreshTrigger}
          />
        )}

        {selectedSubTab === 'checkin' && (
          <VisitorEntryForm
            organizationId={organizationId}
            organization={organization}
            onSubmitSuccess={handleVisitorCreated}
          />
        )}

        {selectedSubTab === 'preRegistration' && (
          <VisitorPreRegistration
            organizationId={organizationId}
            organization={organization}
          />
        )}
      </div>

      <VisitorEditModal
        open={!!editingVisitor}
        organizationId={organizationId}
        visitor={editingVisitor}
        onClose={() => setEditingVisitor(null)}
        onSaved={() => setRefreshTrigger((prev) => prev + 1)}
      />
    </div>
  );
};

export default OrganizationVisitors;

OrganizationVisitors.propTypes = {
  organizationId: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  organization: PropTypes.object,
  activeSubTab: PropTypes.string,
  onSubTabChange: PropTypes.func,
  onOpenEntryLog: PropTypes.func
};
