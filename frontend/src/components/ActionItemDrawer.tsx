import { useQuery } from "@tanstack/react-query";
import { Button, DatePicker, Drawer, Form, Input, Select, message } from "antd";
import dayjs from "dayjs";
import { useEffect, useState } from "react";
import apiClient from "../api/client";

const STANDARDS = ["ISO9001", "ISO14001", "ISO17025", "ISO45001"];

export const CATEGORY_OPTIONS = [
  { value: "gap_analysis", label: "Gap Analysis" },
  { value: "implementation", label: "Implementation" },
  { value: "training", label: "Training" },
  { value: "internal_audit", label: "Internal Audit" },
  { value: "management_review", label: "Management Review" },
  { value: "quality_control", label: "Quality Control" },
  { value: "calibration", label: "Calibration/Equipment" },
  { value: "capa", label: "CAPA/Improvement" },
  { value: "monitoring", label: "Monitoring/Reporting" },
  { value: "risk", label: "Risk" },
  { value: "other", label: "Other" },
];

export const STATUS_OPTIONS = [
  { value: "planned", label: "Planned" },
  { value: "in_progress", label: "In Progress" },
  { value: "done", label: "Done" },
  { value: "overdue", label: "Overdue" },
  { value: "cancelled", label: "Cancelled" },
];

const FREQUENCY_OPTIONS = [
  "รายวัน", "รายสัปดาห์", "รายเดือน", "รายไตรมาส", "รายปี", "ปีละครั้ง",
  "Q1", "Q2", "Q3", "Q4", "≥2 ครั้ง/ปี", "ต่อเนื่อง", "ตามที่จำเป็น",
  "ทุกชุดการทดสอบ", "ทุก lot", "1 วัน", "1 สัปดาห์", "2–4 สัปดาห์",
].map((v) => ({ value: v, label: v }));

export default function ActionItemDrawer({
  open,
  item,
  defaultStandard,
  onClose,
  onSaved,
}: {
  open: boolean;
  item: any | null; // null = create, object = edit
  defaultStandard: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form] = Form.useForm();
  const [saving, setSaving] = useState(false);
  const [standard, setStandard] = useState<string>(defaultStandard);

  // clause options cascade off the chosen ISO family (mirrors CreateDocumentDrawer)
  const { data: clauses } = useQuery({
    queryKey: ["clauses", standard],
    queryFn: async () => (await apiClient.get("/clauses/", { params: { standard } })).data,
    enabled: open && !!standard,
  });

  // responsible options come from the admin-managed enum
  const { data: parties } = useQuery({
    queryKey: ["responsible-parties"],
    queryFn: async () => (await apiClient.get("/responsible-parties/")).data,
    enabled: open,
  });
  const responsibleOptions = (parties ?? [])
    .filter((p: any) => p.is_active)
    .map((p: any) => ({ value: p.name, label: p.name }));

  useEffect(() => {
    if (!open) return;
    if (item) {
      setStandard(item.standard);
      form.setFieldsValue({
        ...item,
        clause_ref: item.clause_ref
          ? item.clause_ref.split(",").map((s: string) => s.trim()).filter(Boolean)
          : [],
        responsible: item.responsible || undefined,
        frequency: item.frequency || undefined,
        due_date: item.due_date ? dayjs(item.due_date) : null,
      });
    } else {
      form.resetFields();
      const std = defaultStandard || "ISO17025";
      setStandard(std);
      form.setFieldsValue({ standard: std, category: "other", status: "planned", clause_ref: [] });
    }
  }, [open, item, defaultStandard, form]);

  const submit = async () => {
    const v = await form.validateFields();
    const payload = {
      ...v,
      clause_ref: Array.isArray(v.clause_ref) ? v.clause_ref.join(", ") : (v.clause_ref || ""),
      responsible: Array.isArray(v.responsible) ? v.responsible[0] || "" : (v.responsible || ""),
      frequency: Array.isArray(v.frequency) ? v.frequency[0] || "" : (v.frequency || ""),
      due_date: v.due_date ? dayjs(v.due_date).format("YYYY-MM-DD") : null,
    };
    setSaving(true);
    try {
      if (item) {
        await apiClient.patch(`/action-items/${item.id}/`, payload);
        message.success("Updated.");
      } else {
        await apiClient.post("/action-items/", payload);
        message.success("Created.");
      }
      onSaved();
      onClose();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Save failed.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Drawer
      title={item ? "Edit Action Item" : "New Action Item"}
      open={open}
      onClose={onClose}
      width={520}
      extra={
        <Button type="primary" loading={saving} onClick={submit}>
          {item ? "Save" : "Create"}
        </Button>
      }
    >
      <Form form={form} layout="vertical">
        <Form.Item name="standard" label="ISO family" rules={[{ required: true }]}>
          <Select
            options={STANDARDS.map((s) => ({ value: s, label: s }))}
            onChange={(v) => {
              setStandard(v);
              form.setFieldsValue({ clause_ref: [] });
            }}
          />
        </Form.Item>
        <Form.Item name="category" label="Category" rules={[{ required: true }]}>
          <Select options={CATEGORY_OPTIONS} />
        </Form.Item>
        <Form.Item name="title" label="Title" rules={[{ required: true }]}>
          <Input />
        </Form.Item>
        <Form.Item name="description" label="Description">
          <Input.TextArea rows={3} />
        </Form.Item>
        <Form.Item name="clause_ref" label="ISO clause(s)" tooltip="Cascades off the ISO family. Select one or more.">
          <Select
            mode="multiple"
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder={standard ? "Select clause(s)" : "Choose ISO family first"}
            disabled={!standard}
            options={(clauses ?? []).map((c: any) => ({
              value: c.code,
              label: `${c.code}${c.description ? " — " + c.description : ""}`,
            }))}
          />
        </Form.Item>
        <Form.Item name="responsible" label="Responsible" tooltip="Select or type a custom value">
          <Select
            mode="tags"
            maxCount={1}
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="e.g. Quality Manager"
            options={responsibleOptions}
          />
        </Form.Item>
        <Form.Item name="frequency" label="Frequency / period" tooltip="Select or type a custom value">
          <Select
            mode="tags"
            maxCount={1}
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="e.g. รายเดือน, Q1, ≥2 ครั้ง/ปี"
            options={FREQUENCY_OPTIONS}
          />
        </Form.Item>
        <Form.Item name="due_date" label="Due date">
          <DatePicker style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item name="status" label="Status" rules={[{ required: true }]}>
          <Select options={STATUS_OPTIONS} />
        </Form.Item>
      </Form>
    </Drawer>
  );
}
