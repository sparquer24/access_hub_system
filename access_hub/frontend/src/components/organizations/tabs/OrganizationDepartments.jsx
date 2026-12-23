import React, { useState, useEffect, useCallback } from 'react';
import { Modal, Form, Input, Switch } from 'antd';
import { Edit, Trash2 } from 'lucide-react';
import { departmentsService } from '../../../services/organizationsService';
import Loader from '../../common/Loader';
import { useToast } from '../../../contexts/ToastContext';
import { useHelpFocus } from '../../help/HelpContext';
import { HelpLink } from '../../help/HelpButton';
import { Plus as LuPlus, Tag as LuTag } from 'lucide-react';
import PaginationBar from '../../common/PaginationBar';
import usePagination from '../../common/usePagination';
import useStickyTableHead from '../../common/useStickyTableHead';

const OrganizationDepartments = ({ organizationId, organization }) => {
  const [departments, setDepartments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [editing, setEditing] = useState(null);
  useHelpFocus('departments.editor', showModal, { editing: Boolean(editing) });
  const [form] = Form.useForm();
  const { success, error: showError } = useToast();

  const fetchDepartments = useCallback(async () => {
    try {
      setLoading(true);
      const resp = await departmentsService.list({ organization_id: organizationId, per_page: 200 });
      setDepartments(resp.data?.items || resp.data || []);
    } catch (err) {
      console.error('Error fetching departments:', err);
      showError(err.response?.data?.message || 'Failed to load departments');
    } finally {
      setLoading(false);
    }
  }, [organizationId, showError]);

  useEffect(() => {
    fetchDepartments();
  }, [fetchDepartments]);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    setShowModal(true);
  };

  const openEdit = (dept) => {
    setEditing(dept);
    form.setFieldsValue({
      name: dept.name,
      code: dept.code,
      description: dept.description,
      is_active: dept.is_active
    });
    setShowModal(true);
  };

  const handleDelete = async (dept) => {
    if (!window.confirm(`Delete department "${dept.name}"?`)) return;
    try {
      await departmentsService.delete(dept.id, false);
      success('Successfully deleted');
      fetchDepartments();
    } catch (err) {
      console.error(err);
      showError(err.response?.data?.message || 'Failed to delete department');
    }
  };

  const handleSubmit = async (values) => {
    try {
      if (editing) {
        const payload = {
          name: values.name,
          description: values.description,
          is_active: values.is_active,
        };
        await departmentsService.update(editing.id, payload);
        success('Successfully updated');
      } else {
        const payload = {
          organization_id: organizationId,
          name: values.name,
          code: values.code || values.name.toUpperCase().replace(/\s+/g, '_').substring(0, 50),
          description: values.description,
        };
        await departmentsService.create(payload);
        success('Successfully created');
      }
      setShowModal(false);
      form.resetFields();
      fetchDepartments();
    } catch (err) {
      console.error(err);
      showError(err.response?.data?.message || 'Failed to save department');
    }
  };

  const toggleStatus = async (dept) => {
    try {
      await departmentsService.update(dept.id, { is_active: !dept.is_active });
      success(dept.is_active ? 'Successfully disabled' : 'Successfully enabled');
      fetchDepartments();
    } catch (err) {
      console.error(err);
      showError(err.response?.data?.message || 'Failed to update status');
    }
  };

  const { page, setPage, pageSize, setPageSize, total, offset, pageItems } = usePagination(departments, { initialPageSize: 25 });
  const tableWrap = useStickyTableHead();

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <div>
          <h2 className="text-2xl font-bold">Departments</h2>
        </div>
        <button onClick={openCreate} data-help-target="departments.add" className="px-4 py-2 bg-brand-600 text-white rounded-lg"><LuPlus className="ah-icon" aria-hidden="true" /> Create Department</button>
      </div>

      {loading ? (
        <div className="flex justify-center p-12">
          <Loader />
        </div>
      ) : departments.length === 0 ? (
        <div className="ah-card text-center py-14 px-6">
          <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center text-2xl"><LuTag className="ah-icon" aria-hidden="true" /></div>
          <h3 className="text-xl font-bold">No departments</h3>
          <p className="text-ink-600">Create a department to get started</p>
        </div>
      ) : (
        <div className="ah-card">
          <div ref={tableWrap.ref} className={tableWrap.className}>
            <table className="w-full">
            <thead className="bg-surface-muted border-b border-line">
              <tr>
                <th className="px-4 py-3 text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap text-left">#</th>
                <th className="px-4 py-3 text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap text-left">Name</th>
                <th className="px-4 py-3 text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap text-left">Code</th>
                <th className="px-4 py-3 text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap text-left">Status</th>
                <th className="px-4 py-3 text-xs font-semibold text-fg-subtle uppercase tracking-wider whitespace-nowrap text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {pageItems.map((d, index) => (
                <tr key={d.id} className="hover:bg-ink-50/70">
                  <td className="px-4 py-4">{offset + index + 1}</td>
                  <td className="px-6 py-4">{d.name}</td>
                  <td className="px-6 py-4">{d.code || '-'}</td>
                  <td className="px-6 py-4">
                    <button onClick={() => toggleStatus(d)} className={`px-3 py-1 rounded-full text-sm ${d.is_active ? 'bg-green-100 text-green-700' : 'bg-orange-100 text-orange-700'}`}>
                      {d.is_active ? 'Active' : 'Inactive'}
                    </button>
                  </td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-3">
                      <button onClick={() => openEdit(d)} title="Edit" className="w-8 h-8 inline-flex items-center justify-center bg-brand-50 text-brand-600 rounded hover:bg-brand-100 transition-all">
                        <Edit className="w-4 h-4" />
                      </button>
                      <button onClick={() => handleDelete(d)} title="Delete" className="w-8 h-8 inline-flex items-center justify-center bg-red-50 text-red-600 rounded hover:bg-red-100 transition-all">
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          <PaginationBar page={page} pageSize={pageSize} total={total} onPageChange={setPage} onPageSizeChange={setPageSize} itemLabel="departments" />
        </div>
      )}

      <Modal
        title={<div className="flex items-center gap-2 text-lg font-bold">{editing ? 'Edit Department' : 'Create Department'}<HelpLink /></div>}
        open={showModal}
        onCancel={() => { setShowModal(false); form.resetFields(); }}
        footer={null}
      >
        <Form form={form} layout="vertical" onFinish={handleSubmit}>
          <Form.Item name="name" label="Department Name" rules={[{ required: true, message: 'Please enter name' }]}>
            <Input />
          </Form.Item>
          <Form.Item name="code" label="Department Code (optional)">
            <Input placeholder="Auto-generated if not provided" />
          </Form.Item>
          <Form.Item name="description" label="Description (optional)">
            <Input.TextArea placeholder="Enter department description" />
          </Form.Item>
          {editing && (
            <Form.Item name="is_active" label="Active" valuePropName="checked">
              <Switch defaultChecked />
            </Form.Item>
          )}

          <div className="flex justify-end gap-2 mt-4">
            <button type="button" onClick={() => { setShowModal(false); form.resetFields(); }} className="px-4 py-2 bg-brand-100 rounded">Cancel</button>
            <button type="submit" className="px-4 py-2 bg-brand-600 text-white rounded">Save</button>
          </div>
        </Form>
      </Modal>
    </div>
  );
};

export default OrganizationDepartments;
