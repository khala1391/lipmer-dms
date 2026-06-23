import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, DatePicker, Input, Modal, Space, Table, Tag, Typography, message } from "antd";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import dayjs, { Dayjs } from "dayjs";
import apiClient from "../api/client";

const FAMILY_COLOR: Record<string, string> = {
  ISO9001: "blue",
  ISO14001: "green",
  ISO17025: "purple",
  ISO45001: "orange",
};

export default function ApprovalQueuePage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [active, setActive] = useState<any>(null);
  const [comment, setComment] = useState("");
  const [effective, setEffective] = useState<Dayjs | null>(dayjs().add(1, "day"));

  const { data } = useQuery({
    queryKey: ["approval-queue"],
    queryFn: async () => (await apiClient.get("/approvals/queue/")).data,
  });

  const reload = () => {
    setActive(null);
    setComment("");
    qc.invalidateQueries({ queryKey: ["approval-queue"] });
  };

  const approve = async () => {
    await apiClient.post(`/approval-steps/${active.step_id}/approve/`, {
      comment,
      effective_date: effective?.format("YYYY-MM-DD"),
    });
    message.success("Approved & published");
    reload();
  };

  const reject = async () => {
    if (!comment) return message.warning("Comment required to reject");
    await apiClient.post(`/approval-steps/${active.step_id}/reject/`, { comment });
    message.success("Rejected");
    reload();
  };

  return (
    <Card>
      <Typography.Title level={3}>My Approval Queue</Typography.Title>
      <Table
        rowKey="step_id"
        dataSource={data ?? []}
        columns={[
          { title: "Doc No.", defaultSortOrder: "ascend", sorter: (a: any, b: any) => a.document.doc_number.localeCompare(b.document.doc_number, undefined, { numeric: true }), render: (_, r: any) => r.document.doc_number },
          { title: "ISO Family", sorter: (a: any, b: any) => (a.document.standard || "").localeCompare(b.document.standard || ""), render: (_, r: any) => <Tag color={FAMILY_COLOR[r.document.standard]}>{r.document.standard}</Tag> },
          { title: "Title", sorter: (a: any, b: any) => (a.document.title_en || "").localeCompare(b.document.title_en || ""), render: (_, r: any) => r.document.title_en },
          { title: "Version", dataIndex: "version_label", sorter: (a: any, b: any) => a.version_label.localeCompare(b.version_label, undefined, { numeric: true }) },
          {
            title: "Action",
            render: (_, r: any) => (
              <Space>
                <Button onClick={() => navigate(`/documents/${r.document.id}`)}>View</Button>
                <Button type="primary" onClick={() => setActive(r)}>Approve / Reject</Button>
              </Space>
            ),
          },
        ]}
      />
      <Modal
        open={!!active}
        title={`Approve: ${active?.document.doc_number}`}
        onCancel={() => setActive(null)}
        footer={[
          <Button key="reject" danger onClick={reject}>Reject</Button>,
          <Button key="approve" type="primary" onClick={approve}>Approve & Sign</Button>,
        ]}
      >
        <Space direction="vertical" style={{ width: "100%" }}>
          <div>
            Effective date:{" "}
            <DatePicker
              value={effective}
              onChange={setEffective}
              disabledDate={(d: Dayjs) => d && d.isBefore(dayjs().endOf("day"))}
            />
          </div>
          <Input.TextArea
            rows={4}
            placeholder="Comment"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
        </Space>
      </Modal>
    </Card>
  );
}
