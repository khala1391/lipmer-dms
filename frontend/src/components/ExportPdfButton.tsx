import { useState } from "react";
import { Button, Modal, Form, Select, message } from "antd";
import { FilePdfOutlined } from "@ant-design/icons";
import { downloadPdf } from "../api/download";

export interface ExportFilter {
  name: string;
  label: string;
  options: { value: string; label: string }[];
  defaultValue?: string[];
}

/** "Export PDF" button: opens a modal of multi-select filters, then downloads
 * the filtered list PDF (comma-joined params). */
export default function ExportPdfButton({
  url, filename, filters,
}: {
  url: string;
  filename: string;
  filters: ExportFilter[];
}) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [form] = Form.useForm();

  const initialValues = Object.fromEntries(
    filters.filter((f) => f.defaultValue?.length).map((f) => [f.name, f.defaultValue])
  );

  const run = async (vals: Record<string, string[] | undefined>) => {
    setLoading(true);
    try {
      const params: Record<string, string> = {};
      Object.entries(vals).forEach(([k, v]) => {
        if (v && v.length) params[k] = v.join(",");
      });
      await downloadPdf(url, params, filename);
      setOpen(false);
    } catch {
      message.error("Export failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <Button icon={<FilePdfOutlined />} onClick={() => setOpen(true)}>Export PDF</Button>
      <Modal
        title="Export PDF"
        open={open}
        onOk={() => form.submit()}
        onCancel={() => setOpen(false)}
        confirmLoading={loading}
        okText="Download"
        destroyOnHidden
      >
        <Form form={form} layout="vertical" onFinish={run} initialValues={initialValues}>
          {filters.map((f) => (
            <Form.Item key={f.name} name={f.name} label={f.label}>
              <Select mode="multiple" allowClear placeholder={`All ${f.label.toLowerCase()}`}
                options={f.options} />
            </Form.Item>
          ))}
          {filters.length === 0 && (
            <p>Download the full list as a PDF.</p>
          )}
        </Form>
      </Modal>
    </>
  );
}
