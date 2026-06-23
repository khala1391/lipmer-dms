import { Table, Switch, Typography, Tag, message, Tabs } from "antd";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import apiClient from "../../api/client";

interface NotiSetting { key: string; label: string; description: string; enabled: boolean; }

function NotiTable({ rows, onToggle }: {
  rows: NotiSetting[];
  onToggle: (key: string, enabled: boolean) => void;
}) {
  const columns = [
    {
      title: "Notification", key: "label",
      render: (_: unknown, row: NotiSetting) => (
        <div>
          <Typography.Text strong>{row.label}</Typography.Text>
          <br />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>{row.description}</Typography.Text>
        </div>
      ),
    },
    {
      title: "Status", dataIndex: "enabled", key: "status", width: 100,
      render: (v: boolean) => <Tag color={v ? "green" : "default"}>{v ? "Enabled" : "Disabled"}</Tag>,
    },
    {
      title: "Toggle", key: "toggle", width: 80,
      render: (_: unknown, row: NotiSetting) => (
        <Switch checked={row.enabled} size="small" onChange={(v) => onToggle(row.key, v)} />
      ),
    },
  ];
  return <Table columns={columns} dataSource={rows} rowKey="key" pagination={false} size="small" />;
}

export default function NotificationSettingsTab() {
  const qc = useQueryClient();

  const { data: settings = [], isLoading } = useQuery<NotiSetting[]>({
    queryKey: ["notification-settings"],
    queryFn: async () => (await apiClient.get("/admin/notification-settings/")).data,
  });

  const { mutate: toggle } = useMutation({
    mutationFn: ({ key, enabled }: { key: string; enabled: boolean }) =>
      apiClient.patch(`/admin/notification-settings/${key}/`, { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notification-settings"] }),
    onError: () => message.error("Failed to update setting"),
  });

  const onToggle = (key: string, enabled: boolean) => toggle({ key, enabled });
  const startsWith = (...prefixes: string[]) =>
    settings.filter((s) => prefixes.some((p) => s.key.startsWith(p)));

  return (
    <div>
      <Typography.Paragraph type="secondary">
        Control which email notifications are sent system-wide. Changes take effect immediately.
        Email delivery uses the configured backend (console in development).
      </Typography.Paragraph>
      <Tabs
        items={[
          { key: "doc", label: "Document Workflow", children: <NotiTable rows={startsWith("doc_")} onToggle={onToggle} /> },
          { key: "review", label: "Review & Acknowledgement", children: <NotiTable rows={startsWith("review_", "ack_")} onToggle={onToggle} /> },
          { key: "access", label: "Access Requests", children: <NotiTable rows={startsWith("access_")} onToggle={onToggle} /> },
        ]}
      />
      {isLoading && <Typography.Text type="secondary">Loading…</Typography.Text>}
    </div>
  );
}
