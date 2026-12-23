/**
 * Gate workstation for the `security` role: record vehicles (LPR register,
 * gate passes, block/allow-list checks) and handle visitors at reception.
 * Reuses the organization's LPR and visitor tabs; the backend limits what a
 * guard can change (no list removals, no employee data).
 */
import React, { useEffect, useState } from 'react';
import { Car, UserPlus, ShieldAlert, Users } from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { organizationsService } from '../services/organizationsService';
import DashboardHeader from '../components/common/dashboard/DashboardHeader';
import OrganizationLPR from '../components/organizations/tabs/OrganizationLPR';
import OrganizationVisitors from '../components/organizations/tabs/OrganizationVisitors';
import OnSiteRoster from '../components/organizations/tabs/OnSiteRoster';
import { Skeleton } from '../components/ui';
import { getOrgModules, hasPeopleModule } from '../utils/modules';
import { useHelpPage } from '../components/help/HelpContext';

// Each tab needs one of the organization's modules
const TABS = [
  { id: 'onsite', label: 'Who Is On Site', icon: Users, allowed: (m) => hasPeopleModule(m) || m.lpr_integration },
  { id: 'vehicles', label: 'Vehicles', icon: Car, allowed: (m) => m.lpr_integration },
  { id: 'visitors', label: 'Visitors', icon: UserPlus, allowed: (m) => m.visitor_management },
];

const SecurityGate = () => {
  const { user } = useAuth();
  const { error: showError } = useToast();
  const [organization, setOrganization] = useState(null);
  const [tab, setTab] = useState('vehicles');
  const [lprTab, setLprTab] = useState('manualEntry');
  const [visitorTab, setVisitorTab] = useState('activeVisitors');
  const orgId = user?.organization_id;
  const modules = organization ? getOrgModules(organization) : null;
  const tabs = modules ? TABS.filter((t) => t.allowed(modules)) : TABS;
  // The preferred tab may belong to a module this site doesn't use
  const activeTab = tabs.some((t) => t.id === tab) ? tab : (tabs[0]?.id || null);

  // Help follows the gate tab and the vehicle / visitor sub-tab
  useHelpPage({
    topic: 'security.gate',
    section: activeTab || undefined,
    subsection: activeTab === 'vehicles' ? lprTab : activeTab === 'visitors' ? visitorTab : undefined,
    goSection: (id) => setTab(id),
    goSubsection: (id) => (activeTab === 'vehicles' ? setLprTab(id) : setVisitorTab(id)),
  });

  useEffect(() => {
    if (!orgId) return;
    organizationsService.getById(orgId)
      .then((res) => setOrganization(res.data?.data || res.data))
      .catch((err) => showError(err.response?.data?.message || 'Could not load your site'));
  }, [orgId, showError]);

  return (
    <div className="min-h-full bg-canvas">
      <DashboardHeader
        title="Gate"
        subtitle={organization ? `${organization.name} · vehicles and visitors` : 'Vehicles and visitors'}
        user={user}
      />
      <div className="w-full px-4 sm:px-6 lg:px-8 py-6 space-y-5">
        {!orgId ? (
          <div className="ah-card p-8 flex items-center gap-3 text-fg-muted">
            <ShieldAlert className="w-5 h-5 text-brand-600" />
            Your account is not linked to a site. Ask your administrator.
          </div>
        ) : (
          <>
            <div className="ah-segmented" role="tablist" aria-label="Gate">
              {tabs.map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === id}
                  onClick={() => setTab(id)}
                  className={`ah-segment ${activeTab === id ? 'ah-segment-active' : 'ah-segment-idle'}`}
                >
                  <Icon className="w-4 h-4" /> {label}
                </button>
              ))}
            </div>
            {!organization ? (
              <div className="ah-card p-6 space-y-3"><Skeleton className="h-8 w-1/3" /><Skeleton className="h-40" /></div>
            ) : !activeTab ? (
              <div className="ah-card p-8 text-fg-muted">
                No gate module (visitors, vehicles or on-site roster) is enabled for this site.
              </div>
            ) : activeTab === 'onsite' ? (
              <OnSiteRoster organizationId={orgId} />
            ) : activeTab === 'vehicles' ? (
              <OrganizationLPR organization={organization} activeSubTab={lprTab} onSubTabChange={setLprTab} />
            ) : (
              <OrganizationVisitors
                organizationId={orgId}
                organization={organization}
                activeSubTab={visitorTab}
                onSubTabChange={setVisitorTab}
              />
            )}
          </>
        )}
      </div>
    </div>
  );
};

export default SecurityGate;
