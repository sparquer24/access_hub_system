import React from 'react';
import { useAuth } from '../../contexts/AuthContext';
import { getThemeClasses } from '../../utils/roleBasedTheme';
import PageHeader from '../ui/PageHeader';
import { ClipboardList as LuClipboardList, Construction as LuConstruction } from 'lucide-react';

const OrgAdminLeaves = () => {
  const { user } = useAuth();
  const themeClasses = getThemeClasses(user);

  return (
    <div className={`min-h-screen ${themeClasses.page}`}>
      <PageHeader
        icon={LuClipboardList}
        title="Leave Requests"
        subtitle={<>Manage leave requests for <span className="font-bold text-white">{user?.organization?.name || 'your organization'}</span></>}
        themeClasses={themeClasses}
      />

      {/* Main Content */}
      <div className="w-full px-4 sm:px-6 lg:px-8 py-12">
        <div className="bg-yellow-50 border-2 border-yellow-200 rounded-2xl p-8">
          <h3 className="text-2xl font-bold text-yellow-900 mb-3"><LuConstruction className="ah-icon" aria-hidden="true" /> Under Development</h3>
          <p className="text-lg text-yellow-800">
            Leave management features are coming soon! This will include:
          </p>
          <ul className="list-disc list-inside mt-4 text-yellow-800 space-y-2">
            <li>Approve/reject leave requests</li>
            <li>View leave balances</li>
            <li>Leave calendar and scheduling</li>
            <li>Leave policy management</li>
            <li>Automated leave notifications</li>
          </ul>
        </div>
      </div>
    </div>
  );
};

export default OrgAdminLeaves;
