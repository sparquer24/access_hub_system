import React, { useState, useEffect, useCallback } from 'react';
import { Modal, Form, Input, Select, InputNumber, Switch } from 'antd';
import {
  locationsService,
  LOCATION_TYPES,
} from '../../../services/organizationsService';
import Loader from '../../common/Loader';
import { useToast } from '../../../contexts/ToastContext';
import { useHelpFocus } from '../../help/HelpContext';
import { HelpLink } from '../../help/HelpButton';
import { DoorOpen as LuDoorOpen, Footprints as LuFootprints, MapPin as LuMapPin, Plus as LuPlus, RefreshCw as LuRefreshCw } from 'lucide-react';
import PaginationBar from '../../common/PaginationBar';
import usePagination from '../../common/usePagination';
import useStickyTableHead from '../../common/useStickyTableHead';

const { Option } = Select;
const { TextArea } = Input;

const OrganizationLocations = ({ organizationId, organization }) => {
  const [locations, setLocations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [editingLocation, setEditingLocation] = useState(null);
  useHelpFocus('locations.editor', showModal, { editing: Boolean(editingLocation) });
  const [form] = Form.useForm();
  const { success, error: showError } = useToast();
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');
  const [filterType, setFilterType] = useState('all');
  const [headerFilter, setHeaderFilter] = useState('all');

  const fetchLocations = useCallback(async () => {
    try {
      setLoading(true);
      const response = await locationsService.list({
        organization_id: organizationId,
        per_page: 100,
      });
      setLocations(response.data?.items || []);
    } catch (error) {
      console.error('Error fetching locations:', error);
      showError(error.response?.data?.message || 'Could not load your sites and areas. Please try again.');
    } finally {
      setLoading(false);
    }
  }, [organizationId, showError]);

  useEffect(() => {
    fetchLocations();
  }, [fetchLocations]);

  const handleCreateLocation = () => {
    setEditingLocation(null);
    form.resetFields();
    form.setFieldsValue({
      location_type: LOCATION_TYPES.BOTH,
    });
    setShowModal(true);
  };

  const handleEditLocation = (location) => {
    setEditingLocation(location);
    form.setFieldsValue(location);
    setShowModal(true);
  };

  const handleDeleteLocation = async (locationId, locationName) => {
    if (!window.confirm(`Are you sure you want to delete location "${locationName}"?`)) {
      return;
    }

    try {
      await locationsService.delete(locationId, false);
      success('Removed');
      fetchLocations();
    } catch (error) {
      console.error('Error deleting location:', error);
      showError(error.response?.data?.message || 'Could not remove this. Please try again.');
    }
  };

  const handleToggleStatus = async (location) => {
    try {
      await locationsService.update(location.id, {
        is_active: !location.is_active,
      });
      await locationsService.update(location.id, {
        is_active: !location.is_active,
      });
      success(`Switched ${location.is_active ? 'off' : 'on'}`);
      fetchLocations();
    } catch (error) {
      console.error('Error updating location status:', error);
      showError(error.response?.data?.message || 'Could not change this. Please try again.');
    }
  };

  const handleSubmit = async (values) => {
    try {
      const payload = {
        ...values,
        organization_id: organizationId,
      };

      if (editingLocation) {
        await locationsService.update(editingLocation.id, payload);
        success('Changes saved');
      } else {
        await locationsService.create(payload);
        success('Added');
      }

      setShowModal(false);
      form.resetFields();
      fetchLocations();
    } catch (error) {
      console.error('Error saving location:', error);
      showError(error.response?.data?.message || 'Could not save. Please check the details and try again.');
    }
  };

  const filteredLocations = locations.filter((loc) => {
    const matchesSearch = loc.name?.toLowerCase().includes(searchTerm.toLowerCase());
    const matchesStatus =
      filterStatus === 'all' ||
      (filterStatus === 'active' && loc.is_active) ||
      (filterStatus === 'inactive' && !loc.is_active);
    const matchesType = filterType === 'all' || loc.location_type === filterType;
    return matchesSearch && matchesStatus && matchesType;
  });

  const { page, setPage, pageSize, setPageSize, total: locationTotal, offset, pageItems: pagedLocations } = usePagination(filteredLocations, {
    initialPageSize: 25,
    resetKey: `${searchTerm}|${filterStatus}|${filterType}`,
  });
  const tableWrap = useStickyTableHead();

  const handleHeaderFilterChange = (value) => {
    setHeaderFilter(value);

    switch (value) {
      case 'active':
        setFilterStatus('active');
        setFilterType('all');
        break;
      case 'inactive':
        setFilterStatus('inactive');
        setFilterType('all');
        break;
      case 'entry':
        setFilterStatus('all');
        setFilterType(LOCATION_TYPES.ENTRY);
        break;
      case 'exit':
        setFilterStatus('all');
        setFilterType(LOCATION_TYPES.EXIT);
        break;
      case 'both':
        setFilterStatus('all');
        setFilterType(LOCATION_TYPES.BOTH);
        break;
      case 'all_types':
      case 'all':
      default:
        setFilterStatus('all');
        setFilterType('all');
        break;
    }
  };

  const getLocationTypeIcon = (type) => {
    const icons = {
      [LOCATION_TYPES.ENTRY]: <LuDoorOpen className="ah-icon" aria-hidden="true" />,
      [LOCATION_TYPES.EXIT]: <LuFootprints className="ah-icon" aria-hidden="true" />,
      [LOCATION_TYPES.BOTH]: <LuRefreshCw className="ah-icon" aria-hidden="true" />,
    };
    return icons[type] || <LuMapPin className="ah-icon" aria-hidden="true" />;
  };

  const getLocationTypeBadge = (type) => {
    const config = {
      [LOCATION_TYPES.ENTRY]: { bg: 'bg-green-100', text: 'text-green-700', label: 'Entry' },
      [LOCATION_TYPES.EXIT]: { bg: 'bg-orange-100', text: 'text-orange-700', label: 'Exit' },
      [LOCATION_TYPES.BOTH]: { bg: 'bg-ink-100', text: 'text-ink-700', label: 'Entry & exit' },
    };
    const typeConfig = config[type] || config[LOCATION_TYPES.BOTH];
    return (
      <span className={`px-3 py-1 rounded-full text-xs font-semibold ${typeConfig.bg} ${typeConfig.text}`}>
        {typeConfig.label}
      </span>
    );
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader size="large" />
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Header */}
      <div className="ah-card overflow-visible relative">
        <div className="px-4 py-3.5 sm:px-5 sm:py-4 flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between relative z-30">
          <div className="min-w-0">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 ring-1 ring-inset ring-brand-100">
                <svg className="w-[1.2857rem] h-[1.2857rem] text-brand-700" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 7V3m8 4V3m-9 8h10m-13 9h16a2 2 0 002-2V7a2 2 0 00-2-2H4a2 2 0 00-2 2v11a2 2 0 002 2z" />
                </svg>
              </span>
              <h2 className="font-display text-lg sm:text-xl font-bold tracking-tight text-fg">
                Sites &amp; Areas
              </h2>
            </div>
            <p className="mt-1 text-xs sm:text-sm text-ink-600">
              The gates, floors and rooms your cameras watch. Add them here first, then place cameras in them.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 xl:justify-end w-full xl:w-auto">
            <div className="relative w-full sm:w-64 md:w-72">
              <svg className="w-4 h-4 text-ink-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-4.35-4.35M16 10.5A5.5 5.5 0 115 10.5a5.5 5.5 0 0111 0z" />
              </svg>
              <input
                type="text"
                placeholder="Search by name..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="ah-input h-10 pl-9 pr-3"
              />
            </div>

            <div className="relative min-w-[12.8571rem]">
              <svg className="w-4 h-4 text-ink-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 4h18M6 10h12M10 16h4" />
              </svg>
              <Select
                value={headerFilter}
                onChange={handleHeaderFilterChange}
                className="camera-filter-ant-select w-[13.5714rem]"
                dropdownClassName="camera-filter-ant-dropdown"
                suffixIcon={(
                  <svg className="w-4 h-4 text-ink-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                  </svg>
                )}
                options={[
                  { value: 'all', label: 'All' },
                  { value: 'active', label: 'Active' },
                  { value: 'inactive', label: 'Inactive' },
                  { value: 'all_types', label: 'All Types' },
                  { value: 'entry', label: 'Entry points' },
                  { value: 'exit', label: 'Exit points' },
                  { value: 'both', label: 'Entry & exit' },
                ]}
              />
            </div>

            <button
              onClick={handleCreateLocation}
              data-help-target="locations.add"
              className="px-4 py-2.5 text-sm rounded-lg font-semibold transition-all duration-200 ease-out border bg-brand-600 text-white border-brand-600 hover:bg-brand-700 hover:border-brand-700 hover:shadow-lg hover:-translate-y-0.5"
            >
              <span className="inline-flex items-center gap-2">
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
                </svg>
                Add Location
              </span>
            </button>
          </div>
        </div>
      </div>

      {/* Locations Table */}
      {filteredLocations.length === 0 ? (
        <div className="ah-card text-center py-14 px-6">
          <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center text-2xl"><LuMapPin className="ah-icon" aria-hidden="true" /></div>
          <h3 className="text-base font-semibold text-fg mb-1">No sites or areas found</h3>
          <p className="text-sm text-fg-muted mb-5">
            {searchTerm || filterStatus !== 'all' || filterType !== 'all'
              ? 'Try adjusting your search or filters'
              : 'Get started by adding your first location'}
          </p>
          {!searchTerm && filterStatus === 'all' && filterType === 'all' && (
            <button
              onClick={handleCreateLocation}
              className="px-6 py-3 bg-brand-600 text-white font-semibold rounded-lg hover:shadow-lg transition-all"
            >
              <LuPlus className="ah-icon" aria-hidden="true" /> Add Location
            </button>
          )}
        </div>
      ) : (
        <div className="ah-card">
          <div ref={tableWrap.ref} className={tableWrap.className}>
            <table className="min-w-full">
              <thead className="bg-surface-muted border-b border-line sticky top-0 z-10">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">#</th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">Name</th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">Type</th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">Building</th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">Floor</th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">Area</th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">Cameras</th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">Status</th>
                  <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100">
                {pagedLocations.map((location, idx) => (
                  <tr key={location.id} className="hover:bg-ink-50/70 transition-colors">
                    <td className="px-4 py-3 text-ink-700 font-semibold">{offset + idx + 1}</td>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-ink-900">{location.name}</div>
                      {location.description && (
                        <div className="text-sm text-ink-600 truncate max-w-xs">{location.description}</div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <span>{getLocationTypeIcon(location.location_type)}</span>
                        {getLocationTypeBadge(location.location_type)}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-ink-700 font-medium">{location.building || '-'}</td>
                    <td className="px-4 py-3 text-ink-700 font-medium">{location.floor || '-'}</td>
                    <td className="px-4 py-3 text-ink-700 font-medium">{location.area || '-'}</td>
                    <td className="px-4 py-3 text-brand-600 font-semibold">{location.camera_count || 0}</td>
                    <td className="px-4 py-3">
                      <button
                        onClick={() => handleToggleStatus(location)}
                        className={`px-3 py-1.5 rounded-lg text-sm font-semibold cursor-pointer transition-all ${location.is_active
                            ? 'bg-green-100 text-green-700 hover:bg-green-200'
                            : 'bg-orange-100 text-orange-700 hover:bg-orange-200'
                          }`}
                      >
                        {location.is_active ? 'Enabled' : '⊘ Disabled'}
                      </button>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex gap-2">
                        <button
                          onClick={() => handleEditLocation(location)}
                          aria-label="Edit location"
                          title="Edit"
                          className="w-8 h-8 inline-flex items-center justify-center rounded-lg text-fg-subtle hover:text-brand-600 hover:bg-brand-50 transition-colors"
                        >
                          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                          </svg>
                        </button>
                        <button
                          onClick={() => handleDeleteLocation(location.id, location.name)}
                          aria-label="Delete location"
                          title="Delete"
                          className="w-8 h-8 inline-flex items-center justify-center rounded-lg text-fg-subtle hover:text-red-600 hover:bg-red-50 transition-colors"
                        >
                          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6M9 7V4a1 1 0 011-1h4a1 1 0 011 1v3m-7 0h8" />
                          </svg>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <PaginationBar page={page} pageSize={pageSize} total={locationTotal} onPageChange={setPage} onPageSizeChange={setPageSize} itemLabel="sites & areas" />
        </div>
      )}

      {/* Create/Edit Modal */}
      <Modal
        title={
          <div className="flex items-center gap-2 text-xl font-bold text-ink-900">
            {editingLocation ? 'Edit Site or Area' : 'Add a Site or Area'}
            <HelpLink />
          </div>
        }
        open={showModal}
        onCancel={() => {
          setShowModal(false);
          form.resetFields();
        }}
        footer={null}
        width={600}
      >
        <Form form={form} layout="vertical" onFinish={handleSubmit} className="mt-6">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Form.Item
              name="name"
              label="Name"
              rules={[{ required: true, message: 'Please enter a name' }]}
            >
              <Input placeholder="Main Gate" />
            </Form.Item>

            <Form.Item
              name="location_type"
              label="What is it used for?"
              rules={[{ required: true, message: 'Please choose one' }]}
            >
              <Select placeholder="Choose one">
                <Option value={LOCATION_TYPES.ENTRY}><LuDoorOpen className="ah-icon" aria-hidden="true" /> Entry point (people come in)</Option>
                <Option value={LOCATION_TYPES.EXIT}><LuFootprints className="ah-icon" aria-hidden="true" /> Exit point (people leave)</Option>
                <Option value={LOCATION_TYPES.BOTH}><LuRefreshCw className="ah-icon" aria-hidden="true" /> Both entry and exit</Option>
              </Select>
            </Form.Item>

            <Form.Item name="building" label="Building">
              <Input placeholder="Building A" />
            </Form.Item>

            <Form.Item name="floor" label="Floor">
              <Input placeholder="Ground Floor" />
            </Form.Item>

            <Form.Item name="area" label="Area or zone">
              <Input placeholder="Reception" />
            </Form.Item>

            <Form.Item name="description" label="Notes (optional)" className="md:col-span-2">
              <TextArea rows={3} placeholder="Anything helpful, for example: next to the reception desk" />
            </Form.Item>

            <details className="md:col-span-2 rounded-lg border border-ink-200 px-4 py-2">
              <summary className="cursor-pointer text-sm font-medium text-fg-muted hover:text-fg">Map position (optional)</summary>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
            <Form.Item name="latitude" label="Latitude">
              <InputNumber className="w-full" placeholder="12.9716" step={0.000001} />
            </Form.Item>

            <Form.Item name="longitude" label="Longitude">
              <InputNumber className="w-full" placeholder="77.5946" step={0.000001} />
            </Form.Item>
              </div>
            </details>

            {editingLocation && (
              <Form.Item name="is_active" label="Switched on" valuePropName="checked" className="md:col-span-2">
                <Switch />
              </Form.Item>
            )}
          </div>

          <div className="flex justify-end gap-3 mt-6 pt-6 border-t">
            <button
              type="button"
              onClick={() => {
                setShowModal(false);
                form.resetFields();
              }}
              className="px-6 py-2 bg-brand-100 text-ink-700 rounded-lg hover:bg-ink-200 transition-all font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-6 py-2 bg-brand-600 text-white rounded-lg hover:shadow-lg transition-all font-semibold"
            >
              {editingLocation ? 'Save Changes' : 'Add'}
            </button>
          </div>
        </Form>
      </Modal>
    </div>
  );
};

export default OrganizationLocations;
