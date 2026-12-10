import React from 'react';
import { useAuth } from '../../contexts/AuthContext';
import { getThemeClasses } from '../../utils/roleBasedTheme';
import PageHeader from '../ui/PageHeader';
import { Building2 as LuBuilding2, Construction as LuConstruction } from 'lucide-react';

const OrgAdminDepartments = () => {
  const { user } = useAuth();
  const themeClasses = getThemeClasses(user);

  return (
    <div className={`min-h-screen ${themeClasses.page}`}>
      <PageHeader icon={LuBuilding2} title="Departments" themeClasses={themeClasses} />

      {/* Main Content */}
      <div className="w-full px-4 sm:px-6 lg:px-8 py-12">
        <div className="bg-yellow-50 border-2 border-yellow-200 rounded-2xl p-8">
          <h3 className="text-2xl font-bold text-yellow-900 mb-3"><LuConstruction className="ah-icon" aria-hidden="true" /> Under Development</h3>
          <p className="text-lg text-yellow-800">
            Department management features are coming soon! This will include:
          </p>
          <ul className="list-disc list-inside mt-4 text-yellow-800 space-y-2">
            <li>Create and manage departments</li>
            <li>Assign employees to departments</li>
            <li>Set department heads and managers</li>
            <li>Department-specific settings and permissions</li>
          </ul>
        </div>
      </div>
    </div>
  );
};

export default OrgAdminDepartments;
