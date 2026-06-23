import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Drawer, Form, Input, Select, Typography, message } from "antd";
import { useEffect, useState } from "react";
import apiClient from "../api/client";

const ISO_STANDARDS = ["ISO9001", "ISO14001", "ISO17025", "ISO45001"];

// Document type ENUM with descriptions (ISO hierarchy levels).
const ISO_DOC_TYPES = [
  { code: "QM", label: "QM — Quality Manual (Level 1)", desc: "Top-level quality/policy manual." },
  { code: "SOP", label: "SOP — Standard Operating Procedure (Level 2)", desc: "How a process is performed." },
  { code: "TM", label: "TM — Test Method (Level 3)", desc: "A specific test/analysis method." },
  { code: "TMV", label: "TMV — Method Validation (Level 3)", desc: "Validation/verification report." },
  { code: "WI", label: "WI — Work Instruction (Level 3)", desc: "Detailed step-by-step instruction." },
  { code: "FM", label: "FM — Form / Record (Level 4)", desc: "Forms and records." },
];

// CORP (เอกสารองค์กร, non-ISO) document types.
const CORP_DOC_TYPES = [
  { code: "POL", label: "POL — Policy / นโยบาย (Level 1)", desc: "ทิศทางและหลักการระดับสูงขององค์กร" },
  { code: "MAN", label: "MAN — Manual·Handbook / คู่มือ (Level 2)", desc: "คู่มือพนักงาน / คู่มือการใช้งาน" },
  { code: "REG", label: "REG — Regulation / ระเบียบ (Level 2)", desc: "ข้อบังคับที่พนักงานต้องปฏิบัติตาม" },
  { code: "BYL", label: "BYL — Bylaw / ข้อบังคับ (Level 2)", desc: "กฎเกณฑ์ภายในองค์กร เช่น ข้อบังคับการทำงาน" },
  { code: "SOP", label: "SOP — วิธีปฏิบัติงาน (Level 2)", desc: "ขั้นตอนการทำงานมาตรฐาน" },
  { code: "ANN", label: "ANN — Announcement / ประกาศ (Level 3)", desc: "แจ้งเรื่องทั่วไป เช่น วันหยุด, กิจกรรม" },
  { code: "ORD", label: "ORD — Order·Directive / คำสั่ง (Level 3)", desc: "คำสั่งแต่งตั้ง, มอบหมายงาน" },
  { code: "MEMO", label: "MEMO — Memo / บันทึกข้อความ (Level 3)", desc: "สื่อสารระหว่างฝ่าย/แผนก" },
  { code: "CIR", label: "CIR — Circular / หนังสือเวียน (Level 3)", desc: "แจ้งเรื่องสำคัญถึงทุกหน่วยงาน" },
  { code: "CTR", label: "CTR — Contract / สัญญา (Level 4)", desc: "สัญญา / ข้อตกลง" },
  { code: "APV", label: "APV — Approval Form / ใบอนุมัติ (Level 4)", desc: "แบบฟอร์มขออนุมัติ" },
  { code: "MOM", label: "MOM — Minutes of Meeting / รายงานประชุม (Level 4)", desc: "บันทึกการประชุม" },
  { code: "POA", label: "POA — Power of Attorney / หนังสือมอบอำนาจ (Level 4)", desc: "เอกสารมอบอำนาจ" },
];

