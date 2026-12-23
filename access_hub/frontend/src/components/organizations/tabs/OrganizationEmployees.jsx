import React, { useState, useEffect, useCallback } from 'react';
import { Modal, Form, Input, Select, DatePicker, Switch } from 'antd';
import { employeesService, EMPLOYMENT_TYPES, GENDER_OPTIONS, departmentsService, shiftsService, organizationsService } from '../../../services/organizationsService';
import { faceService } from '../../../services/faceService';
import api from '../../../services/api';
import moment from 'moment';
import WebcamCapture from '../../common/WebcamCapture.jsx';
import FaceAngleCapture from '../../common/FaceAngleCapture';
import {
  ANGLE_STEPS,
  faceAnglesEqual,
  prefillFaceAngles,
  serializeFaceAngles,
  stripDataUrlPrefix,
  toDataUrl,
} from '../../../utils/faceAngles';
import { stopAllCameras } from '../../../utils/camera';
import Loader from '../../common/Loader';
import { useToast } from '../../../contexts/ToastContext';
import EmployeeAnalytics from './EmployeeAnalytics';
import EmployeeAttendanceLogs from './EmployeeAttendanceLogs';
import EmployeeAttendanceCalendar from './EmployeeAttendanceCalendar';
import OrganizationDepartments from './OrganizationDepartments';
import OrganizationShifts from './OrganizationShifts';
import EmployeeAccessModal from './EmployeeAccessModal';
import OnboardingQueue from '../../onboarding/OnboardingQueue';
import { Users, UserPlus, BarChart3, ClipboardList, Calendar as CalendarIcon, Building2, Clock, FileText, Download, MoreHorizontal, ChevronDown, CheckCircle2, XCircle, Search, ListFilter, Trash2 } from 'lucide-react';
import html2pdf from 'html2pdf.js';
import { ScanFace, KeyRound } from 'lucide-react';
import FaceStatusBadge from '../../common/FaceStatusBadge';

import { BarChart3 as LuBarChart3, CheckCircle2 as LuCheckCircle2, Folder as LuFolder, Plus as LuPlus, RefreshCw as LuRefreshCw, Search as LuSearch, Users as LuUsers } from 'lucide-react';
import PaginationBar from '../../common/PaginationBar';
import useStickyTableHead from '../../common/useStickyTableHead';
import { useHelpFocus } from '../../help/HelpContext';
import { HelpLink } from '../../help/HelpButton';

const { Option } = Select;
const { TextArea } = Input;

const REQUIRED_CREATE_FIELDS = [
  'full_name',
  'phone_number',
  'gender',
  'date_of_birth',
  'designation',
  'employment_type',
  'joining_date',
  'department_id',
  'shift_id',
  'address',
];

const isValueFilled = (value) => {
  if (moment.isMoment(value)) return true;
  if (typeof value === 'string') return value.trim().length > 0;
  return value !== undefined && value !== null && value !== '';
};

