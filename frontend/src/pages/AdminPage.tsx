import {
  AuditOutlined,
  BellOutlined,
  ExperimentOutlined,
  FilePdfOutlined,
  FileTextOutlined,
  FolderOutlined,
  InboxOutlined,
  ReloadOutlined,
  SafetyOutlined,
  SnippetsOutlined,
  TeamOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button, Card, Form, Input, Modal, Popconfirm, Select, Space, Switch, Table, Tabs, Tag,
  Typography, message,
} from "antd";
import { useState } from "react";
import apiClient from "../api/client";
import { downloadPdf } from "../api/download";
import { useAuthStore } from "../stores/authStore";
import ReportSettingsTab from "./admin/ReportSettingsTab";
import NotificationSettingsTab from "./admin/NotificationSettingsTab";

// Tab label with the icon and text kept as one tight group (small gap).
function TabLabel({ icon, text }: { icon: React.ReactNode; text: string }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
      {icon}
      {text}
    </span>
  );
}

const DEMO_STANDARDS = ["ISO9001", "ISO14001", "ISO17025", "ISO45001"];

function SeedDemoButton() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [standards, setStandards] = useState<string[]>([]);
  const seed = async () => {
    setLoading(true);
    try {
      const body = standards.length ? { standards } : {};
      const { data } = await apiClient.post("/admin/seed-demo/", body);
      message.success(`Generated ${data.demo_documents} demo documents across all workflow steps.`);
      setOpen(false);
      qc.clear();
    } catch {
      message.error("Generate failed (admin only).");
    } finally {
      setLoading(false);
    }
  };
  return (
    <>
      <Button icon={<ExperimentOutlined />} onClick={() => setOpen(true)}>
        Generate demo data
      </Button>
      <Modal
        open={open}
        title="Generate demo workflow data"
        onCancel={() => setOpen(false)}
        onOk={seed}
        okText="Generate"
        confirmLoading={loading}
      >
        <Typography.Paragraph type="secondary">
          Creates demo documents in each step (draft, in review, pending approval, rejected,
          published with pending acknowledgement, obsolete) plus a pending access request,
          for the selected ISO families. Use Reset to remove them.
        </Typography.Paragraph>
        <Select
          mode="multiple"
          allowClear
          style={{ width: "100%" }}
          placeholder="All ISO families"
          value={standards}
          onChange={setStandards}
          options={DEMO_STANDARDS.map((s) => ({ value: s, label: s }))}
        />
      </Modal>
    </>
  );
}

function ResetButton() {
  const qc = useQueryClient();
  const [loading, setLoading] = useState(false);
  const reset = async () => {
    setLoading(true);
    try {
      const { data } = await apiClient.post("/admin/reset/");
      message.success(`Reset done — ${data.documents} documents restored.`);
      qc.clear();
    } catch {
      message.error("Reset failed (admin only).");
    } finally {
      setLoading(false);
    }
  };
  return (
    <Popconfirm
      title="Reset to initial state?"
      description="Clears all acknowledgements, workflow changes, and test documents, then re-imports the original ISO documents. Users/roles are kept."
      okText="Reset"
      okButtonProps={{ danger: true }}
      onConfirm={reset}
    >
      <Button danger icon={<ReloadOutlined />} loading={loading}>
        Reset demo data
      </Button>
    </Popconfirm>
  );
}

