import { useEffect, useState } from "react";
import { Card, Col, Form, Input, Button, message, Row, Select, Typography } from "antd";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import apiClient from "../../api/client";

interface ReportSetting {
  header: string;
  sub_header: string;
  address: string;
  contact: string;
  updated_at?: string;
}

const REPORT_TYPES = [
  { value: "action_plan", label: "Action Plan" },
  { value: "audit", label: "Audit Log" },
];

function Letterhead({ preview }: { preview: ReportSetting }) {
  return (
    <div style={{ textAlign: "center", borderBottom: "2px solid #1f3a93", paddingBottom: 8, marginBottom: 8 }}>
      <div style={{ fontWeight: 700, fontSize: 13, color: preview.header ? "#000" : "#bbb" }}>
        {preview.header || "— Header —"}
      </div>
      {preview.sub_header && <div style={{ fontSize: 11 }}>{preview.sub_header}</div>}
      {preview.address && (
        <div style={{ fontSize: 10, color: "#555", whiteSpace: "pre-line" }}>{preview.address}</div>
      )}
      {preview.contact && <div style={{ fontSize: 10, color: "#555" }}>{preview.contact}</div>}
    </div>
  );
}

function DemoTable({ headers, rows }: { headers: string[]; rows: (string | number)[][] }) {
  const thStyle: React.CSSProperties = {
    background: "#1f3a93", color: "#fff", padding: "3px 6px", fontSize: 10, fontWeight: 600, textAlign: "left",
  };
  const tdStyle: React.CSSProperties = { padding: "3px 6px", fontSize: 10, borderBottom: "1px solid #eee" };
  const tdAltStyle: React.CSSProperties = { ...tdStyle, background: "#f5f7fa" };
  return (
    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 10 }}>
      <thead>
        <tr>{headers.map((h) => <th key={h} style={thStyle}>{h}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((row, i) => (
          <tr key={i}>
            {row.map((cell, j) => (
              <td key={j} style={i % 2 === 0 ? tdStyle : tdAltStyle}>{cell}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function PreviewActionPlan() {
  return (
    <>
      <div style={{ fontWeight: 700, fontSize: 12, margin: "8px 0 4px" }}>Action Plan</div>
      <div style={{ fontSize: 10, color: "#888", marginBottom: 4 }}>
        Filters — <b>ISO family:</b> ISO17025&nbsp;&nbsp;|&nbsp;&nbsp;<b>Status:</b> Planned
      </div>
      <div style={{ fontSize: 10, marginBottom: 6 }}>3 item(s)</div>
      <DemoTable
        headers={["Family", "Title", "Category", "Clause", "Responsible", "Due", "Status"]}
        rows={[
          ["ISO17025", "Internal Audit 1", "Internal Audit", "4.1, 5", "Lead Auditor", "2026-03-04", "Planned"],
          ["ISO17025", "Measurement Uncertainty", "Training", "6.2", "Technical Staff", "2026-06-03", "Planned"],
          ["ISO17025", "Management Review", "Mgmt Review", "8.9", "Quality Manager", "2026-12-03", "Planned"],
        ]}
      />
    </>
  );
}

function PreviewAudit() {
  return (
    <>
      <div style={{ fontWeight: 700, fontSize: 12, margin: "8px 0 4px" }}>Audit Log</div>
      <div style={{ fontSize: 10, color: "#888", marginBottom: 4 }}>
        Filters — <b>Action:</b> All&nbsp;&nbsp;|&nbsp;&nbsp;<b>Entity:</b> Document
      </div>
      <div style={{ fontSize: 10, marginBottom: 6 }}>3 entr(ies)</div>
      <DemoTable
        headers={["Timestamp", "Actor", "Action", "Entity", "Entity ID", "IP"]}
        rows={[
          ["2026-06-12 09:00", "doc.controller", "publish", "Document", "a1b2c3", "10.0.0.5"],
          ["2026-06-12 08:40", "approver", "approve", "ApprovalStep", "d4e5f6", "10.0.0.7"],
          ["2026-06-11 16:20", "author", "submit", "Document", "a1b2c3", "10.0.0.9"],
        ]}
      />
    </>
  );
}

const DEMO_BODY: Record<string, React.ReactNode> = {
  action_plan: <PreviewActionPlan />,
  audit: <PreviewAudit />,
};

export default function ReportSettingsTab() {
  const qc = useQueryClient();
  const [form] = Form.useForm();
  const [preview, setPreview] = useState<ReportSetting>({ header: "", sub_header: "", address: "", contact: "" });
  const [reportType, setReportType] = useState("action_plan");

  const { data } = useQuery<ReportSetting>({
    queryKey: ["report-settings"],
    queryFn: () => apiClient.get("/admin/report-settings/").then((r) => r.data),
  });

  useEffect(() => {
    if (data) {
      form.setFieldsValue(data);
      setPreview(data);
    }
  }, [data, form]);

  const save = useMutation({
    mutationFn: (vals: ReportSetting) =>
      apiClient.put("/admin/report-settings/", vals).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-settings"] });
      message.success("Report letterhead updated.");
    },
    onError: () => message.error("Failed to save."),
  });

  return (
    <Row gutter={24} align="top">
      <Col span={12}>
        <Card>
          <Typography.Paragraph type="secondary">
            These values appear as the letterhead on every generated PDF report
            (Action Plan and Audit Log exports).
          </Typography.Paragraph>
          <Form
            form={form}
            layout="vertical"
            onFinish={(v) => save.mutate(v)}
            onValuesChange={(_, all) => setPreview(all as ReportSetting)}
          >
            <Form.Item name="header" label="Header" rules={[{ required: true }]}>
              <Input placeholder="Lipmer DMS" />
            </Form.Item>
            <Form.Item name="sub_header" label="Sub Header">
              <Input placeholder="ISO Document Management System" />
            </Form.Item>
            <Form.Item name="address" label="Address">
              <Input.TextArea rows={2} placeholder="Company address ..." />
            </Form.Item>
            <Form.Item name="contact" label="Contact">
              <Input placeholder="Tel: ...  Email: ..." />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={save.isPending}>
              Save
            </Button>
          </Form>
        </Card>
      </Col>

      <Col span={12}>
        <Card title="Preview" size="small">
          <Select
            size="small"
            value={reportType}
            onChange={setReportType}
            options={REPORT_TYPES}
            style={{ marginBottom: 12, width: "100%" }}
          />
          <div style={{ border: "1px solid #d9d9d9", padding: 14, background: "#fff", overflowX: "auto" }}>
            <Letterhead preview={preview} />
            {DEMO_BODY[reportType]}
            <div style={{ marginTop: 12, paddingTop: 6, borderTop: "1px solid #eee", fontSize: 9, color: "#aaa", display: "flex", justifyContent: "space-between" }}>
              <span>Generated by admin at 2026-06-12 09:00</span>
              <span>Page 1</span>
            </div>
          </div>
        </Card>
      </Col>
    </Row>
  );
}
