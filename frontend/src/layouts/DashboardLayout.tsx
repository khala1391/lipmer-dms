import {
  AuditOutlined,
  CheckSquareOutlined,
  DashboardOutlined,
  FileSearchOutlined,
  FolderOpenOutlined,
  KeyOutlined,
  LogoutOutlined,
  ScheduleOutlined,
  SettingOutlined,
} from "@ant-design/icons";
import { Button, Form, Input, Layout, Menu, Modal, Space, Typography, message } from "antd";
import { useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import apiClient from "../api/client";
import { useAuthStore } from "../stores/authStore";

const { Header, Sider, Content } = Layout;

export default function DashboardLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, logout, hasRole } = useAuthStore();
  const [pwOpen, setPwOpen] = useState(false);
  const [form] = Form.useForm();

  const changePassword = async () => {
    const v = await form.validateFields();
    try {
      await apiClient.post("/auth/change-password/", v);
      message.success("Password changed.");
      setPwOpen(false);
      form.resetFields();
    } catch (e: any) {
      const detail = e?.response?.data;
      message.error(
        detail?.old_password?.[0] || detail?.new_password?.[0] || "Change failed."
      );
    }
  };

  const items = [
    { key: "/", icon: <DashboardOutlined />, label: "Dashboard" },
    { key: "/library", icon: <FolderOpenOutlined />, label: "Library" },
    { key: "/search", icon: <FileSearchOutlined />, label: "Search" },
    // Review & Approvals are per-user queues: any user may be assigned to a document's
    // chain, so show both to everyone (empty if nothing is assigned to them).
    { key: "/review", icon: <CheckSquareOutlined />, label: "Review" },
    { key: "/approvals", icon: <AuditOutlined />, label: "Approvals" },
    { key: "/action-plan", icon: <ScheduleOutlined />, label: "Action Plan" },
    ...(hasRole("Administrator") || hasRole("DocumentController")
      ? [{ key: "/admin", icon: <SettingOutlined />, label: "Admin" }]
      : []),
  ];

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Sider breakpoint="lg" collapsedWidth="0">
        <div style={{ color: "#fff", padding: 16, fontWeight: 700, fontSize: 18 }}>
          Lipmer DMS
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[location.pathname]}
          items={items}
          onClick={({ key }) => navigate(key)}
        />
      </Sider>
      <Layout>
        <Header
          style={{
            background: "#fff",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            paddingInline: 24,
          }}
        >
          <Typography.Text type="secondary">
            Document Management System (ISO &amp; เอกสารองค์กร)
          </Typography.Text>
          <Space size="large">
            <Typography.Text strong>
              {user?.username} ({user?.roles.join(", ")})
            </Typography.Text>
            <a onClick={() => setPwOpen(true)}>
              <KeyOutlined /> Change password
            </a>
            <a
              onClick={() => {
                logout();
                navigate("/login");
              }}
            >
              <LogoutOutlined /> Logout
            </a>
          </Space>
        </Header>
        <Content style={{ margin: 24 }}>
          <Outlet />
        </Content>
      </Layout>

      <Modal
        open={pwOpen}
        title="Change password"
        onCancel={() => setPwOpen(false)}
        onOk={changePassword}
        okText="Change"
      >
        <Form form={form} layout="vertical">
          <Form.Item name="old_password" label="Current password" rules={[{ required: true }]}>
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="new_password"
            label="New password"
            rules={[{ required: true, min: 8, message: "At least 8 characters" }]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="confirm"
            label="Confirm new password"
            dependencies={["new_password"]}
            rules={[
              { required: true },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  return !value || getFieldValue("new_password") === value
                    ? Promise.resolve()
                    : Promise.reject(new Error("Passwords do not match"));
                },
              }),
            ]}
          >
            <Input.Password />
          </Form.Item>
        </Form>
      </Modal>
    </Layout>
  );
}