const OrganizationEmployees = ({
  organizationId,
  organization,
  modules,
  isAlertSidebarOpen = false,
  activeSubTab = 'list',
  onSubTabChange
}) => {
  // Without Employee Management the directory only lists the people whose faces
  // are authorized (Access Control): no attendance, shift or analytics tabs.
  const attendanceOn = modules ? Boolean(modules.employee_attendance) : true;
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [editingEmployee, setEditingEmployee] = useState(null);
  useHelpFocus('employees.form', showModal, { editing: Boolean(editingEmployee) });
  const [form] = Form.useForm();
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');
  const [currentPage, setCurrentPage] = useState(1);
  const [itemsPerPage, setItemsPerPage] = useState(10);
  const [departments, setDepartments] = useState([]);
  const [shifts, setShifts] = useState([]);
  const [employeePhoto, setEmployeePhoto] = useState(null);
  const [showWebcam, setShowWebcam] = useState(false);
  // Extra face views for enrollment ({ left|right|up|down: { image, check } }), see FaceAngleCapture
  const [faceAngles, setFaceAngles] = useState({});
  const [showAngleCapture, setShowAngleCapture] = useState(false);
  const [loadingEditDetails, setLoadingEditDetails] = useState(false);
  const initialFaceAnglesRef = React.useRef({});
  const editRequestIdRef = React.useRef(0);
  const resetFaceAngles = () => {
    editRequestIdRef.current += 1;
    setFaceAngles({});
    initialFaceAnglesRef.current = {};
    setShowAngleCapture(false);
    setLoadingEditDetails(false);
  };
  // Closing the popup (X, Esc, Cancel or after saving) turns the camera off at once: the
  // Modal keeps its closing content mounted, so the webcam's own cleanup doesn't run yet
  useEffect(() => {
    if (!showModal) stopAllCameras();
  }, [showModal]);
  const [isCreateFormComplete, setIsCreateFormComplete] = useState(false);
  const [internalActiveTab, setInternalActiveTab] = useState('list');
  const [attendanceRecords, setAttendanceRecords] = useState([]);
  const [attendanceLogs, setAttendanceLogs] = useState([]);
  const [loadingAttendance, setLoadingAttendance] = useState(false);
  const [selectedCalendarEmployee, setSelectedCalendarEmployee] = useState(null);
  const [recordsSearchText, setRecordsSearchText] = useState('');
  const [recordsDepartmentFilter, setRecordsDepartmentFilter] = useState('all');
  const [recordsDateRange, setRecordsDateRange] = useState([moment(), moment()]);
  const [recordsCurrentPage, setRecordsCurrentPage] = useState(1);
  const [recordsItemsPerPage, setRecordsItemsPerPage] = useState(10);
  const [, setAllAttendanceRecords] = useState([]);
  const [isTabDropdownOpen, setIsTabDropdownOpen] = useState(false);
  const tabDropdownRef = React.useRef(null);
  const calendarRef = React.useRef(null);
  const analyticsRef = React.useRef(null);
  const { success, error: showError } = useToast();
  const listWrap = useStickyTableHead();
  const recordsWrap = useStickyTableHead();

  const employeeTabs = [
    { id: 'list', label: 'People', icon: Users },
    { id: 'onboarding', label: 'Onboarding', icon: UserPlus, attendance: true },
    { id: 'logs', label: 'Daily Attendance', icon: ClipboardList, attendance: true },
    { id: 'calendar', label: 'Calendar', icon: CalendarIcon, attendance: true },
    { id: 'records', label: 'Monthly Report', icon: FileText, attendance: true },
    { id: 'analytics', label: 'Summary', icon: BarChart3, attendance: true },
    { id: 'departments', label: 'Departments', icon: Building2 },
    { id: 'shifts', label: 'Shifts', icon: Clock, attendance: true }
  ].filter((tab) => attendanceOn || !tab.attendance);

  const validEmployeeTabIds = employeeTabs.map((tab) => tab.id);
  const activeTab = validEmployeeTabIds.includes(activeSubTab)
    ? activeSubTab
    : (validEmployeeTabIds.includes(internalActiveTab) ? internalActiveTab : 'list');

  const setActiveTab = (tabId) => {
    if (typeof onSubTabChange === 'function') {
      onSubTabChange(tabId);
      return;
    }

    setInternalActiveTab(tabId);
  };

  const activeTabMeta = employeeTabs.find((tab) => tab.id === activeTab) || employeeTabs[0];

  const updateCreateFormCompleteness = useCallback((allValues = form.getFieldsValue(true), photoValue = employeePhoto) => {
    if (editingEmployee) {
      setIsCreateFormComplete(true);
      return;
    }

    const hasAllRequiredFields = REQUIRED_CREATE_FIELDS.every((field) => isValueFilled(allValues?.[field]));
    const hasPhoto = Boolean(photoValue);
    setIsCreateFormComplete(hasAllRequiredFields && hasPhoto);
  }, [form, employeePhoto, editingEmployee]);

  const fetchEmployees = useCallback(async (quiet = false) => {
    try {
      if (!quiet) setLoading(true);
      const response = await employeesService.list({
        organization_id: organizationId,
        per_page: 100,
      });
      setEmployees(response.data?.items || []);
    } catch (error) {
      console.error('Error fetching employees:', error);
      if (!quiet) showError(error.response?.data?.message || 'Failed to load employees');
    } finally {
      if (!quiet) setLoading(false);
    }
  }, [organizationId, showError]);

  // While any enrollment is running, refresh quietly until it settles.
  const [retryingId, setRetryingId] = useState(null);
  const [accessEmployee, setAccessEmployee] = useState(null);
  const enrollmentRunning = employees.some((e) => e.face_enrollment_status === 'processing');
  useEffect(() => {
    if (!enrollmentRunning) return undefined;
    const t = setTimeout(() => fetchEmployees(true), 4000);
    return () => clearTimeout(t);
  }, [enrollmentRunning, employees, fetchEmployees]);

  const handleRetryEnrollment = async (employee) => {
    setRetryingId(employee.id);
    try {
      await faceService.retryEnrollment(employee.id);
      success(`Registering ${employee.full_name}'s face again`);
      fetchEmployees(true);
    } catch (err) {
      showError(err.response?.data?.error || err.response?.data?.message || 'Could not restart enrollment');
    } finally {
      setRetryingId(null);
    }
  };

  const fetchDepartmentsAndShifts = useCallback(async () => {
    try {
      const [dResp, sResp] = await Promise.all([
        departmentsService.list({ organization_id: organizationId, per_page: 200, is_active: true }),
        shiftsService.list({ organization_id: organizationId, per_page: 200, is_active: true }),
      ]);
      setDepartments(dResp.data?.items || dResp.data || []);
      setShifts(sResp.data?.items || sResp.data || []);
    } catch (err) {
      console.error('Error fetching departments/shifts:', err);
      // non-blocking
    }
  }, [organizationId]);

  const fetchAttendanceRecords = useCallback(async () => {
    try {
      setLoadingAttendance(true);
      console.log('Fetching attendance records with filters...');

      const params = {
        per_page: 500,
      };

      // Add search parameter
      if (recordsSearchText && recordsSearchText.trim()) {
        params.search = recordsSearchText.trim();
      }

      // Add department filter parameter
      if (recordsDepartmentFilter && recordsDepartmentFilter !== 'all') {
        params.department_id = recordsDepartmentFilter;
      }

      // Add date range parameters
      if (recordsDateRange && recordsDateRange[0] && recordsDateRange[1]) {
        params.start_date = recordsDateRange[0].format('YYYY-MM-DD');
        params.end_date = recordsDateRange[1].format('YYYY-MM-DD');
      }

      console.log('Filter params:', params);

      const response = await organizationsService.getEmployeeAttendanceSummary(organizationId, params);
      const allRecords = response.data?.items || [];
      console.log('Fetched records:', allRecords);
      setAllAttendanceRecords(allRecords);
      setAttendanceRecords(allRecords);
    } catch (error) {
      console.error('Error fetching attendance records:', error);
      showError(error.response?.data?.message || 'Failed to load attendance records');
    } finally {
      setLoadingAttendance(false);
    }
  }, [organizationId, recordsSearchText, recordsDepartmentFilter, recordsDateRange, showError]);

  const fetchAttendanceLogs = useCallback(async () => {
    try {
      setLoadingAttendance(true);
      const response = await api.get('/api/v2/attendance', {
        params: {
          organization_id: organizationId,
          per_page: 500,
          page: 1,
        }
      });
      const logs = response.data?.data?.items || response.data?.items || [];
      setAttendanceLogs(logs);
    } catch (error) {
      console.error('Error fetching attendance logs:', error);
      // Try alternative endpoint
      try {
        const response2 = await organizationsService.getEmployeeAttendanceSummary(organizationId, {
          per_page: 500,
        });
        setAttendanceLogs(response2.data?.items || []);
      } catch (err) {
        console.error('Error fetching alternative logs:', err);
      }
    } finally {
      setLoadingAttendance(false);
    }
  }, [organizationId]);

  useEffect(() => {
    fetchEmployees();
  }, [organizationId, fetchEmployees]);

  useEffect(() => {
    fetchDepartmentsAndShifts();
  }, [organizationId, fetchDepartmentsAndShifts]);

  useEffect(() => {
    if (showModal) {
      updateCreateFormCompleteness(form.getFieldsValue(true), employeePhoto);
    }
  }, [employeePhoto, showModal, editingEmployee, form, updateCreateFormCompleteness]);

  // Apply filters when filter values change
  useEffect(() => {
    if (activeTab === 'records') {
      fetchAttendanceRecords();
    }
  }, [recordsSearchText, recordsDepartmentFilter, recordsDateRange, activeTab, fetchAttendanceRecords]);

  // Fetch logs when logs tab is active
  useEffect(() => {
    if (activeTab === 'logs') {
      fetchAttendanceLogs();
    }
  }, [activeTab, fetchAttendanceLogs]);

  const generatePDFContent = (title, data) => {
    let html = `
      <html>
        <head>
          <style>
            body { font-family: Arial, sans-serif; margin: 20px; color: #333; }
            h1 { color: #db2777; border-bottom: 2px solid #db2777; padding-bottom: 10px; }
            h3 { color: #db2777; margin-top: 20px; }
            table { width: 100%; border-collapse: collapse; margin-top: 20px; }
            th { background-color: #db2777; color: white; padding: 10px; text-align: left; font-weight: bold; }
            td { border: 1px solid #ddd; padding: 8px; }
            tr:nth-child(even) { background-color: #eef0ff; }
            .meta { color: #666; font-size: 12px; margin-top: 20px; border-top: 1px solid #ddd; padding-top: 15px; }
            .download-info { 
              display: flex;
              justify-content: space-between;
              align-items: center;
              background-color: #f0fdf4; 
              border-left: 4px solid #db2777; 
              padding: 12px; 
              margin: 15px 0; 
              font-size: 13px; 
              color: #45458d;
            }
          </style>
        </head>
        <body>
          <h1>${title}</h1>
          
          ${data}
          <div class="meta">
            <p>This is an automatically generated report from Access Hub</p>
          </div>
        </body>
      </html>
    `;
    return html;
  };

  const downloadPDF = (htmlContent, filename) => {
    const element = document.createElement('div');
    element.innerHTML = htmlContent;
    
    const options = {
      margin: 10,
      filename: filename,
      image: { type: 'jpeg', quality: 0.98 },
      html2canvas: { scale: 2 },
      jsPDF: { orientation: 'portrait', unit: 'mm', format: 'a4' }
    };
    
    html2pdf().set(options).from(element).save();
  };

  const downloadEmployees = async (format = 'pdf') => {
    try {
      if (!organizationId) {
        showError('Something went wrong. Please refresh the page and try again.');
        return;
      }

      const fileBlob = await employeesService.downloadDirectory(organizationId, {
        format,
        status_filter: filterStatus
      });

      // Create and trigger download
      const url = window.URL.createObjectURL(fileBlob);
      const link = document.createElement('a');
      link.href = url;
      
      const timestamp = new Date().toISOString().split('T')[0];
      const extension = format === 'excel' ? 'xlsx' : 'pdf';
      link.setAttribute('download', `employees_directory_${timestamp}.${extension}`);
      
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
      
      success(`Employee directory downloaded as ${format.toUpperCase()}`);
    } catch (error) {
      console.error('Error downloading employees:', error);
      showError(`Failed to download employees: ${error.message}`);
    }
  };

  const downloadAnalytics = () => {
    try {
      if (!employees || employees.length === 0) {
        showError('No employee data available');
        return;
      }

      // Check if the analytics container has content
      if (!analyticsRef.current) {
        showError('Analytics content not loaded yet. Please wait a moment and try again.');
        return;
      }

      // Get user info
      // Create an HTML string with proper structure for PDF
      const headerHTML = `
        <h1 style="
          color: #db2777;
          border-bottom: 2px solid #db2777;
          padding-bottom: 10px;
          margin: 0 0 20px 0;
          font-family: Arial, sans-serif;
        ">Employee Analytics Overview</h1>
      `;

      // Get the analytics element HTML
      let analyticsHTML = analyticsRef.current.innerHTML;

      // Remove buttons and interactive elements from the HTML string
      let cleanedHTML = analyticsHTML.replace(/<button[^>]*>.*?<\/button>/g, '');
      cleanedHTML = cleanedHTML.replace(/<select[^>]*>.*?<\/select>/g, '');
      cleanedHTML = cleanedHTML.replace(/<input[^>]*>/g, '');
      
      // Force single column layout by replacing grid-cols-2, md:grid-cols-2, lg:grid-cols-2, lg:grid-cols-3, etc with grid-cols-1
      cleanedHTML = cleanedHTML.replace(/grid-cols-[0-9]|md:grid-cols-[0-9]|lg:grid-cols-[0-9]/g, 'grid-cols-1');

      // Combine header + cleaned analytics + footer
      const footerHTML = `
        <div style="
          color: #666;
          font-size: 12px;
          margin-top: 30px;
          border-top: 1px solid #ddd;
          padding-top: 15px;
          font-family: Arial, sans-serif;
        ">
          <p>This is an automatically generated report from Access Hub</p>
        </div>
      `;

      const completeHTML = `
        <div style="
          font-family: Arial, sans-serif;
          color: #333;
          padding: 20px;
        ">
          ${headerHTML}
          ${cleanedHTML}
          ${footerHTML}
        </div>
      `;

      // Create element for HTML2PDF
      const element = document.createElement('div');
      element.innerHTML = completeHTML;

      const options = {
        margin: 10,
        filename: `analytics_report_${new Date().toISOString().split('T')[0]}.pdf`,
        image: { type: 'jpeg', quality: 0.95 },
        html2canvas: { scale: 2, useCORS: true, allowTaint: true },
        jsPDF: { orientation: 'portrait', unit: 'mm', format: 'a4' },
        pagebreak: { mode: ['css', 'avoid-all'] }
      };
      
      html2pdf().set(options).from(element).save().then(() => {
        success('Full analytics report downloaded as PDF');
      }).catch(err => {
        console.error('PDF generation error:', err);
        showError('Failed to generate PDF. The report may be too large.');
      });
    } catch (error) {
      console.error('Error downloading analytics report:', error);
      showError('Failed to download analytics report');
    }
  };

  const downloadAttendanceLogs = () => {
    try {
      let logsToDownload = attendanceLogs;
      
      if (logsToDownload.length === 0) {
        showError('Loading attendance logs... Please try again in a moment');
        fetchAttendanceLogs();
        return;
      }
      
      const tableHtml = `
        <table>
          <tr>
            <th>Employee Name</th>
            <th>Employee Code</th>
            <th>Date</th>
            <th>Check In</th>
            <th>Check Out</th>
            <th>Status</th>
          </tr>
          ${logsToDownload.map(log => `
            <tr>
              <td>${log.employee?.full_name || log.full_name || 'N/A'}</td>
              <td>${log.employee?.employee_code || log.employee_code || 'N/A'}</td>
              <td>${log.date ? new Date(log.date).toLocaleDateString() : 'N/A'}</td>
              <td>${log.check_in_time ? new Date(log.check_in_time).toLocaleTimeString() : '-'}</td>
              <td>${log.check_out_time ? new Date(log.check_out_time).toLocaleTimeString() : 'Active'}</td>
              <td>${log.status ? log.status.toUpperCase() : 'PRESENT'}</td>
            </tr>
          `).join('')}
        </table>
      `;

      const html = generatePDFContent('Attendance Logs Report', tableHtml);
      downloadPDF(html, `attendance_logs_${new Date().toISOString().split('T')[0]}.pdf`);
      success('Attendance logs downloaded as PDF');
    } catch (error) {
      console.error('Error downloading attendance logs:', error);
      showError('Failed to download attendance logs');
    }
  };

  const downloadAttendanceRecords = () => {
    try {
      if (attendanceRecords.length === 0) {
        showError('Loading attendance data... Please try again in a moment');
        fetchAttendanceRecords();
        return;
      }
      
      const tableHtml = `
        <table>
          <tr>
            <th>Employee</th>
            <th>Code</th>
            <th>Department</th>
            <th>Present</th>
            <th>Absent</th>
            <th>Leave</th>
            <th>Avg Hours</th>
            <th>Attendance %</th>
          </tr>
          ${attendanceRecords.map(record => `
            <tr>
              <td>${record.employee?.full_name || 'N/A'}</td>
              <td>${record.employee?.employee_code || 'N/A'}</td>
              <td>${record.employee?.department?.name || 'N/A'}</td>
              <td>${record.present_days}</td>
              <td>${record.absent_days}</td>
              <td>${record.leave_count}</td>
              <td>${record.avg_hours_per_day}</td>
              <td>${record.attendance_percentage}%</td>
            </tr>
          `).join('')}
        </table>
      `;

      const html = generatePDFContent('Attendance Records', tableHtml);
      downloadPDF(html, `attendance_records_${new Date().toISOString().split('T')[0]}.pdf`);
      success('Attendance records downloaded as PDF');
    } catch (error) {
      console.error('Error downloading attendance records:', error);
      showError('Failed to download attendance records');
    }
  };

  const downloadDepartments = () => {
    try {
      if (departments.length === 0) {
        showError('Loading departments... Please try again in a moment');
        return;
      }
      
      const tableHtml = `
        <table>
          <tr>
            <th>Department</th>
            <th>Code</th>
            <th>Employee Count</th>
          </tr>
          ${departments.map(dept => {
            const count = employees.filter(e => e.department_id === dept.id).length;
            return `
            <tr>
              <td>${dept.name || dept.department_name}</td>
              <td>${dept.code || 'N/A'}</td>
              <td>${count}</td>
            </tr>
          `}).join('')}
        </table>
      `;

      const html = generatePDFContent('Departments List', tableHtml);
      downloadPDF(html, `departments_${new Date().toISOString().split('T')[0]}.pdf`);
      success('Departments downloaded as PDF');
    } catch (error) {
      console.error('Error downloading departments:', error);
      showError('Failed to download departments');
    }
  };

  const downloadShifts = () => {
    try {
      if (shifts.length === 0) {
        showError('Loading shifts... Please try again in a moment');
        return;
      }
      
      const tableHtml = `
        <table>
          <tr>
            <th>Shift Name</th>
            <th>Start Time</th>
            <th>End Time</th>
            <th>Employee Count</th>
          </tr>
          ${shifts.map(shift => {
            const count = employees.filter(e => e.shift_id === shift.id).length;
            return `
            <tr>
              <td>${shift.shift_name || shift.name}</td>
              <td>${shift.start_time || 'N/A'}</td>
              <td>${shift.end_time || 'N/A'}</td>
              <td>${count}</td>
            </tr>
          `}).join('')}
        </table>
      `;

      const html = generatePDFContent('Shifts List', tableHtml);
      downloadPDF(html, `shifts_${new Date().toISOString().split('T')[0]}.pdf`);
      success('Shifts downloaded as PDF');
    } catch (error) {
      console.error('Error downloading shifts:', error);
      showError('Failed to download shifts');
    }
  };

  const downloadCalendar = () => {
    try {
      if (!calendarRef.current) {
        showError('Calendar content not loaded yet. Please wait a moment and try again.');
        return;
      }

      // Create a clone of the calendar element
      const element = calendarRef.current.cloneNode(true);
      
      // Create a header with user info and timestamp
      
      // Remove any interactive elements
      const buttons = element.querySelectorAll('button, input, select');
      buttons.forEach(btn => btn.remove());

      const options = {
        margin: 10,
        filename: `attendance_calendar_${new Date().toISOString().split('T')[0]}.pdf`,
        image: { type: 'jpeg', quality: 0.95 },
        html2canvas: { scale: 2, useCORS: true, allowTaint: true },
        jsPDF: { orientation: 'portrait', unit: 'mm', format: 'a4' },
        pagebreak: { mode: ['avoid-all', 'css', 'legacy'] }
      };
      
      html2pdf().set(options).from(element).save().then(() => {
        success('Attendance calendar downloaded as PDF');
      }).catch(err => {
        console.error('PDF generation error:', err);
        showError('Failed to generate PDF');
      });
    } catch (error) {
      console.error('Error downloading calendar:', error);
      showError('Failed to download calendar');
    }
  };

  const handleDownloadClick = () => {
    switch(activeTab) {
      case 'list':
        downloadEmployees('pdf');
        break;
      case 'analytics':
        downloadAnalytics();
        break;
      case 'logs':
        downloadAttendanceLogs();
        break;
      case 'records':
        downloadAttendanceRecords();
        break;
      case 'calendar':
        downloadCalendar();
        break;
      case 'departments':
        downloadDepartments();
        break;
      case 'shifts':
        downloadShifts();
        break;
      default:
        downloadEmployees('pdf');
    }
  };

  const handleCreateEmployee = () => {
    // The create/edit modal is rendered in the list tab section.
    // Route to list first so the modal is mounted before opening it.
    if (activeTab !== 'list') {
      setActiveTab('list');
    }
    setEditingEmployee(null);
    setEmployeePhoto(null);
    setShowWebcam(false);
    resetFaceAngles();
    setIsCreateFormComplete(false);
    form.resetFields();
    setShowModal(true);
  };

  const handleEditEmployee = async (employee) => {
    if (activeTab !== 'list') {
      setActiveTab('list');
    }
    setEditingEmployee(employee);
    setEmployeePhoto(toDataUrl(employee.photo_base64));
    setShowWebcam(false);
    resetFaceAngles();
    const requestId = editRequestIdRef.current;
    form.setFieldsValue({
      ...employee,
      date_of_birth: employee.date_of_birth ? moment(employee.date_of_birth) : null,
      joining_date: employee.joining_date ? moment(employee.joining_date) : null,
    });
    setIsCreateFormComplete(true);
    setShowModal(true);

    setLoadingEditDetails(true);
    try {
      const response = await employeesService.getById(employee.id);
      if (editRequestIdRef.current !== requestId) return;
      const detail = response?.data?.id ? response.data : (response?.data || response);
      if (detail) {
        setEditingEmployee((prev) => (prev?.id === employee.id ? { ...prev, ...detail } : prev));
        if (detail.photo_base64) {
          setEmployeePhoto((prev) => prev || toDataUrl(detail.photo_base64));
        }
        const prefilled = prefillFaceAngles(detail.face_angles);
        initialFaceAnglesRef.current = prefilled;
        setFaceAngles(prefilled);
      }
    } catch (err) {
      console.error('Failed to load employee face angles for edit:', err);
    } finally {
      if (editRequestIdRef.current === requestId) {
        setLoadingEditDetails(false);
      }
    }
  };

  const handleDeleteEmployee = async (employeeId, employeeName) => {
    if (!window.confirm(`Are you sure you want to delete employee "${employeeName}"?`)) {
      return;
    }

    try {
      await employeesService.delete(employeeId, false);
      success('Employee removed');
      fetchEmployees();
    } catch (error) {
      console.error('Error deleting employee:', error);
      showError(error.response?.data?.message || 'Failed to delete employee');
    }
  };

  const handleToggleStatus = async (employee) => {
    try {
      await employeesService.update(employee.id, {
        is_active: !employee.is_active,
      });
      success(employee.is_active ? 'Successfully disabled' : 'Successfully enabled');
      fetchEmployees();
    } catch (error) {
      console.error('Error updating employee status:', error);
      showError(error.response?.data?.message || 'Failed to update employee status');
    }
  };

  // Track if submit was triggered by button
  const submitTriggeredByButton = React.useRef(false);

  const handleSubmit = async (values) => {
    console.log('[FORM SUBMIT] values:', values, 'submitTriggeredByButton:', submitTriggeredByButton.current);
    if (!submitTriggeredByButton.current) {
      console.warn('Form submit blocked: not triggered by button');
      return;
    }
    submitTriggeredByButton.current = false;
    try {
      const photoBase64Clean = employeePhoto ? stripDataUrlPrefix(employeePhoto) : undefined;
      const angleMap = serializeFaceAngles(faceAngles);
      if (editingEmployee) {
        // Re-enroll only when the primary photo or any saved face angle changed.
        const photoChanged =
          !!employeePhoto &&
          stripDataUrlPrefix(employeePhoto) !== stripDataUrlPrefix(editingEmployee.photo_base64);
        const anglesChanged = !faceAnglesEqual(faceAngles, initialFaceAnglesRef.current);
        const enrollNeeded = !!employeePhoto && (photoChanged || anglesChanged);
        const payload = {
          full_name: values.full_name,
          phone_number: values.phone_number,
          gender: values.gender,
          date_of_birth: values.date_of_birth ? values.date_of_birth.format('YYYY-MM-DD') : null,
          designation: values.designation,
          employment_type: values.employment_type,
          joining_date: values.joining_date ? values.joining_date.format('YYYY-MM-DD') : null,
          department_id: values.department_id,
          shift_id: values.shift_id,
          address: values.address,
          is_active: values.is_active,
          ...(photoChanged ? { photo_base64: photoBase64Clean } : {}),
        };
        await employeesService.update(editingEmployee.id, payload);
        success('Employee details saved');
        if (enrollNeeded) {
          try {
            await faceService.enrollFace(editingEmployee.id, {
              mainPhoto: employeePhoto,
              faceAngles: angleMap,
            });
          } catch (enrollmentError) {
            showError('Saved, but the face could not be registered yet. Tap "Try again" next to this employee.');
          }
        }
      } else {
        const generateUUID = () => {
          return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
            const r = Math.random() * 16 | 0;
            const v = c === 'x' ? r : ((r & 0x3) | 0x8);
            return v.toString(16);
          });
        };
        const payload = {
          organization_id: organizationId,
          user_id: generateUUID(),
          full_name: values.full_name,
          employee_code: `EMP-${Date.now()}`,
          phone_number: values.phone_number,
          gender: values.gender,
          date_of_birth: values.date_of_birth ? values.date_of_birth.format('YYYY-MM-DD') : null,
          designation: values.designation,
          employment_type: values.employment_type,
          joining_date: values.joining_date ? values.joining_date.format('YYYY-MM-DD') : null,
          department_id: values.department_id,
          shift_id: values.shift_id,
          address: values.address,
          photo_base64: photoBase64Clean,
        };
        const createResponse = await employeesService.create(payload);
        success('Employee added');
        if (employeePhoto && createResponse.data?.id) {
          try {
            await faceService.enrollFace(createResponse.data.id, {
              mainPhoto: employeePhoto,
              faceAngles: angleMap,
            });
          } catch (enrollmentError) {
            showError('Employee added, but the face could not be registered yet. Tap "Try again" next to this employee.');
          }
        }
      }
      setShowModal(false);
      setEmployeePhoto(null);
      setShowWebcam(false);
      resetFaceAngles();
      setIsCreateFormComplete(false);
      form.resetFields();
      fetchEmployees();
    } catch (error) {
      console.error('Error saving employee:', error);
      showError(error.response?.data?.message || 'Failed to save employee');
    }
  };

  const handleFileUpload = (e) => {
    const file = e?.target?.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      setEmployeePhoto(reader.result);
      success('Employee photo uploaded successfully!');
    };
    reader.readAsDataURL(file);
  };

  const filteredEmployees = employees.filter((emp) => {
    const matchesSearch =
      emp.full_name?.toLowerCase().includes(searchTerm.toLowerCase()) ||
      emp.employee_code?.toLowerCase().includes(searchTerm.toLowerCase()) ||
      emp.phone_number?.toLowerCase().includes(searchTerm.toLowerCase());
    const matchesStatus =
      filterStatus === 'all' ||
      (filterStatus === 'active' && emp.is_active) ||
      (filterStatus === 'inactive' && !emp.is_active);
    return matchesSearch && matchesStatus;
  });

  let activeEmployeesCount = 0, inactiveEmployeesCount = 0;
  employees.forEach(employee => {
    if (employee.is_active) activeEmployeesCount++;
    else inactiveEmployeesCount++;
  });

  useEffect(() => {
    setCurrentPage(1);
  }, [searchTerm, filterStatus]);

  const paginatedEmployees = filteredEmployees.slice(
    (currentPage - 1) * itemsPerPage,
    currentPage * itemsPerPage
  );

  const paginatedAttendanceRecords = attendanceRecords.slice(
    (recordsCurrentPage - 1) * recordsItemsPerPage,
    recordsCurrentPage * recordsItemsPerPage
  );

  const getAttendanceRecordEmployeePhoto = (record) => {
    // First try direct photo from record
    const directPhoto = record.employee?.photo_base64 || record.employee?.photo || record.employee?.photo_url;
    if (directPhoto) return directPhoto;

    // Find matched employee using multiple ID fields
    const matchedEmployee = employees.find((emp) =>
      emp.id === record.employee_id ||
      emp.employee_id === record.employee_id ||
      emp.id === record.entity_id ||
      emp.employee_id === record.entity_id ||
      (record.employee?.employee_code && emp.employee_code === record.employee.employee_code) ||
      (record.employee?.full_name && emp.full_name === record.employee.full_name)
    );

    const employeePhoto = matchedEmployee?.photo_base64 || matchedEmployee?.photo || matchedEmployee?.photo_url;
    
    // Return photo if found, otherwise return null for fallback
    return employeePhoto || null;
  };

  useEffect(() => {
    setRecordsCurrentPage(1);
  }, [recordsSearchText, recordsDepartmentFilter, recordsDateRange, activeTab]);

  useEffect(() => {
    if (!isAlertSidebarOpen) {
      setIsTabDropdownOpen(false);
    }
  }, [isAlertSidebarOpen]);

  useEffect(() => {
    if (!isTabDropdownOpen) {
      return undefined;
    }

    const handleOutsideClick = (event) => {
      if (tabDropdownRef.current && !tabDropdownRef.current.contains(event.target)) {
        setIsTabDropdownOpen(false);
      }
    };

    const handleEscape = (event) => {
      if (event.key === 'Escape') {
        setIsTabDropdownOpen(false);
      }
    };

    document.addEventListener('mousedown', handleOutsideClick);
    document.addEventListener('keydown', handleEscape);

    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isTabDropdownOpen]);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[28.5714rem] bg-white/50 rounded-xl border border-ink-100 shadow-inner">
        <Loader size="large" text="Fetching employee records..." />
      </div>
    );
  }

  const canDownload =
    (activeTab === 'list' && employees.length > 0) ||
    (activeTab === 'analytics' && employees.length > 0) ||
    activeTab === 'logs' ||
    activeTab === 'records' ||
    (activeTab === 'calendar' && employees.length > 0) ||
    activeTab === 'departments' ||
    activeTab === 'shifts';




  return (
    <div className="w-full space-y-4 pb-16">
      <EmployeeAccessModal
        employee={accessEmployee}
        onClose={() => setAccessEmployee(null)}
        onSaved={() => fetchEmployees(true)}
      />
      {/* Employee Directory Header */}
      <div className="ah-card overflow-visible relative">
        <div className="px-4 py-3.5 sm:px-5 sm:py-4 flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between relative z-30">
          <div className="min-w-0">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 ring-1 ring-inset ring-brand-100">
                <Users className="w-[1.2857rem] h-[1.2857rem] text-brand-700" />
              </span>
              <h2 className="font-display text-lg sm:text-xl font-bold tracking-tight text-fg">
                Employees
              </h2>
              <span className="hidden sm:inline-flex items-center rounded-full bg-ink-100 px-2.5 py-0.5 text-xs font-semibold text-fg-muted">
                {employees.length} total
              </span>
            </div>
            <p className="mt-1 text-xs sm:text-sm text-ink-600">
              Add and manage your team, and see who came to work and when.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 xl:gap-3 w-full xl:w-auto">
            <div className="flex items-center gap-2">
              <button
                onClick={handleCreateEmployee}
                data-help-target="employees.add"
                className="ah-btn ah-btn-primary ah-btn-sm"
                title="Add Employee"
                aria-label="Add Employee"
              >
                <UserPlus className="w-4 h-4" />
                <span className="hidden sm:inline">Add employee</span>
              </button>

              {canDownload && (
                <button
                  onClick={handleDownloadClick}
                  className="ah-btn ah-btn-secondary ah-btn-sm w-9 px-0"
                  title="Download"
                  aria-label="Download"
                >
                  <Download className="w-4 h-4" />
                </button>
              )}
            </div>

            {isAlertSidebarOpen ? (
              <div className="flex items-center gap-2">
                <div ref={tabDropdownRef} className="relative">
                <button
                  onClick={() => setIsTabDropdownOpen((prev) => !prev)}
                  className="ah-btn ah-btn-secondary ah-btn-sm"
                >
                  <MoreHorizontal className="w-4 h-4" />
                  <span>{activeTabMeta.label}</span>
                  <ChevronDown className="w-4 h-4" />
                </button>

                {isTabDropdownOpen && (
                  <div className="absolute right-0 mt-2 w-44 rounded-lg border border-ink-200 bg-white p-1 shadow-lg z-50">
                    {employeeTabs.map((tab) => {
                      const Icon = tab.icon;
                      return (
                        <button
                          key={tab.id}
                          onClick={() => {
                            setActiveTab(tab.id);
                            setIsTabDropdownOpen(false);
                          }}
                          className={`w-full rounded-md px-3 py-2 text-left text-xs font-semibold transition-all flex items-center gap-2 ${activeTab === tab.id
                            ? 'bg-brand-50 text-brand-700'
                            : 'text-ink-600 hover:text-brand-600 hover:bg-ink-100'
                            }`}
                        >
                          <Icon className="w-3.5 h-3.5" />
                          {tab.label}
                        </button>
                      );
                    })}
                  </div>
                )}
                </div>
              </div>
            ) : (
              <div className="ah-segmented overflow-x-auto no-scrollbar max-w-full">
                {employeeTabs.map((tab) => {
                  const Icon = tab.icon;
                  return (
                    <button
                      key={tab.id}
                      onClick={() => setActiveTab(tab.id)}
                      className={`ah-segment ${activeTab === tab.id
                        ? 'ah-segment-active'
                        : 'ah-segment-idle'
                        }`}
                    >
                      <Icon className="w-3.5 h-3.5" />
                      {tab.label}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>

      {activeTab === 'onboarding' && (
        <OnboardingQueue key={organizationId} organizationId={organizationId} onApproved={() => fetchEmployees(true)} />
      )}

      {activeTab === 'analytics' && (
        <div ref={analyticsRef}>
          <EmployeeAnalytics
            employees={employees}
            organizationId={organizationId}
          />
        </div>
      )}

      {activeTab === 'logs' && (
        <div className="ah-card p-4">
          <EmployeeAttendanceLogs
            employees={employees}
            organizationId={organizationId}
            onEmployeeClick={(employeeId) => {
              setSelectedCalendarEmployee(employeeId);
              setActiveTab('calendar');
            }}
          />
        </div>
      )}

      {activeTab === 'records' && (
        <div className="space-y-6">
          {/* Monthly Attendance Records Table */}
          <div className="ah-card">
            {/* Title and Filters in one line */}
            <div className="p-4 border-b border-line flex flex-wrap gap-3 items-center justify-between">
              <div className="flex flex-wrap items-center gap-3">
                <h3 className="ah-section-title whitespace-nowrap">Monthly Attendance Records</h3>
                <Input
                  prefix={<span><LuSearch className="ah-icon" aria-hidden="true" /></span>}
                  placeholder="Search by name or code..."
                  value={recordsSearchText}
                  onChange={e => setRecordsSearchText(e.target.value)}
                  className="max-w-xs text-sm"
                  size="small"
                />
                <DatePicker.RangePicker
                  value={recordsDateRange}
                  onChange={(dates) => {
                    if (dates && dates[0] && dates[1]) {
                      // Validate that start date is before or equal to end date
                      if (dates[0].isAfter(dates[1])) {
                        showError('Start date must be before or equal to end date');
                        return;
                      }
                      setRecordsDateRange(dates);
                    }
                  }}
                  size="small"
                  className="w-64"
                />
                <Select
                  placeholder="Select Department"
                  value={recordsDepartmentFilter}
                  onSelect={setRecordsDepartmentFilter}
                  className="min-w-[10.7143rem]"
                  size="small"
                >
                  <Select.Option value="all">All Departments</Select.Option>
                  {departments.map(dept => (
                    <Select.Option key={dept.id} value={dept.id}>{dept.name}</Select.Option>
                  ))}
                </Select>
              </div>
              <button
                onClick={fetchAttendanceRecords}
                className="ah-btn ah-btn-ghost ah-btn-sm"
              >
                <LuRefreshCw className="ah-icon" aria-hidden="true" /> Refresh
              </button>
            </div>

            {loadingAttendance ? (
              <div className="flex items-center justify-center py-12">
                <Loader />
              </div>
            ) : attendanceRecords.length === 0 ? (
              <div className="text-center py-14 px-6">
                <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center text-2xl"><LuBarChart3 className="ah-icon" aria-hidden="true" /></div>
                <h3 className="text-base font-semibold text-fg mb-1">No attendance records found</h3>
                <p className="text-sm text-fg-muted mb-5">Attendance data will appear here once employees check in</p>
              </div>
            ) : (
            <>
            <div ref={recordsWrap.ref} className={recordsWrap.className}>
                <table className="w-full">
                  <thead className="bg-surface-muted border-b border-line sticky top-0 z-10">
                    <tr>
                      <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                        #
                      </th>
                      <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                        Employee
                      </th>
                      <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                        Department
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-semibold text-ink-600 uppercase tracking-wider">
                        Days Present
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-semibold text-ink-600 uppercase tracking-wider">
                        Days Absent
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-semibold text-ink-600 uppercase tracking-wider">
                        Days on Leave
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-semibold text-ink-600 uppercase tracking-wider">
                        Average Hours per Day
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-semibold text-ink-600 uppercase tracking-wider">
                        Attendance Rate
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-ink-100">
                    {paginatedAttendanceRecords.map((record, index) => (
                      <tr
                        key={record.entity_id }
                        className="hover:bg-ink-50/70 transition-colors cursor-pointer"
                        onClick={() => {
                          const employeeId = record.employee_id || record.entity_id || record.employee?.id;
                          console.log('Record clicked, employee ID:', employeeId, 'Record:', record);
                          setSelectedCalendarEmployee(employeeId);
                          setActiveTab('calendar');
                        }}
                        title="Click to view attendance calendar"
                      >
                        {(() => {
                          const recordPhoto = getAttendanceRecordEmployeePhoto(record);
                          const recordName = record.employee?.full_name || 'Employee';
                          return (
                            <>
                        <td className="px-4 py-3 text-sm font-medium text-ink-700">
                          {(recordsCurrentPage - 1) * recordsItemsPerPage + index + 1}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-3">
                              {recordPhoto ? (
                                <img
                                  src={recordPhoto}
                                  alt={recordName}
                                  className="w-10 h-10 rounded-full object-cover border border-white shadow-sm"
                                />
                              ) : (
                                <div className="w-10 h-10 bg-brand-600 rounded-full flex items-center justify-center text-white font-bold text-sm">
                                  {recordName.split(' ').map(n => n[0]).join('').substring(0, 2).toUpperCase()}
                                </div>
                              )}
                            <div>
                              <div className="font-semibold text-ink-900 text-sm">{recordName}</div>
                              <div className="text-xs text-ink-500">{record.employee?.employee_code || 'No Code'}</div>
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3 text-sm text-ink-700">
                          {record.employee?.department?.name || 'N/A'}
                        </td>
                        <td className="px-4 py-3 text-center">
                          <span className="px-3 py-1 bg-green-100 text-green-700 rounded-full text-sm font-semibold">
                            {record.present_days}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <span className="px-3 py-1 bg-red-100 text-red-700 rounded-full text-sm font-semibold">
                            {record.absent_days}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <span className="px-3 py-1 bg-yellow-100 text-yellow-700 rounded-full text-sm font-semibold">
                            {record.leave_count}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-center text-sm font-semibold text-ink-900">
                          {record.avg_hours_per_day} hrs
                        </td>
                        <td className="px-4 py-3 text-center">
                          <div className="flex flex-col items-center">
                            <span className={`px-3 py-1 rounded-full text-sm font-semibold ${record.attendance_percentage >= 90
                              ? 'bg-green-100 text-green-700'
                              : record.attendance_percentage >= 75
                                ? 'bg-yellow-100 text-yellow-700'
                                : 'bg-red-100 text-red-700'
                              }`}>
                              {record.attendance_percentage}%
                            </span>
                          </div>
                        </td>
                            </>
                          );
                        })()}
                      </tr>
                    ))}
                  </tbody>
                </table>
            </div>
            <PaginationBar
              page={recordsCurrentPage}
              pageSize={recordsItemsPerPage}
              total={attendanceRecords.length}
              onPageChange={setRecordsCurrentPage}
              onPageSizeChange={(size) => { setRecordsItemsPerPage(size); setRecordsCurrentPage(1); }}
              itemLabel="records"
            />
            </>
            )}
          </div>


        </div>
      )}

      {activeTab === 'list' && (
        <>
          {/* Search and Filters */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="relative w-full md:max-w-sm">
              <Search className="w-4 h-4 text-ink-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                placeholder="Search by name, code, or phone..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="w-full pl-9 pr-3 py-2 border border-ink-300 rounded-lg bg-white text-sm text-ink-700 focus:ring-2 focus:ring-brand-500 focus:border-transparent"
              />
            </div>
            <div className="flex items-center justify-start md:justify-end">
              <div className="min-w-[17.1429rem]">
                <Select
                  value={filterStatus}
                  onChange={setFilterStatus}
                  suffixIcon={<ChevronDown className="w-4 h-4 text-ink-500" />}
                  className="w-full"
                  size="middle"
                >
                  <Option value="all">
                    <span className="inline-flex items-center gap-2">
                      <ListFilter className="w-4 h-4 text-ink-500" />
                      All ({employees.length})
                    </span>
                  </Option>
                  <Option value="active">
                    <span className="inline-flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-green-600" />
                      Active ({activeEmployeesCount})
                    </span>
                  </Option>
                  <Option value="inactive">
                    <span className="inline-flex items-center gap-2">
                      <XCircle className="w-4 h-4 text-orange-600" />
                      Inactive ({inactiveEmployeesCount})
                    </span>
                  </Option>
                </Select>
              </div>
            </div>
          </div>

          {/* Employees Table */}
          {filteredEmployees.length === 0 ? (
            <div className="ah-card text-center py-14 px-6">
              <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center text-2xl"><LuUsers className="ah-icon" aria-hidden="true" /></div>
              <h3 className="text-base font-semibold text-fg mb-1">No employees found</h3>
              <p className="text-sm text-fg-muted mb-5">
                {searchTerm || filterStatus !== 'all'
                  ? 'Try adjusting your search or filters'
                  : 'Get started by adding your first employee'}
              </p>
              {!searchTerm && filterStatus === 'all' && (
                <button
                  onClick={handleCreateEmployee}
                  className="px-6 py-3 bg-brand-600 text-white font-semibold rounded-lg hover:shadow-lg transition-all"
                >
                  <LuPlus className="ah-icon" aria-hidden="true" /> Add Employee
                </button>
              )}
            </div>
          ) : (
            <div className="ah-card">
            {/* Mobile card list */}
            <div className="divide-y divide-line md:hidden">
              {paginatedEmployees.map((employee) => {
                const photoSrc = employee.photo_base64
                  ? (employee.photo_base64.startsWith('data:') ? employee.photo_base64 : `data:image/jpeg;base64,${employee.photo_base64}`)
                  : (employee.photo || employee.photo_url);
                return (
                  <div key={employee.id} className="p-3.5 space-y-2.5">
                    <div className="flex items-start gap-3">
                      {photoSrc ? (
                        <img src={photoSrc} alt={employee.full_name} className="w-10 h-10 shrink-0 rounded-full object-cover border border-white shadow-sm" />
                      ) : (
                        <div className="w-10 h-10 shrink-0 bg-brand-600 rounded-full flex items-center justify-center text-white font-bold">
                          {employee.full_name?.charAt(0).toUpperCase()}
                        </div>
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-start justify-between gap-2">
                          <p className="font-semibold text-fg truncate">{employee.full_name}</p>
                          <button
                            type="button"
                            onClick={() => handleToggleStatus(employee)}
                            className={`shrink-0 px-2.5 py-0.5 rounded-full text-[0.7857rem] font-semibold inline-flex items-center gap-1 ${
                              employee.is_active ? 'bg-green-100 text-green-700' : 'bg-orange-100 text-orange-700'
                            }`}
                          >
                            {employee.is_active ? <CheckCircle2 className="w-3 h-3" /> : <XCircle className="w-3 h-3" />}
                            {employee.is_active ? 'Active' : 'Inactive'}
                          </button>
                        </div>
                        <p className="mt-0.5 font-mono text-xs font-semibold text-brand-600 truncate">{employee.employee_code}</p>
                        <FaceStatusBadge entity={employee} onRetry={handleRetryEnrollment} retrying={retryingId === employee.id} />
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-fg-muted">
                      <div className="min-w-0 space-x-2 truncate">
                        <span>{employee.phone_number || 'No phone'}</span>
                        {employee.designation && <span>· {employee.designation}</span>}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => setAccessEmployee(employee)}
                          title="Sign-in access"
                          aria-label="Sign-in access"
                          className="w-8 h-8 inline-flex items-center justify-center bg-ink-50 text-ink-700 rounded-lg hover:bg-ink-100"
                        >
                          <KeyRound className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleEditEmployee(employee)}
                          title="Edit employee"
                          aria-label="Edit employee"
                          className="w-8 h-8 inline-flex items-center justify-center bg-brand-50 text-brand-600 rounded-lg hover:bg-brand-100"
                        >
                          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                          </svg>
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteEmployee(employee.id, employee.full_name)}
                          title="Delete employee"
                          aria-label="Delete employee"
                          className="w-8 h-8 inline-flex items-center justify-center bg-red-50 text-red-600 rounded-lg hover:bg-red-100"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Desktop table */}
            <div ref={listWrap.ref} className={`hidden md:block ${listWrap.className}`}>
              <table className="w-full">
                <thead className="bg-surface-muted border-b border-line sticky top-0 z-10">
                  <tr>
                    <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                      S.No
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                      Employee
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                      Code
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                      Contact
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                      Designation
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                      Type
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap">
                      Status
                    </th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-ink-600 uppercase tracking-wider">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100">
                  {paginatedEmployees.map((employee, index) => (
                    <tr key={employee.id} className="hover:bg-ink-50/70 transition-colors">
                      <td className="px-4 py-4 text-sm font-medium text-ink-700">
                        {(currentPage - 1) * itemsPerPage + index + 1}
                      </td>
                      <td className="px-4 py-4">
                        <div className="flex items-center gap-3">
                          {employee.photo_base64 || employee.photo || employee.photo_url ? (
                            <img
                              src={
                                employee.photo_base64
                                  ? (employee.photo_base64.startsWith('data:')
                                      ? employee.photo_base64
                                      : `data:image/jpeg;base64,${employee.photo_base64}`)
                                  : (employee.photo || employee.photo_url)
                              }
                              alt={employee.full_name}
                              className="w-10 h-10 rounded-full object-cover border border-white shadow-sm"
                            />
                          ) : (
                            <div className="w-10 h-10 bg-brand-600 rounded-full flex items-center justify-center text-white font-bold">
                              {employee.full_name?.charAt(0).toUpperCase()}
                            </div>
                          )}
                          <div>
                            <div className="font-semibold text-ink-900">{employee.full_name}</div>
                            <FaceStatusBadge entity={employee} onRetry={handleRetryEnrollment} retrying={retryingId === employee.id} />
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-4">
                        <span className="font-mono text-sm font-semibold text-brand-600">
                          {employee.employee_code}
                        </span>
                      </td>
                      <td className="px-4 py-4 text-sm text-ink-700">
                        {employee.phone_number || 'N/A'}
                      </td>
                      <td className="px-4 py-4 text-sm text-ink-700">
                        {employee.designation || 'N/A'}
                      </td>
                      <td className="px-4 py-4">
                        <span className="px-3 py-1 bg-ink-100 text-ink-700 rounded-full text-xs font-semibold">
                          {employee.employment_type?.replace('_', ' ').toUpperCase() || 'N/A'}
                        </span>
                      </td>
                      <td className="px-4 py-4">
                        <button
                          onClick={() => handleToggleStatus(employee)}
                          className={`px-3 py-1 rounded-full text-xs font-semibold cursor-pointer transition-all inline-flex items-center gap-1.5 ${employee.is_active
                            ? 'bg-green-100 text-green-700 hover:bg-green-200'
                            : 'bg-orange-100 text-orange-700 hover:bg-orange-200'
                            }`}
                        >
                          {employee.is_active ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
                          {employee.is_active ? 'Active' : 'Inactive'}
                        </button>
                      </td>
                      <td className="px-4 py-4 text-right">
                        <div className="flex justify-end gap-2">
                          <button
                            onClick={() => setAccessEmployee(employee)}
                            title="Sign-in access"
                            aria-label="Sign-in access"
                            className="w-9 h-9 inline-flex items-center justify-center bg-ink-50 text-ink-700 rounded-lg hover:bg-ink-100 transition-all"
                          >
                            <KeyRound className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => handleEditEmployee(employee)}
                            title="Edit employee"
                            aria-label="Edit employee"
                            className="w-9 h-9 inline-flex items-center justify-center bg-brand-50 text-brand-600 rounded-lg hover:bg-brand-100 transition-all"
                          >
                            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                            </svg>
                          </button>
                          <button
                            onClick={() => handleDeleteEmployee(employee.id, employee.full_name)}
                            title="Delete employee"
                            aria-label="Delete employee"
                            className="w-9 h-9 inline-flex items-center justify-center bg-red-50 text-red-600 rounded-lg hover:bg-red-100 transition-all"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <PaginationBar
              page={currentPage}
              pageSize={itemsPerPage}
              total={filteredEmployees.length}
              onPageChange={setCurrentPage}
              onPageSizeChange={(size) => { setItemsPerPage(size); setCurrentPage(1); }}
              itemLabel="employees"
            />
            </div>
          )}

          {/* Create/Edit Modal */}
          <Modal
            title={
              <div className="py-1">
                <div className="font-display text-xl font-bold text-fg leading-tight">
                  {editingEmployee ? 'Edit Employee' : 'Add a New Employee'} <HelpLink className="ml-1 align-middle" />
                </div>
                {!editingEmployee && (
                  <p className="text-sm text-ink-500 mt-2">
                    Fill in the employee details below. All fields marked <span className="text-red-500 font-semibold">*</span> are required.
                  </p>
                )}
              </div>
            }
            open={showModal}
            onCancel={() => {
              setShowModal(false);
              setEmployeePhoto(null);
              setShowWebcam(false);
              resetFaceAngles();
              setIsCreateFormComplete(false);
              form.resetFields();
            }}
            footer={null}
            width={735}
          >
            <Form
              form={form}
              layout="vertical"
              onFinish={handleSubmit}
              className="mt-4"
              onValuesChange={(_, allValues) => updateCreateFormCompleteness(allValues, employeePhoto)}
            >
              <div className="grid grid-cols-1 lg:grid-cols-[1.35fr_1fr] gap-6">
                <div className="rounded-xl border border-ink-200 p-5">
                  <h3 className="text-[1.0714rem] font-semibold text-fg mb-4">Employee details</h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <Form.Item
                      name="full_name"
                      label="Full Name"
                      rules={[{ required: !editingEmployee, message: 'Please enter full name' }]}
                    >
                      <Input placeholder="Full name" />
                    </Form.Item>

                    <Form.Item
                      name="phone_number"
                      label="Phone Number"
                      rules={[{ required: !editingEmployee, message: 'Please enter phone number' }]}
                    >
                      <Input placeholder="e.g. 9876543210" />
                    </Form.Item>

                    <Form.Item
                      name="gender"
                      label="Gender"
                      rules={[{ required: !editingEmployee, message: 'Please select gender' }]}
                    >
                      <Select placeholder="Choose one">
                        <Option value={GENDER_OPTIONS.MALE}>Male</Option>
                        <Option value={GENDER_OPTIONS.FEMALE}>Female</Option>
                        <Option value={GENDER_OPTIONS.OTHER}>Other</Option>
                      </Select>
                    </Form.Item>

                    <Form.Item
                      name="date_of_birth"
                      label="Date of Birth"
                      rules={[{ required: !editingEmployee, message: 'Please select date of birth' }]}
                    >
                      <DatePicker className="w-full" format="YYYY-MM-DD" />
                    </Form.Item>

                    <Form.Item
                      name="designation"
                      label="Job Title"
                      rules={[{ required: !editingEmployee, message: 'Please enter their job title' }]}
                    >
                      <Input placeholder="e.g. Accountant" />
                    </Form.Item>

                    <Form.Item
                      name="employment_type"
                      label="Employment Type"
                      rules={[{ required: !editingEmployee, message: 'Please select employment type' }]}
                    >
                      <Select placeholder="Choose one">
                        <Option value={EMPLOYMENT_TYPES.FULL_TIME}>Full Time</Option>
                        <Option value={EMPLOYMENT_TYPES.PART_TIME}>Part Time</Option>
                        <Option value={EMPLOYMENT_TYPES.CONTRACT}>Contract</Option>
                        <Option value={EMPLOYMENT_TYPES.INTERN}>Intern</Option>
                      </Select>
                    </Form.Item>

                    <Form.Item
                      name="department_id"
                      label="Department"
                      rules={[{ required: !editingEmployee, message: 'Please select department' }]}
                    >
                      <Select placeholder="Choose a department" allowClear>
                        {departments.map((d) => (
                          <Option key={d.id} value={d.id}>{d.name || d.department_name}{d.code ? ` — ${d.code}` : ''}</Option>
                        ))}
                      </Select>
                    </Form.Item>

                    <Form.Item
                      name="joining_date"
                      label="Joining Date"
                      rules={[{ required: !editingEmployee, message: 'Please select joining date' }]}
                    >
                      <DatePicker className="w-full" format="YYYY-MM-DD" />
                    </Form.Item>

                    <Form.Item
                      name="shift_id"
                      label="Work Shift"
                      className="md:col-span-2"
                      rules={[{ required: !editingEmployee, message: 'Please select shift' }]}
                    >
                      <Select placeholder="Choose a shift" allowClear>
                        {shifts.map((s) => (
                          <Option key={s.id} value={s.id}>{s.shift_name || s.name} {s.start_time ? `(${s.start_time} - ${s.end_time})` : ''}</Option>
                        ))}
                      </Select>
                    </Form.Item>

                    <Form.Item
                      name="address"
                      label="Address"
                      className="md:col-span-2"
                      rules={[{ required: !editingEmployee, message: 'Please enter address' }]}
                    >
                      <TextArea rows={4} placeholder="Enter full address" />
                    </Form.Item>

                    {editingEmployee && (
                      <Form.Item
                        name="is_active"
                        label="Currently working here"
                        valuePropName="checked"
                        className="md:col-span-2"
                      >
                        <Switch />
                      </Form.Item>
                    )}
                  </div>
                </div>

                <div className="rounded-xl border border-ink-200 p-5 h-fit">
                  <h3 className="text-[1.0714rem] font-semibold text-fg mb-1">Photo</h3>
                  <p className="text-xs text-ink-500 mb-4">Use a clear photo of the person looking straight at the camera. The cameras use it to recognise them for attendance.</p>

                  <div className="space-y-4">
                    <input
                      type="file"
                      accept="image/*"
                      onChange={handleFileUpload}
                      className="block w-full text-sm text-ink-700 file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border file:border-ink-300 file:bg-white file:text-ink-800"
                    />

                    <div className="w-full block mt-1">
                      <div className="w-full px-5 py-3 bg-white border border-ink-200 rounded-xl text-center text-sm text-ink-700 hover:shadow-sm">
                        <LuFolder className="ah-icon" aria-hidden="true" /> Upload Photo
                      </div>
                    </div>

                    {!showWebcam && (
                      <button
                        type="button"
                        onClick={() => {
                          setShowAngleCapture(false);
                          setShowWebcam(true);
                        }}
                        className="w-full px-5 py-3 bg-brand-600 hover:brightness-95 text-white font-semibold rounded-xl transition-all duration-300"
                      >
                        Take a Photo
                      </button>
                    )}

                    {showWebcam && (
                      <div className="pt-1 flex justify-start">
                        <button
                          type="button"
                          onClick={() => setShowWebcam(false)}
                          className="flex items-center gap-2 px-5 py-2.5 text-ink-600 hover:text-ink-800 hover:bg-ink-100 rounded-lg transition-all duration-300"
                        >
                          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.5 19.5 3 12l7.5-7.5" />
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 12h18" />
                          </svg>
                          Back
                        </button>
                      </div>
                    )}
                  </div>

                  {showWebcam && (
                    <div className="mt-4">
                      <WebcamCapture
                        faceCrop
                        onImageCapture={(base64) => {
                          setEmployeePhoto(base64);
                          setShowWebcam(false);
                          success('Photo taken');
                        }}
                      />
                    </div>
                  )}

                  {employeePhoto && (
                    <div className="mt-4 bg-brand-50 rounded-lg p-4 border border-green-200">
                      <div className="mb-3 flex items-center gap-2">
                        <span className="text-2xl"><LuCheckCircle2 className="ah-icon" aria-hidden="true" /></span>
                        <p className="text-green-700 font-semibold">Photo taken. Looks good.</p>
                      </div>
                      <img
                        src={toDataUrl(employeePhoto)}
                        alt="Employee"
                        className="mx-auto h-56 aspect-[7/9] object-cover rounded-lg"
                      />
                    </div>
                  )}

                  {employeePhoto && (
                    <div className="mt-4 rounded-lg border border-ink-200 p-4">
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <h4 className="text-sm font-semibold text-fg">
                            Face angles <span className="font-normal text-ink-500">(recommended)</span>
                          </h4>
                          <p className="mt-0.5 text-xs text-ink-500">
                            Four more views, turned left and right and chin up and down, so the cameras
                            recognise this person with their head turned or while walking.
                            {editingEmployee && ' Angles saved earlier are kept unless you take new ones.'}
                          </p>
                        </div>
                        {Object.keys(faceAngles).length > 0 && !showAngleCapture && (
                          <span className="shrink-0 rounded-full bg-green-50 px-2 py-0.5 text-xs font-semibold text-green-700 border border-green-200">
                            {Object.keys(faceAngles).length} of {ANGLE_STEPS.length}
                          </span>
                        )}
                      </div>

                      {showAngleCapture ? (
                        <div className="mt-3">
                          <FaceAngleCapture
                            straightPhoto={employeePhoto}
                            value={faceAngles}
                            onChange={setFaceAngles}
                            onDone={() => setShowAngleCapture(false)}
                          />
                        </div>
                      ) : (
                        <>
                          {loadingEditDetails && (
                            <p className="mt-2 text-xs text-ink-500">Loading saved face angles…</p>
                          )}
                          {Object.keys(faceAngles).length > 0 && (
                            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
                              {ANGLE_STEPS.filter((s) => faceAngles[s.key]).map((s) => (
                                <figure key={s.key} className="text-center">
                                  <img src={toDataUrl(faceAngles[s.key].image)} alt={s.title} className="mx-auto h-16 aspect-[7/9] rounded object-cover" />
                                  <figcaption className="mt-1 text-[0.7857rem] text-ink-500">{s.title}</figcaption>
                                </figure>
                              ))}
                            </div>
                          )}
                          <button
                            type="button"
                            disabled={loadingEditDetails}
                            onClick={() => {
                              setShowWebcam(false);
                              setShowAngleCapture(true);
                            }}
                            className="mt-3 w-full ah-btn ah-btn-secondary ah-btn-sm disabled:opacity-50"
                          >
                            <ScanFace className="w-4 h-4" />
                            {Object.keys(faceAngles).length > 0 ? 'Change face angles' : 'Add face angles'}
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </div>
              </div>

              <div className="flex justify-end gap-3 mt-6 pt-6 border-t">
                <button
                  type="button"
                  onClick={() => {
                    setShowModal(false);
                    setEmployeePhoto(null);
                    setShowWebcam(false);
                    resetFaceAngles();
                    setIsCreateFormComplete(false);
                    form.resetFields();
                  }}
                  className="px-6 py-2 bg-brand-100 text-ink-700 rounded-lg hover:bg-ink-200 transition-all font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={loadingEditDetails || (!editingEmployee && (!isCreateFormComplete || !employeePhoto))}
                  className={`px-6 py-2 rounded-lg transition-all font-semibold ${
                    loadingEditDetails || (!editingEmployee && (!isCreateFormComplete || !employeePhoto))
                      ? 'bg-ink-300 text-ink-500 cursor-not-allowed'
                      : 'bg-brand-600 text-white hover:shadow-lg'
                  }`}
                  onClick={() => {
                    submitTriggeredByButton.current = true;
                    form.submit();
                  }}
                >
                  {editingEmployee ? 'Save Changes' : 'Add Employee'}
                </button>
              </div>
            </Form>
          </Modal>
        </>
      )}

      {activeTab === 'calendar' && (
        <div ref={calendarRef} className="ah-card p-4">
          <EmployeeAttendanceCalendar
            employees={employees}
            selectedEmployeeId={selectedCalendarEmployee}
            organizationId={organizationId}
          />
        </div>
      )}

      {activeTab === 'departments' && (
        <OrganizationDepartments
          organizationId={organizationId}
          organization={organization}
        />
      )}

      {activeTab === 'shifts' && (
        <OrganizationShifts
          organizationId={organizationId}
          organization={organization}
        />
      )}
    </div>
  );
};

export default OrganizationEmployees;