export default function CreateDocumentDrawer({
  open,
  onClose,
  onCreated,
  ctx = "ISO",
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (id: string) => void;
  ctx?: "ISO" | "CORP";
}) {
  const [form] = Form.useForm();
  const [standard, setStandard] = useState<string>();
  const [docType, setDocType] = useState<string>();
  const [saving, setSaving] = useState(false);

  const isCorp = ctx === "CORP";
  const STANDARDS = isCorp ? ["CORP"] : ISO_STANDARDS;
  const DOC_TYPES = isCorp ? CORP_DOC_TYPES : ISO_DOC_TYPES;
  const familyLabel = isCorp ? "Namespace" : "ISO family";

  // In CORP context there is only one namespace — preselect it when the drawer opens.
  useEffect(() => {
    if (!open) return;
    if (isCorp) {
      setStandard("CORP");
      form.setFieldsValue({ standard: "CORP" });
    }
  }, [open, isCorp, form]);

  // clauses + reference docs are filtered by the chosen ISO family (cascade)
  const { data: clauses } = useQuery({
    queryKey: ["clauses", standard],
    queryFn: async () =>
      (await apiClient.get("/clauses/", { params: { standard } })).data,
    enabled: open && !!standard,
  });
  const { data: familyDocs } = useQuery({
    queryKey: ["family-docs", standard],
    queryFn: async () =>
      (await apiClient.get("/documents/", { params: { standard, page_size: 200 } })).data,
    enabled: open && !!standard,
  });
  const { data: categories } = useQuery({
    queryKey: ["categories", standard],
    queryFn: async () => (await apiClient.get("/categories/", { params: { standard } })).data,
    enabled: open && !!standard,
  });

  // area codes available for the chosen family + type (managed via Admin → Categories)
  const areaOptions = (categories ?? [])
    .filter((c: any) => docType && c.path.startsWith(`${standard}/${docType}/`))
    .map((c: any) => ({ value: c.code, label: `${c.code}${c.name ? " — " + c.name : ""}` }));

  const submit = async () => {
    const v = await form.validateFields();
    if (Array.isArray(v.clause)) v.clause = v.clause.join(", ");
    setSaving(true);
    try {
      const { data } = await apiClient.post("/documents/", v);
      message.success(`Created draft ${data.doc_number}`);
      form.resetFields();
      setStandard(undefined);
      setDocType(undefined);
      onCreated(data.id);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Create failed.");
    } finally {
      setSaving(false);
    }
  };

  const docTypeDesc = DOC_TYPES.find((d) => d.code === docType)?.desc;

  return (
    <Drawer
      title="New Document (draft)"
      open={open}
      onClose={onClose}
      width={520}
      extra={
        <Button type="primary" loading={saving} onClick={submit}>
          Create draft
        </Button>
      }
    >
      <Alert
        type="info" showIcon style={{ marginBottom: 16 }}
        message="Create the draft first; then download the template and upload the finished file via Check-in."
      />
      <Form form={form} layout="vertical">
        <Form.Item name="standard" label={familyLabel} rules={[{ required: true }]}>
          <Select
            placeholder={isCorp ? "Corporate Documents" : "Select ISO standard"}
            disabled={isCorp}
            options={STANDARDS.map((s) => ({ value: s, label: s }))}
            onChange={(v) => {
              setStandard(v);
              form.setFieldsValue({ clause: undefined, references: [] });
            }}
          />
        </Form.Item>
        <Form.Item name="doc_type" label="Document type" rules={[{ required: true }]}>
          <Select
            placeholder="Select document type"
            options={DOC_TYPES.map((d) => ({ value: d.code, label: d.label }))}
            onChange={setDocType}
          />
        </Form.Item>
        {docTypeDesc && (
          <Typography.Paragraph type="secondary" style={{ marginTop: -8 }}>
            {docTypeDesc}
          </Typography.Paragraph>
        )}
        <Form.Item
          name="area" label="Area code"
          tooltip="Sub-group within the type (managed in Admin → Categories). Filtered by ISO family + type."
        >
          <Select
            allowClear showSearch optionFilterProp="label"
            disabled={!standard || !docType}
            placeholder={
              !standard || !docType
                ? "Choose family & type first"
                : areaOptions.length
                ? "Select area"
                : "No areas yet — add in Admin → Categories"
            }
            options={areaOptions}
          />
        </Form.Item>
        <Form.Item name="title_en" label="Title (EN)" rules={[{ required: true }]}>
          <Input />
        </Form.Item>
        <Form.Item name="title_th" label="Title (TH)">
          <Input />
        </Form.Item>
        {!isCorp && (
          <Form.Item name="clause" label="ISO clause(s)" tooltip="Managed in Admin → Clauses. Select one or more.">
            <Select
              mode="multiple" allowClear showSearch optionFilterProp="label"
              placeholder={standard ? "Select clause(s)" : "Choose ISO family first"}
              disabled={!standard}
              options={(clauses ?? []).map((c: any) => ({
                value: c.code, label: `${c.code}${c.description ? " — " + c.description : ""}`,
              }))}
            />
          </Form.Item>
        )}
        <Form.Item
          name="references" label="References (associated records)"
          tooltip={`Other documents in the same ${familyLabel}; printed in section 9 and linked on the detail page`}
        >
          <Select
            mode="multiple" allowClear showSearch optionFilterProp="label"
            disabled={!standard}
            placeholder={standard ? "Select referenced documents" : `Choose ${familyLabel} first`}
            options={(familyDocs?.results ?? []).map((d: any) => ({
              value: d.id, label: `${d.doc_number} — ${d.title_en}`,
            }))}
          />
        </Form.Item>
        <Form.Item name="description" label="Description" tooltip="Used in Search scope">
          <Input.TextArea rows={3} />
        </Form.Item>
        <Form.Item name="tags" label="Tags (comma-separated)" tooltip="Used in Search scope">
          <Input placeholder="calibration, balance" />
        </Form.Item>
      </Form>
    </Drawer>
  );
}