function DeleteUserButton({ user, onDone }: { user: any; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState("");
  const del = async () => {
    try {
      await apiClient.delete(`/accounts/users/${user.id}/`);
      message.success(`User "${user.username}" deleted.`);
      setOpen(false);
      setConfirm("");
      onDone();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Delete failed.");
    }
  };
  return (
    <>
      <Button size="small" danger onClick={() => { setConfirm(""); setOpen(true); }}>
        Delete
      </Button>
      <Modal
        open={open}
        title={`Delete user "${user.username}"`}
        okText="Delete"
        okButtonProps={{ danger: true, disabled: confirm !== "delete" }}
        onOk={del}
        onCancel={() => setOpen(false)}
      >
        <Typography.Paragraph type="danger">
          This permanently removes the user account. Their authored documents are kept.
        </Typography.Paragraph>
        <Typography.Paragraph>
          Type <Typography.Text strong>delete</Typography.Text> to confirm:
        </Typography.Paragraph>
        <Input
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          placeholder="delete"
          onPressEnter={() => confirm === "delete" && del()}
        />
      </Modal>
    </>
  );
}

function UsersTab() {
  const qc = useQueryClient();
  const [editingRoles, setEditingRoles] = useState<any>(null);
  const [roleIds, setRoleIds] = useState<string[]>([]);
  const [editUser, setEditUser] = useState<any>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [form] = Form.useForm();
  const [editForm] = Form.useForm();

  const { data: users } = useQuery({
    queryKey: ["admin-users"],
    queryFn: async () => (await apiClient.get("/accounts/users/")).data,
  });
  const { data: roles } = useQuery({
    queryKey: ["admin-roles"],
    queryFn: async () => (await apiClient.get("/accounts/roles/")).data,
  });
  const { data: parties } = useQuery({
    queryKey: ["responsible-parties"],
    queryFn: async () => (await apiClient.get("/responsible-parties/")).data,
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-users"] });

  const saveRoles = async () => {
    await apiClient.put(`/accounts/users/${editingRoles.id}/roles/`, { roles: roleIds });
    message.success("Roles updated");
    setEditingRoles(null);
    refresh();
  };

  const openEditUser = (u: any) => {
    setEditUser(u);
    editForm.setFieldsValue({
      username: u.username, email: u.email,
      full_name_th: u.full_name_th, department: u.department,
      responsible_party: u.responsible_party ?? undefined,
    });
  };

  const saveUser = async () => {
    const v = await editForm.validateFields();
    try {
      await apiClient.patch(`/accounts/users/${editUser.id}/`, v);
      message.success("User updated");
      setEditUser(null);
      refresh();
    } catch (e: any) {
      const d = e?.response?.data;
      message.error(d?.username?.[0] || d?.detail || "Update failed (username may be taken).");
    }
  };

  const toggleActive = async (u: any, active: boolean) => {
    try {
      await apiClient.patch(`/accounts/users/${u.id}/`, { is_active: active });
      message.success(`${u.username} ${active ? "enabled" : "disabled"}.`);
      refresh();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Update failed.");
    }
  };

  const resetPassword = async (u: any) => {
    try {
      const { data } = await apiClient.post(`/accounts/users/${u.id}/reset-password/`);
      Modal.success({
        title: `Password reset — ${data.username}`,
        content: `New (default) password: ${data.password}`,
      });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Reset failed.");
    }
  };

  const createUser = async () => {
    const v = await form.validateFields();
    try {
      await apiClient.post("/accounts/users/", v);
      message.success("User created");
      setCreateOpen(false);
      form.resetFields();
      refresh();
    } catch (e: any) {
      const d = e?.response?.data;
      message.error(d?.username?.[0] || d?.password?.[0] || d?.detail || "Create failed.");
    }
  };

  return (
    <>
      <Button type="primary" onClick={() => setCreateOpen(true)} style={{ marginBottom: 12 }}>
        New User
      </Button>
      <Table
        rowKey="id"
        dataSource={users ?? []}
        columns={[
          { title: "Username", dataIndex: "username", defaultSortOrder: "ascend", sorter: (a: any, b: any) => a.username.localeCompare(b.username) },
          { title: "Email", dataIndex: "email", sorter: (a: any, b: any) => (a.email || "").localeCompare(b.email || "") },
          { title: "Roles", dataIndex: "roles", render: (r: string[]) => r.map((x) => <Tag key={x}>{x}</Tag>) },
          {
            title: "Responsible",
            dataIndex: "responsible_party_name",
            sorter: (a: any, b: any) => (a.responsible_party_name || "").localeCompare(b.responsible_party_name || ""),
            render: (v: string) => v ? <Tag color="blue">{v}</Tag> : <Typography.Text type="secondary">—</Typography.Text>,
          },
          {
            title: "Active",
            dataIndex: "is_active",
            width: 90,
            sorter: (a: any, b: any) => Number(a.is_active) - Number(b.is_active),
            render: (active: boolean, u: any) => (
              <Popconfirm
                title={active ? `Disable ${u.username}?` : `Enable ${u.username}?`}
                description={active ? "They will no longer be able to sign in." : "They will be able to sign in again."}
                onConfirm={() => toggleActive(u, !active)}
              >
                <Switch checked={active} size="small" />
              </Popconfirm>
            ),
          },
          {
            title: "",
            width: 330,
            render: (_, u: any) => (
              <Space wrap>
                <Button size="small" onClick={() => openEditUser(u)}>Edit</Button>
                <Button size="small" onClick={() => { setEditingRoles(u); setRoleIds([]); }}>
                  Roles
                </Button>
                <Popconfirm
                  title="Reset password to default?"
                  description={`Restores ${u.username}'s seeded default password.`}
                  onConfirm={() => resetPassword(u)}
                >
                  <Button size="small">Reset pwd</Button>
                </Popconfirm>
                <DeleteUserButton user={u} onDone={refresh} />
              </Space>
            ),
          },
        ]}
      />
      <Modal
        open={!!editingRoles}
        title={`Roles: ${editingRoles?.username}`}
        onCancel={() => setEditingRoles(null)}
        onOk={saveRoles}
      >
        <Select
          mode="multiple" style={{ width: "100%" }}
          placeholder="Select roles (replaces all)"
          options={(roles ?? []).map((r: any) => ({ value: r.id, label: r.name }))}
          value={roleIds} onChange={setRoleIds}
        />
      </Modal>
      <Modal
        open={!!editUser}
        title={`Edit user — ${editUser?.username}`}
        onCancel={() => setEditUser(null)}
        onOk={saveUser}
      >
        <Form form={editForm} layout="vertical">
          <Form.Item name="username" label="Username" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="email" label="Email" rules={[{ type: "email", message: "Invalid email" }]}><Input /></Form.Item>
          <Form.Item name="full_name_th" label="Full name (TH)"><Input /></Form.Item>
          <Form.Item name="department" label="Department"><Input /></Form.Item>
          <Form.Item name="responsible_party" label="Responsible" tooltip="Used for Action Plan ownership & upcoming notifications">
            <Select
              allowClear showSearch optionFilterProp="label" placeholder="Select responsible party"
              options={(parties ?? []).filter((p: any) => p.is_active).map((p: any) => ({ value: p.id, label: p.name }))}
            />
          </Form.Item>
        </Form>
      </Modal>
      <Modal open={createOpen} title="New User" onCancel={() => setCreateOpen(false)} onOk={createUser}>
        <Form form={form} layout="vertical">
          <Form.Item name="username" label="Username" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="password" label="Password" rules={[{ required: true, min: 8, message: "At least 8 characters" }]}><Input.Password /></Form.Item>
          <Form.Item name="email" label="Email" rules={[{ type: "email", message: "Invalid email" }]}><Input /></Form.Item>
          <Form.Item name="full_name_th" label="Full name (TH)"><Input /></Form.Item>
          <Form.Item name="department" label="Department"><Input /></Form.Item>
        </Form>
      </Modal>
    </>
  );
}

function RolesTab() {
  const { data: roles } = useQuery({
    queryKey: ["admin-roles"],
    queryFn: async () => (await apiClient.get("/accounts/roles/")).data,
  });
  return (
    <Table
      rowKey="id" dataSource={roles ?? []} pagination={false}
      columns={[
        { title: "Role", dataIndex: "name", width: 170, defaultSortOrder: "ascend", sorter: (a: any, b: any) => a.name.localeCompare(b.name) },
        { title: "Description", dataIndex: "description" },
        {
          title: "Permissions (fixed)",
          dataIndex: "permissions",
          width: 260,
          render: (p: string[]) =>
            p.includes("*")
              ? <Tag color="red">all</Tag>
              : (p ?? []).map((x) => <Tag key={x} style={{ marginBottom: 2 }}>{x}</Tag>),
        },
      ]}
    />
  );
}

const STANDARDS = ["ISO9001", "ISO14001", "ISO17025", "ISO45001"];
const DOC_TYPES = ["QM", "SOP", "TM", "TMV", "WI", "FM"];

function CategoriesTab() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [stdFilter, setStdFilter] = useState<string>();
  const [form] = Form.useForm();
  const { data } = useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await apiClient.get("/categories/")).data,
  });
  const filtered = stdFilter ? (data ?? []).filter((c: any) => c.standard === stdFilter) : (data ?? []);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    setOpen(true);
  };

  const openEdit = (c: any) => {
    setEditing(c);
    form.setFieldsValue({
      name: c.name,
      review_cycle_months: c.review_cycle_months,
      retain_years_after_obsolete: c.retain_years_after_obsolete,
    });
    setOpen(true);
  };

  const save = async () => {
    const v = await form.validateFields();
    try {
      if (editing) {
        // structural fields (family/type/area) are fixed; edit metadata only
        await apiClient.patch(`/categories/${editing.id}/`, {
          name: v.name,
          review_cycle_months: v.review_cycle_months,
          retain_years_after_obsolete: v.retain_years_after_obsolete,
        });
      } else {
        await apiClient.post("/categories/", {
          standard: v.standard, doc_type: v.doc_type, area: v.area, name: v.name,
          review_cycle_months: v.review_cycle_months,
          retain_years_after_obsolete: v.retain_years_after_obsolete,
        });
      }
      message.success(editing ? "Category updated" : "Category created");
      setOpen(false);
      setEditing(null);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["categories"] });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Save failed (permission?).");
    }
  };

  const remove = async (id: string) => {
    try {
      await apiClient.delete(`/categories/${id}/`);
      message.success("Deleted");
      qc.invalidateQueries({ queryKey: ["categories"] });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Delete failed.");
    }
  };

  return (
    <>
      <Space style={{ marginBottom: 12 }}>
        <Button type="primary" onClick={openCreate}>New Category</Button>
        <Select
          allowClear placeholder="Filter by standard" style={{ width: 200 }} value={stdFilter}
          onChange={setStdFilter}
          options={STANDARDS.map((s) => ({ value: s, label: s }))}
        />
      </Space>
      <Table
        rowKey="id" dataSource={filtered} size="small" pagination={{ pageSize: 20 }}
        columns={[
          { title: "Path", dataIndex: "path", defaultSortOrder: "ascend", sorter: (a: any, b: any) => a.path.localeCompare(b.path) },
          { title: "Standard", dataIndex: "standard", sorter: (a: any, b: any) => a.standard.localeCompare(b.standard) },
          { title: "Code", dataIndex: "code", sorter: (a: any, b: any) => a.code.localeCompare(b.code) },
          { title: "Review (mo)", dataIndex: "review_cycle_months", width: 90, sorter: (a: any, b: any) => a.review_cycle_months - b.review_cycle_months },
          { title: "Retain (yr)", dataIndex: "retain_years_after_obsolete", width: 90, sorter: (a: any, b: any) => a.retain_years_after_obsolete - b.retain_years_after_obsolete },
          {
            title: "",
            width: 150,
            render: (_, c: any) => (
              <Space>
                <Button size="small" onClick={() => openEdit(c)}>Edit</Button>
                <Popconfirm title="Delete this category?" onConfirm={() => remove(c.id)}>
                  <Button size="small" danger>Delete</Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      <Modal
        open={open}
        title={editing ? `Edit Category — ${editing.path}` : "New Category"}
        onCancel={() => { setOpen(false); setEditing(null); }}
        onOk={save}
      >
        <Form form={form} layout="vertical" initialValues={{ review_cycle_months: 12, retain_years_after_obsolete: 3 }}>
          {editing ? (
            <Form.Item label="Path (fixed)">
              <Input value={editing.path} disabled />
            </Form.Item>
          ) : (
            <>
              <Form.Item name="standard" label="ISO family" rules={[{ required: true }]}>
                <Select options={STANDARDS.map((s) => ({ value: s, label: s }))} />
              </Form.Item>
              <Form.Item name="doc_type" label="Document type" rules={[{ required: true }]}>
                <Select options={DOC_TYPES.map((t) => ({ value: t, label: t }))} />
              </Form.Item>
              <Form.Item name="area" label="Area code" tooltip="Sub-group, e.g. QMS, ICP, CAL (optional)">
                <Input placeholder="e.g. CAL" />
              </Form.Item>
              <Typography.Paragraph type="secondary" style={{ marginTop: -8 }}>
                Path → <code>{"{family}/{type}/{area}"}</code> (intermediate nodes auto-created)
              </Typography.Paragraph>
            </>
          )}
          <Form.Item name="name" label="Display name (optional)" tooltip="Shown in the library tree; defaults from type/area if blank">
            <Input />
          </Form.Item>
          <Form.Item name="review_cycle_months" label="Review cycle (months)">
            <Input type="number" />
          </Form.Item>
          <Form.Item name="retain_years_after_obsolete" label="Retention (years after obsolete)">
            <Input type="number" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}

function AclTab() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [form] = Form.useForm();
  const [editForm] = Form.useForm();
  const [catFilter, setCatFilter] = useState<string>();
  const [roleFilter, setRoleFilter] = useState<string>();
  const [userFilter, setUserFilter] = useState<string>();
  const [permFilter, setPermFilter] = useState<string>();
  const { data: acl } = useQuery({
    queryKey: ["acl-all"],
    queryFn: async () => (await apiClient.get("/acl/")).data,
  });

  // distinct values present, for the per-column filter dropdowns
  const distinct = (key: string) =>
    Array.from(new Set((acl ?? []).map((e: any) => e[key]).filter(Boolean))).sort() as string[];
  const filtered = (acl ?? []).filter((e: any) =>
    (!catFilter || e.category_path === catFilter) &&
    (!roleFilter || e.role_name === roleFilter) &&
    (!userFilter || e.user_name === userFilter) &&
    (!permFilter || e.permission === permFilter)
  );
  const { data: categories } = useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await apiClient.get("/categories/")).data,
  });
  const { data: roles } = useQuery({
    queryKey: ["roles-lite"],
    queryFn: async () => (await apiClient.get("/accounts/roles-lite/")).data,
  });
  const { data: users } = useQuery({
    queryKey: ["users-lite"],
    queryFn: async () => (await apiClient.get("/accounts/users-lite/")).data,
  });

  // create one ACL entry per selected category (family root + specific areas in one submit)
  const create = async () => {
    const v = await form.validateFields();
    if (!v.role && !v.user) {
      message.warning("Select a role or a user.");
      return;
    }
    if (v.role && v.user) {
      message.warning("Choose either a role or a user, not both.");
      return;
    }
    const cats: string[] = v.categories || [];
    try {
      await Promise.all(
        cats.map((category) =>
          apiClient.post("/acl/", {
            category, role: v.role, user: v.user, permission: v.permission,
          })
        )
      );
      message.success(`Access granted on ${cats.length} categor${cats.length > 1 ? "ies" : "y"}`);
      setOpen(false);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["acl-all"] });
    } catch {
      message.error("Grant failed (permission?).");
    }
  };

  const openEdit = (e: any) => {
    setEditing(e);
    editForm.setFieldsValue({
      category: e.category, role: e.role, user: e.user, permission: e.permission,
    });
  };

  const saveEdit = async () => {
    const v = await editForm.validateFields();
    if (!v.role && !v.user) return message.warning("Select a role or a user.");
    if (v.role && v.user) return message.warning("Choose either a role or a user, not both.");
    try {
      await apiClient.patch(`/acl/${editing.id}/`, {
        category: v.category, role: v.role || null, user: v.user || null, permission: v.permission,
      });
      message.success("Access entry updated");
      setEditing(null);
      qc.invalidateQueries({ queryKey: ["acl-all"] });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Update failed (permission?).");
    }
  };

  const remove = async (id: string) => {
    await apiClient.delete(`/acl/${id}/`);
    message.success("Access entry removed");
    qc.invalidateQueries({ queryKey: ["acl-all"] });
  };

  return (
    <>
      <Space style={{ marginBottom: 12 }} wrap>
        <Button type="primary" onClick={() => setOpen(true)}>
          Grant access
        </Button>
        <Select allowClear placeholder="Filter category" style={{ width: 220 }} value={catFilter}
          onChange={setCatFilter} showSearch optionFilterProp="label"
          options={distinct("category_path").map((v) => ({ value: v, label: v }))} />
        <Select allowClear placeholder="Filter role" style={{ width: 160 }} value={roleFilter}
          onChange={setRoleFilter} options={distinct("role_name").map((v) => ({ value: v, label: v }))} />
        <Select allowClear placeholder="Filter user" style={{ width: 160 }} value={userFilter}
          onChange={setUserFilter} options={distinct("user_name").map((v) => ({ value: v, label: v }))} />
        <Select allowClear placeholder="Filter permission" style={{ width: 160 }} value={permFilter}
          onChange={setPermFilter} options={distinct("permission").map((v) => ({ value: v, label: v }))} />
      </Space>
      <Table
        rowKey="id" dataSource={filtered} size="small" pagination={{ pageSize: 20 }}
        columns={[
          { title: "Category", dataIndex: "category_path", defaultSortOrder: "ascend", sorter: (a: any, b: any) => (a.category_path || "").localeCompare(b.category_path || "") },
          { title: "Role", dataIndex: "role_name", sorter: (a: any, b: any) => (a.role_name || "").localeCompare(b.role_name || "") },
          { title: "User", dataIndex: "user_name", sorter: (a: any, b: any) => (a.user_name || "").localeCompare(b.user_name || "") },
          { title: "Permission", dataIndex: "permission", sorter: (a: any, b: any) => a.permission.localeCompare(b.permission), render: (p: string) => <Tag>{p}</Tag> },
          {
            title: "", width: 140,
            render: (_, e: any) => (
              <Space>
                <Button size="small" onClick={() => openEdit(e)}>Edit</Button>
                <Popconfirm title="Remove this access entry?" onConfirm={() => remove(e.id)}>
                  <Button size="small" danger>Delete</Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      <Modal open={open} title="Grant access" onCancel={() => setOpen(false)} onOk={create} width={560}>
        <Form form={form} layout="vertical">
          <Form.Item
            name="categories" label="Categories"
            rules={[{ required: true, message: "Select at least one" }]}
            tooltip="Pick a family root (e.g. ISO17025) and/or specific areas (e.g. ISO17025/WI/CAL) in one grant"
          >
            <Select
              mode="multiple" showSearch optionFilterProp="label"
              placeholder="Family root and/or specific areas"
              options={(categories ?? []).map((c: any) => ({ value: c.id, label: c.path }))}
            />
          </Form.Item>
          <Form.Item name="role" label="Role" tooltip="Grant to a role (broad) — or use User below">
            <Select
              allowClear showSearch optionFilterProp="label"
              options={(roles ?? []).map((r: any) => ({ value: r.id, label: r.name }))}
            />
          </Form.Item>
          <Form.Item name="user" label="User (specific)" tooltip="Grant to a single user instead of a role">
            <Select
              allowClear showSearch optionFilterProp="label"
              options={(users ?? []).map((u: any) => ({ value: u.id, label: u.username }))}
            />
          </Form.Item>
          <Form.Item name="permission" label="Permission" rules={[{ required: true }]}>
            <Select options={["read", "download", "edit", "review", "approve", "manage"].map((p) => ({ value: p, label: p }))} />
          </Form.Item>
        </Form>
      </Modal>
      <Modal open={!!editing} title="Edit access entry" onCancel={() => setEditing(null)} onOk={saveEdit} width={560}>
        <Form form={editForm} layout="vertical">
          <Form.Item name="category" label="Category" rules={[{ required: true }]}>
            <Select
              showSearch optionFilterProp="label"
              options={(categories ?? []).map((c: any) => ({ value: c.id, label: c.path }))}
            />
          </Form.Item>
          <Form.Item name="role" label="Role" tooltip="Grant to a role — or use User below">
            <Select
              allowClear showSearch optionFilterProp="label"
              options={(roles ?? []).map((r: any) => ({ value: r.id, label: r.name }))}
            />
          </Form.Item>
          <Form.Item name="user" label="User (specific)">
            <Select
              allowClear showSearch optionFilterProp="label"
              options={(users ?? []).map((u: any) => ({ value: u.id, label: u.username }))}
            />
          </Form.Item>
          <Form.Item name="permission" label="Permission" rules={[{ required: true }]}>
            <Select options={["read", "download", "edit", "review", "approve", "manage"].map((p) => ({ value: p, label: p }))} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}

function ClausesTab() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [stdFilter, setStdFilter] = useState<string>();
  const [form] = Form.useForm();
  const { data } = useQuery({
    queryKey: ["clauses-all"],
    queryFn: async () => (await apiClient.get("/clauses/")).data,
  });
  const filtered = stdFilter ? (data ?? []).filter((c: any) => c.standard === stdFilter) : (data ?? []);

  const openCreate = () => { setEditing(null); form.resetFields(); setOpen(true); };
  const openEdit = (c: any) => {
    setEditing(c);
    form.setFieldsValue({ standard: c.standard, code: c.code, description: c.description });
    setOpen(true);
  };
  const save = async () => {
    const v = await form.validateFields();
    try {
      if (editing) await apiClient.patch(`/clauses/${editing.id}/`, v);
      else await apiClient.post("/clauses/", v);
      message.success(editing ? "Clause updated" : "Clause added");
      setOpen(false);
      setEditing(null);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["clauses-all"] });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Save failed.");
    }
  };
  const remove = async (id: string) => {
    await apiClient.delete(`/clauses/${id}/`);
    message.success("Deleted");
    qc.invalidateQueries({ queryKey: ["clauses-all"] });
  };

  return (
    <>
      <Space style={{ marginBottom: 12 }}>
        <Button type="primary" onClick={openCreate}>New Clause</Button>
        <Select
          allowClear placeholder="Filter by standard" style={{ width: 200 }} value={stdFilter}
          onChange={setStdFilter} options={STANDARDS.map((s) => ({ value: s, label: s }))}
        />
      </Space>
      <Table
        rowKey="id" dataSource={filtered} size="small" pagination={{ pageSize: 20 }}
        columns={[
          { title: "Standard", dataIndex: "standard", width: 120, sorter: (a: any, b: any) => a.standard.localeCompare(b.standard) },
          { title: "Clause", dataIndex: "code", width: 120, defaultSortOrder: "ascend", sorter: (a: any, b: any) => a.code.localeCompare(b.code, undefined, { numeric: true }) },
          { title: "Description", dataIndex: "description", sorter: (a: any, b: any) => (a.description || "").localeCompare(b.description || "") },
          {
            title: "", width: 140,
            render: (_, c: any) => (
              <Space>
                <Button size="small" onClick={() => openEdit(c)}>Edit</Button>
                <Popconfirm title="Delete clause?" onConfirm={() => remove(c.id)}>
                  <Button size="small" danger>Delete</Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      <Modal
        open={open}
        title={editing ? `Edit Clause — ${editing.standard} ${editing.code}` : "New Clause"}
        onCancel={() => { setOpen(false); setEditing(null); }}
        onOk={save}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="standard" label="Standard" rules={[{ required: true }]}>
            <Select options={STANDARDS.map((s) => ({ value: s, label: s }))} />
          </Form.Item>
          <Form.Item name="code" label="Clause code" rules={[{ required: true }]}>
            <Input placeholder="8.3" />
          </Form.Item>
          <Form.Item name="description" label="Description">
            <Input />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}

function AccessRequestsTab() {
  const qc = useQueryClient();
  const { data } = useQuery({
    queryKey: ["access-requests"],
    queryFn: async () => (await apiClient.get("/access-requests/")).data,
  });
  const decide = async (id: string, action: "approve" | "deny") => {
    await apiClient.post(`/access-requests/${id}/${action}/`);
    message.success(action === "approve" ? "Approved & ACL granted" : "Denied");
    qc.invalidateQueries({ queryKey: ["access-requests"] });
  };
  return (
    <Table
      rowKey="id" dataSource={data ?? []} size="small"
      columns={[
        { title: "Doc", sorter: (a: any, b: any) => a.doc_number.localeCompare(b.doc_number), render: (_, r: any) => `${r.doc_number} — ${r.doc_title}` },
        { title: "Requester", dataIndex: "user_name", sorter: (a: any, b: any) => a.user_name.localeCompare(b.user_name) },
        { title: "Permission", dataIndex: "permission", sorter: (a: any, b: any) => a.permission.localeCompare(b.permission), render: (p: string) => <Tag>{p}</Tag> },
        { title: "Reason", dataIndex: "reason" },
        { title: "Status", dataIndex: "status", sorter: (a: any, b: any) => a.status.localeCompare(b.status), render: (s: string) => <Tag>{s}</Tag> },
        {
          title: "",
          render: (_, r: any) =>
            r.status === "pending" ? (
              <Space>
                <Button size="small" type="primary" onClick={() => decide(r.id, "approve")}>Approve</Button>
                <Button size="small" danger onClick={() => decide(r.id, "deny")}>Deny</Button>
              </Space>
            ) : null,
        },
      ]}
    />
  );
}

const AUDIT_ACTIONS = [
  "create", "update", "submit", "review", "approve", "reject", "publish", "checkout",
  "checkin", "new_version", "obsolete", "archive", "download", "acknowledge", "acl_change",
];
const AUDIT_ENTITIES = ["Document", "Category", "AccessControlEntry", "AccessRequest"];
const DURATIONS = [
  { value: "1day", label: "Last 1 day" },
  { value: "7day", label: "Last 7 days" },
  { value: "1month", label: "Last 1 month" },
];

function AuditTab() {
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState<Record<string, string>>({});

  const setF = (k: string, v?: string) => {
    setPage(1);
    setFilters((f) => {
      const next = { ...f };
      if (v) next[k] = v;
      else delete next[k];
      return next;
    });
  };

  const { data } = useQuery({
    queryKey: ["global-audit", page, filters],
    queryFn: async () =>
      (await apiClient.get("/admin/audit/", { params: { page, page_size: 20, ...filters } })).data,
  });

  const exportPdf = async () => {
    try {
      await downloadPdf("/admin/audit/export/", filters, "audit_log.pdf");
    } catch {
      message.error("Export failed");
    }
  };

  return (
    <>
      <Space style={{ marginBottom: 12 }} wrap>
        <Select
          allowClear placeholder="Action" style={{ width: 150 }} value={filters.action}
          options={AUDIT_ACTIONS.map((a) => ({ value: a, label: a }))}
          onChange={(v) => setF("action", v)}
        />
        <Select
          allowClear placeholder="Entity" style={{ width: 170 }} value={filters.entity_type}
          options={AUDIT_ENTITIES.map((e) => ({ value: e, label: e }))}
          onChange={(v) => setF("entity_type", v)}
        />
        <Select
          allowClear placeholder="Duration" style={{ width: 150 }} value={filters.duration}
          options={DURATIONS}
          onChange={(v) => setF("duration", v)}
        />
        <Input.Search
          placeholder="Actor username" style={{ width: 200 }} allowClear
          onSearch={(v) => setF("actor", v || undefined)}
        />
        <Button icon={<FilePdfOutlined />} onClick={exportPdf}>Export PDF</Button>
      </Space>
      <Table
        rowKey="id" size="small"
        dataSource={data?.results ?? []}
        pagination={{
          current: page, pageSize: 20, total: data?.count ?? 0,
          onChange: setPage, showSizeChanger: false,
          showTotal: (t) => `${t} entries`,
        }}
        columns={[
          { title: "When", dataIndex: "created_at", sorter: (a: any, b: any) => a.created_at.localeCompare(b.created_at), render: (d: string) => new Date(d).toLocaleString() },
          { title: "Actor", dataIndex: "actor_name", sorter: (a: any, b: any) => (a.actor_name || "").localeCompare(b.actor_name || ""), render: (a: string) => a || "system" },
          { title: "Action", dataIndex: "action", sorter: (a: any, b: any) => a.action.localeCompare(b.action), render: (a: string) => <Tag>{a}</Tag> },
          { title: "Entity", dataIndex: "entity_type", sorter: (a: any, b: any) => a.entity_type.localeCompare(b.entity_type) },
          { title: "Detail", dataIndex: "detail", render: (d: any) => JSON.stringify(d) },
        ]}
      />
    </>
  );
}

function ResponsiblePartiesTab() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [form] = Form.useForm();
  const { data } = useQuery({
    queryKey: ["responsible-parties"],
    queryFn: async () => (await apiClient.get("/responsible-parties/")).data,
  });

  const openCreate = () => { setEditing(null); form.resetFields(); form.setFieldsValue({ is_active: true }); setOpen(true); };
  const openEdit = (p: any) => {
    setEditing(p);
    form.setFieldsValue({ name: p.name, email: p.email, is_active: p.is_active });
    setOpen(true);
  };
  const save = async () => {
    const v = await form.validateFields();
    try {
      if (editing) await apiClient.patch(`/responsible-parties/${editing.id}/`, v);
      else await apiClient.post("/responsible-parties/", v);
      message.success(editing ? "Updated" : "Added");
      setOpen(false);
      setEditing(null);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["responsible-parties"] });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || e?.response?.data?.name?.[0] || "Save failed.");
    }
  };
  const remove = async (id: string) => {
    try {
      await apiClient.delete(`/responsible-parties/${id}/`);
      message.success("Deleted");
      qc.invalidateQueries({ queryKey: ["responsible-parties"] });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Delete failed.");
    }
  };
  const toggleActive = async (p: any, active: boolean) => {
    try {
      await apiClient.patch(`/responsible-parties/${p.id}/`, { is_active: active });
      message.success(`${p.name} ${active ? "enabled" : "disabled"}.`);
      qc.invalidateQueries({ queryKey: ["responsible-parties"] });
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Update failed.");
    }
  };

  return (
    <>
      <Typography.Paragraph type="secondary">
        Managed list of responsible parties used by the Action Plan. Email is stored for
        upcoming notification features.
      </Typography.Paragraph>
      <Button type="primary" onClick={openCreate} style={{ marginBottom: 12 }}>New Responsible Party</Button>
      <Table
        rowKey="id" dataSource={data ?? []} size="small" pagination={{ pageSize: 20 }}
        columns={[
          { title: "Name", dataIndex: "name", defaultSortOrder: "ascend", sorter: (a: any, b: any) => a.name.localeCompare(b.name) },
          { title: "Email", dataIndex: "email", render: (e: string) => e || <Typography.Text type="secondary">—</Typography.Text> },
          {
            title: "Active", dataIndex: "is_active", width: 90,
            render: (active: boolean, p: any) => (
              <Popconfirm
                title={active ? `Disable ${p.name}?` : `Enable ${p.name}?`}
                onConfirm={() => toggleActive(p, !active)}
              >
                <Switch checked={active} size="small" />
              </Popconfirm>
            ),
          },
          {
            title: "", width: 140,
            render: (_, p: any) => (
              <Space>
                <Button size="small" onClick={() => openEdit(p)}>Edit</Button>
                <Popconfirm title="Delete this party?" onConfirm={() => remove(p.id)}>
                  <Button size="small" danger>Delete</Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      <Modal
        open={open}
        title={editing ? `Edit — ${editing.name}` : "New Responsible Party"}
        onCancel={() => { setOpen(false); setEditing(null); }}
        onOk={save}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="name" label="Name" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="email" label="Email" rules={[{ type: "email", message: "Invalid email" }]}><Input /></Form.Item>
          <Form.Item name="is_active" label="Active" valuePropName="checked"><Switch /></Form.Item>
        </Form>
      </Modal>
    </>
  );
}

export default function AdminPage() {
  const { hasRole } = useAuthStore();
  const isAdmin = hasRole("Administrator");
  return (
    <Card>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>Administration</Typography.Title>
        {isAdmin && (
          <Space>
            <SeedDemoButton />
            <ResetButton />
          </Space>
        )}
      </Space>
      <Tabs
        items={[
          ...(isAdmin ? [{ key: "users", label: <TabLabel icon={<UserOutlined />} text="Users" />, children: <UsersTab /> }] : []),
          ...(isAdmin ? [{ key: "roles", label: <TabLabel icon={<SafetyOutlined />} text="Roles" />, children: <RolesTab /> }] : []),
          { key: "categories", label: <TabLabel icon={<FolderOutlined />} text="Categories" />, children: <CategoriesTab /> },
          { key: "clauses", label: <TabLabel icon={<SnippetsOutlined />} text="Clauses" />, children: <ClausesTab /> },
          { key: "acl", label: <TabLabel icon={<SafetyOutlined />} text="Access" />, children: <AclTab /> },
          { key: "responsible", label: <TabLabel icon={<TeamOutlined />} text="Responsible" />, children: <ResponsiblePartiesTab /> },
          { key: "access-requests", label: <TabLabel icon={<InboxOutlined />} text="Requests" />, children: <AccessRequestsTab /> },
          ...(isAdmin ? [{ key: "report-settings", label: <TabLabel icon={<FileTextOutlined />} text="Reports" />, children: <ReportSettingsTab /> }] : []),
          ...(isAdmin ? [{ key: "notifications", label: <TabLabel icon={<BellOutlined />} text="Notify" />, children: <NotificationSettingsTab /> }] : []),
          ...(isAdmin ? [{ key: "audit", label: <TabLabel icon={<AuditOutlined />} text="Audit" />, children: <AuditTab /> }] : []),
        ]}
      />
    </Card>
  );
}
