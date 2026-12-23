import React, { useState, useEffect, useCallback } from 'react';

import { Modal, Form, Input, Select, DatePicker, TimePicker, Tag, QRCode } from 'antd';

import moment from 'moment';

import { 

  QrCode, UserPlus, Search, CheckCircle, User, 

  Printer, Copy, Check, RefreshCw, Phone, Mail

} from 'lucide-react';

import { visitorService } from '../../../services/visitorService';

import { employeesService, locationsService } from '../../../services/organizationsService';

import Loader from '../../common/Loader';

import { useToast } from '../../../contexts/ToastContext';
import { useHelpFocus } from '../../help/HelpContext';
import { HelpLink } from '../../help/HelpButton';
import PaginationBar from '../../common/PaginationBar';
import usePagination from '../../common/usePagination';
import useStickyTableHead from '../../common/useStickyTableHead';



const VISITOR_TYPES = [

  { label: 'Guest', value: 'guest' },

  { label: 'Client', value: 'client' },

  { label: 'Vendor / Supplier', value: 'vendor' },

  { label: 'Interview Candidate', value: 'candidate' },

  { label: 'Contractor', value: 'contractor' },

  { label: 'VIP Visitor', value: 'vip' },

];



const VisitorPreRegistration = ({ organizationId, organization }) => {

  const [records, setRecords] = useState([]);

  const [loading, setLoading] = useState(true);

  const [statusFilter, setStatusFilter] = useState('all'); // all | pending | checked_in

  const [searchQuery, setSearchQuery] = useState('');

  

  // Modals

  const [showRegisterModal, setShowRegisterModal] = useState(false);
  useHelpFocus('visitors.expected.editor', showRegisterModal);

  const [showPassModal, setShowPassModal] = useState(false);

  const [activePass, setActivePass] = useState(null);

  const [copiedCode, setCopiedCode] = useState(false);

  

  // Quick check-in by pass code input

  const [quickCode, setQuickCode] = useState('');

  const [quickChecking, setQuickChecking] = useState(false);



  // Form options

  const [employees, setEmployees] = useState([]);

  const [locations, setLocations] = useState([]);

  const [form] = Form.useForm();

  const { success, error: showError } = useToast();



  const fetchPreRegistered = useCallback(async () => {

    try {

      setLoading(true);

      const resp = await visitorService.listPreRegisteredVisitors(organizationId, {

        status: statusFilter,

        limit: 100,

      });

      setRecords(resp.data?.items || []);

    } catch (err) {

      console.error('Failed to load pre-registered visitors:', err);

      showError(err.response?.data?.message || 'Could not load the expected visitors. Please try again.');

    } finally {

      setLoading(false);

    }

  }, [organizationId, statusFilter, showError]);



  useEffect(() => {

    fetchPreRegistered();

  }, [fetchPreRegistered]);



  // Load employees and locations for registration dropdowns

  useEffect(() => {

    const loadDropdownData = async () => {

      try {

        const [empResp, locResp] = await Promise.all([

          employeesService.list({ organization_id: organizationId, is_active: true, per_page: 200 }).catch(() => ({ data: { items: [] } })),

          locationsService.list({ organization_id: organizationId, per_page: 100 }).catch(() => ({ data: { items: [] } })),

        ]);

        setEmployees(empResp.data?.items || empResp.data || []);

        setLocations(locResp.data?.items || locResp.data || []);

      } catch (err) {

        console.error('Failed to load dropdown data:', err);

      }

    };

    if (organizationId) {

      loadDropdownData();

    }

  }, [organizationId]);



  const openRegisterModal = () => {

    form.resetFields();

    form.setFieldsValue({

      from_date: moment(),

      visitor_type: 'guest',

      allowed_location_id: locations[0]?.id || undefined,

    });

    setShowRegisterModal(true);

  };



  const handleRegisterSubmit = async (values) => {

    try {

      const payload = {

        name: values.name,

        phone: values.phone,

        email: values.email || null,

        gender: values.gender || null,

        visitor_type: values.visitor_type || 'guest',

        purpose_of_visit: values.purpose_of_visit,

        host_employee_id: values.host_employee_id || null,

        allowed_location_id: values.allowed_location_id,

        from_date: values.from_date ? values.from_date.format('YYYY-MM-DD') : moment().format('YYYY-MM-DD'),

        expected_arrival_time: values.expected_arrival_time ? values.expected_arrival_time.format('HH:mm') : null,

      };



      const resp = await visitorService.preRegisterVisitor(organizationId, payload);

      const created = resp.data;

      success(`Visitor added to the expected list. Pass code: ${created.pass_code}`);

      setShowRegisterModal(false);

      form.resetFields();

      

      // Open pass modal to show QR code

      setActivePass(created);

      setShowPassModal(true);

      fetchPreRegistered();

    } catch (err) {

      console.error('Registration failed:', err);

      showError(err.response?.data?.message || 'Could not save this visitor. Please check the details and try again.');

    }

  };



  const handleCheckIn = async (record) => {

    try {

      const resp = await visitorService.checkInPreRegistered(organizationId, record.id || record.pass_code);

      success(resp.message || `Checked in ${record.visitor?.name || 'visitor'}! Host notified.`);

      fetchPreRegistered();

    } catch (err) {

      console.error('Check-in failed:', err);

      showError(err.response?.data?.message || 'Check-in failed');

    }

  };



  const handleQuickCheckIn = async (e) => {

    e.preventDefault();

    if (!quickCode.trim()) return;

    try {

      setQuickChecking(true);

      const code = quickCode.trim().toUpperCase();

      const resp = await visitorService.checkInPreRegistered(organizationId, code);

      success(resp.message || `Checked in pass ${code}! Host notified.`);

      setQuickCode('');

      fetchPreRegistered();

    } catch (err) {

      console.error('Quick check-in error:', err);

      showError(err.response?.data?.message || 'That pass code is not valid, or the visitor is already checked in.');

    } finally {

      setQuickChecking(false);

    }

  };



  const handleCopyCode = (code) => {

    navigator.clipboard.writeText(code);

    setCopiedCode(true);

    setTimeout(() => setCopiedCode(false), 2000);

  };



  const filteredRecords = records.filter((r) => {

    if (!searchQuery.trim()) return true;

    const q = searchQuery.toLowerCase();

    return (

      r.visitor?.name?.toLowerCase().includes(q) ||

      r.visitor?.phone?.includes(q) ||

      r.pass_code?.toLowerCase().includes(q) ||

      r.host_name?.toLowerCase().includes(q) ||

      r.purpose_of_visit?.toLowerCase().includes(q)

    );

  });
  const { page, setPage, pageSize, setPageSize, total, pageItems } = usePagination(filteredRecords, {
    initialPageSize: 25,
    resetKey: `${statusFilter}|${searchQuery}`,
  });
  const tableWrap = useStickyTableHead();





  return (

    <div className="space-y-4">

      {/* Top Action Bar */}

      <div className="flex flex-col lg:flex-row gap-3 items-stretch lg:items-center justify-between bg-white p-4 rounded-xl border border-gray-200 shadow-sm">

        {/* Quick QR / Pass Code Check-In */}

        <form onSubmit={handleQuickCheckIn} className="flex items-center gap-2 flex-1 max-w-md">

          <div className="relative flex-1">

            <QrCode className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />

            <input

              type="text"

              value={quickCode}

              onChange={(e) => setQuickCode(e.target.value)}

              placeholder="Scan the visitor's QR code, or type their pass code"

              className="w-full pl-9 pr-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500 font-mono uppercase"

            />

          </div>

          <button

            type="submit"

            disabled={quickChecking || !quickCode.trim()}

            className="px-3.5 py-2 bg-emerald-600 text-white rounded-lg text-xs font-semibold hover:bg-emerald-700 transition disabled:opacity-50 shrink-0 inline-flex items-center gap-1.5"

          >

            <CheckCircle className="w-3.5 h-3.5" />

            {quickChecking ? 'Checking...' : 'Check In'}

          </button>

        </form>



        <div className="flex items-center gap-2 shrink-0">

          <button

            type="button"

            onClick={openRegisterModal}

            data-help-target="visitors.expected.add"

            className="inline-flex items-center gap-1.5 px-4 py-2 bg-brand-600 text-white rounded-lg hover:bg-brand-700 transition text-xs font-semibold shadow-sm"

          >

            <UserPlus className="w-4 h-4" /> Add Expected Visitor

          </button>

          <button

            type="button"

            onClick={fetchPreRegistered}

            className="p-2 border border-gray-300 rounded-lg hover:bg-gray-50 text-gray-600 transition"

            title="Refresh"

          >

            <RefreshCw className="w-4 h-4" />

          </button>

        </div>

      </div>



      {/* Filter & Search Bar */}

      <div className="flex flex-col sm:flex-row justify-between items-stretch sm:items-center gap-3">

        {/* Filter Pills */}

        <div className="flex gap-1.5 bg-gray-100 p-1 rounded-lg self-start text-xs font-medium">

          <button

            onClick={() => setStatusFilter('all')}

            className={`px-3 py-1.5 rounded-md transition ${statusFilter === 'all' ? 'bg-white text-gray-900 shadow-sm font-semibold' : 'text-gray-600 hover:text-gray-900'}`}

          >

            Everyone

          </button>

          <button

            onClick={() => setStatusFilter('pending')}

            className={`px-3 py-1.5 rounded-md transition ${statusFilter === 'pending' ? 'bg-white text-gray-900 shadow-sm font-semibold' : 'text-gray-600 hover:text-gray-900'}`}

          >

            Not arrived yet

          </button>

          <button

            onClick={() => setStatusFilter('checked_in')}

            className={`px-3 py-1.5 rounded-md transition ${statusFilter === 'checked_in' ? 'bg-white text-gray-900 shadow-sm font-semibold' : 'text-gray-600 hover:text-gray-900'}`}

          >

            Arrived

          </button>

        </div>



        {/* Search */}

        <div className="relative w-full sm:w-64">

          <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />

          <input

            type="text"

            value={searchQuery}

            onChange={(e) => setSearchQuery(e.target.value)}

            placeholder="Search by name, phone, who they are meeting, or pass code"

            className="w-full pl-9 pr-3 py-1.5 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-1 focus:ring-brand-500"

          />

        </div>

      </div>



      {/* Table */}

      {loading ? (

        <div className="py-12 flex justify-center">

          <Loader size="large" text="Loading visitor passes..." />

        </div>

      ) : filteredRecords.length === 0 ? (

        <div className="text-center py-14 px-6 bg-white rounded-xl border border-gray-200">

          <div className="w-12 h-12 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center mx-auto mb-3">

            <QrCode className="w-6 h-6" />

          </div>

          <h3 className="font-bold text-gray-900 text-sm">No expected visitors yet</h3>

          <p className="text-xs text-gray-500 mt-1 max-w-sm mx-auto">

            Add guests you are expecting. They get a QR pass for a quick check-in, and the person they are meeting is notified when they arrive.

          </p>

          <button

            type="button"

            onClick={openRegisterModal}

            className="mt-4 px-3.5 py-2 bg-brand-600 text-white rounded-lg text-xs font-semibold hover:bg-brand-700"

          >

            Add Your First Expected Visitor

          </button>

        </div>

      ) : (

        <div className="ah-card">

          <div ref={tableWrap.ref} className={tableWrap.className}>

            <table className="w-full text-left text-xs">

              <thead className="bg-gray-50 border-b border-gray-200 text-gray-700 font-semibold uppercase tracking-wider text-[0.7857rem]">

                <tr>

                  <th className="px-4 py-3">Pass</th>

                  <th className="px-4 py-3">Visitor</th>

                  <th className="px-4 py-3">Meeting</th>

                  <th className="px-4 py-3">Reason &amp; Place</th>

                  <th className="px-4 py-3">Visit Date</th>

                  <th className="px-4 py-3">Status</th>

                  <th className="px-4 py-3 text-right">Actions</th>

                </tr>

              </thead>

              <tbody className="divide-y divide-gray-100">

                {pageItems.map((r) => (

                  <tr key={r.id} className="hover:bg-gray-50/70 transition-colors">

                    <td className="px-4 py-3 whitespace-nowrap">

                      <button

                        type="button"

                        onClick={() => { setActivePass(r); setShowPassModal(true); }}

                        className="font-mono font-bold text-brand-600 hover:text-brand-800 inline-flex items-center gap-1.5 bg-brand-50 px-2 py-1 rounded border border-brand-200"

                        title="Click to view QR pass"

                      >

                        <QrCode className="w-3.5 h-3.5" />

                        {r.pass_code || 'PASS'}

                      </button>

                    </td>



                    <td className="px-4 py-3">

                      <div className="font-semibold text-gray-900">{r.visitor?.name || 'Guest'}</div>

                      <div className="text-gray-500 flex items-center gap-2 mt-0.5">

                        <span className="inline-flex items-center gap-1"><Phone className="w-3 h-3" />{r.visitor?.phone}</span>

                        {r.visitor?.email && (

                          <span className="inline-flex items-center gap-1"><Mail className="w-3 h-3" />{r.visitor?.email}</span>

                        )}

                      </div>

                    </td>



                    <td className="px-4 py-3">

                      <div className="font-medium text-gray-900 flex items-center gap-1">

                        <User className="w-3.5 h-3.5 text-gray-400" />

                        {r.host_name || 'Staff Member'}

                      </div>

                      {r.host_number && (

                        <div className="text-gray-500 mt-0.5">{r.host_number}</div>

                      )}

                    </td>



                    <td className="px-4 py-3">

                      <div className="font-medium text-gray-800">{r.purpose_of_visit}</div>

                      <div className="text-gray-500 text-[0.7857rem] capitalize mt-0.5">Type: {r.visitor_type}</div>

                    </td>



                    <td className="px-4 py-3 whitespace-nowrap">

                      <div className="font-medium text-gray-900">{r.from_date || '-'}</div>

                      {r.expected_arrival_time && (

                        <div className="text-gray-500 text-[0.7857rem]">Expected: {r.expected_arrival_time}</div>

                      )}

                    </td>



                    <td className="px-4 py-3 whitespace-nowrap">

                      {r.is_checked_in ? (

                        <Tag color="green" className="font-medium">Checked In</Tag>

                      ) : (

                        <Tag color="orange" className="font-medium">Expected</Tag>

                      )}

                    </td>



                    <td className="px-4 py-3 text-right whitespace-nowrap">

                      <div className="flex items-center justify-end gap-1.5">

                        {!r.is_checked_in && (

                          <button

                            type="button"

                            onClick={() => handleCheckIn(r)}

                            className="px-2.5 py-1 bg-emerald-600 text-white rounded hover:bg-emerald-700 text-xs font-semibold inline-flex items-center gap-1 transition"

                            title="Check-in visitor and notify host"

                          >

                            <CheckCircle className="w-3 h-3" /> Check In

                          </button>

                        )}

                        <button

                          type="button"

                          onClick={() => { setActivePass(r); setShowPassModal(true); }}

                          className="p-1 text-gray-500 hover:text-brand-600 hover:bg-brand-50 rounded transition"

                          title="View QR pass"

                        >

                          <QrCode className="w-4 h-4" />

                        </button>

                      </div>

                    </td>

                  </tr>

                ))}

              </tbody>

            </table>

          </div>
          <PaginationBar page={page} pageSize={pageSize} total={total} onPageChange={setPage} onPageSizeChange={setPageSize} itemLabel="passes" />

        </div>

      )}



      {/* ======================= PRE-REGISTER MODAL ======================= */}

      <Modal

        title={<div className="flex items-center gap-2 text-base font-bold text-gray-900">Add Expected Visitor<HelpLink /></div>}

        open={showRegisterModal}

        onCancel={() => { setShowRegisterModal(false); form.resetFields(); }}

        footer={null}

        width={420}

      >

        <Form form={form} layout="vertical" onFinish={handleRegisterSubmit} className="mt-3 text-xs">

          <div className="grid grid-cols-2 gap-3">

            <Form.Item name="name" label="Visitor Name" rules={[{ required: true, message: 'Please fill this in' }]}>

              <Input placeholder="Full Name" />

            </Form.Item>

            <Form.Item name="phone" label="Phone Number" rules={[{ required: true, message: 'Please fill this in' }]}>

              <Input placeholder="e.g. 9876543210" />

            </Form.Item>

          </div>



          <div className="grid grid-cols-2 gap-3">

            <Form.Item name="email" label="Email Address">

              <Input placeholder="optional@domain.com" type="email" />

            </Form.Item>

            <Form.Item name="visitor_type" label="Visitor Type" rules={[{ required: true }]}>

              <Select options={VISITOR_TYPES} />

            </Form.Item>

          </div>



          <Form.Item name="purpose_of_visit" label="Reason for the Visit" rules={[{ required: true, message: 'Please fill this in' }]}>

            <Input placeholder="e.g. Client Project Review / Vendor Delivery" />

          </Form.Item>



          <div className="grid grid-cols-2 gap-3">

            <Form.Item name="host_employee_id" label="Employee they are meeting" tooltip="This employee is notified as soon as the visitor arrives">

              <Select

                showSearch

                placeholder="Choose an employee"

                optionFilterProp="children"

                allowClear

                options={employees.map((e) => ({

                  value: e.id,

                  label: `${e.full_name} (${e.employee_code || e.department?.name || 'Staff'})`,

                }))}

              />

            </Form.Item>



            <Form.Item name="allowed_location_id" label="Where are they going?">

              <Select

                placeholder="Choose a place"

                options={locations.map((loc) => ({

                  value: loc.id,

                  label: `${loc.name || loc.building || 'Location'} ${loc.floor ? `(Floor ${loc.floor})` : ''}`,

                }))}

              />

            </Form.Item>

          </div>



          <div className="grid grid-cols-2 gap-3">

            <Form.Item name="from_date" label="Visit Date" rules={[{ required: true }]}>

              <DatePicker className="w-full" format="YYYY-MM-DD" />

            </Form.Item>

            <Form.Item name="expected_arrival_time" label="Expected arrival time">

              <TimePicker format="HH:mm" className="w-full" minuteStep={15} />

            </Form.Item>

          </div>



          <div className="flex justify-end gap-2 pt-3 border-t mt-4">

            <button

              type="button"

              onClick={() => { setShowRegisterModal(false); form.resetFields(); }}

              className="px-4 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 text-xs font-medium"

            >

              Cancel

            </button>

            <button

              type="submit"

              className="px-4 py-2 bg-brand-600 text-white rounded-lg hover:bg-brand-700 text-xs font-semibold shadow-sm"

            >

              Generate Digital Pass

            </button>

          </div>

        </Form>

      </Modal>



      {/* ======================= DIGITAL PASS & QR MODAL ======================= */}

      <Modal

        open={showPassModal}

        onCancel={() => { setShowPassModal(false); setActivePass(null); }}

        footer={null}

        width={315}

        centered

      >

        {activePass && (

          <div className="text-center py-2">

            <div className="inline-block p-1 bg-brand-50 rounded-xl mb-3">

              <div className="bg-white border-2 border-brand-500 rounded-xl p-4 shadow-sm">

                <QRCode

                  value={activePass.qr_code_data || activePass.pass_code || 'PASS'}

                  size={135}

                  className="mx-auto"

                />

              </div>

            </div>



            <div className="space-y-1">

              <span className="text-[0.7857rem] font-semibold uppercase tracking-wider text-gray-400">Visitor Gate Pass</span>

              <div className="flex items-center justify-center gap-2">

                <span className="font-mono text-2xl font-black text-brand-700">{activePass.pass_code}</span>

                <button

                  type="button"

                  onClick={() => handleCopyCode(activePass.pass_code)}

                  className="p-1 text-gray-400 hover:text-brand-600 rounded transition"

                  title="Copy pass code"

                >

                  {copiedCode ? <Check className="w-4 h-4 text-emerald-600" /> : <Copy className="w-4 h-4" />}

                </button>

              </div>

            </div>



            {/* Pass details card */}

            <div className="mt-4 bg-gray-50 rounded-xl p-3 text-left text-xs space-y-1.5 border border-gray-100">

              <div className="flex justify-between">

                <span className="text-gray-500">Visitor:</span>

                <span className="font-semibold text-gray-900">{activePass.visitor?.name}</span>

              </div>

              <div className="flex justify-between">

                <span className="text-gray-500">Phone:</span>

                <span className="font-mono text-gray-700">{activePass.visitor?.phone}</span>

              </div>

              <div className="flex justify-between">

                <span className="text-gray-500">Meeting:</span>

                <span className="font-medium text-gray-900">{activePass.host_name || 'Staff'}</span>

              </div>

              <div className="flex justify-between">

                <span className="text-gray-500">Purpose:</span>

                <span className="text-gray-800">{activePass.purpose_of_visit}</span>

              </div>

              <div className="flex justify-between">

                <span className="text-gray-500">Date:</span>

                <span className="text-gray-800">{activePass.from_date}</span>

              </div>

              <div className="flex justify-between">

                <span className="text-gray-500">Status:</span>

                <span>

                  {activePass.is_checked_in ? (

                    <Tag color="green">Checked In</Tag>

                  ) : (

                    <Tag color="orange">Expected</Tag>

                  )}

                </span>

              </div>

            </div>



            {/* Actions */}

            <div className="mt-5 flex gap-2 justify-center">

              {!activePass.is_checked_in && (

                <button

                  type="button"

                  onClick={() => {

                    handleCheckIn(activePass);

                    setShowPassModal(false);

                  }}

                  className="px-4 py-2 bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 text-xs font-semibold shadow-sm inline-flex items-center gap-1.5"

                >

                  <CheckCircle className="w-3.5 h-3.5" /> Check In Now &amp; Notify Host

                </button>

              )}

              <button

                type="button"

                onClick={() => window.print()}

                className="px-3.5 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 text-xs font-medium inline-flex items-center gap-1.5"

              >

                <Printer className="w-3.5 h-3.5" /> Print

              </button>

            </div>

          </div>

        )}

      </Modal>

    </div>

  );

};



export default VisitorPreRegistration;

