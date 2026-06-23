import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, Input, Modal, Radio, Space, Table, Tag, Typography, message } from "antd";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import apiClient from "../api/client";

const FAMILY_COLOR: Record<string, string> = {
  ISO9001: "blue",
  ISO14001: "green",
  ISO17025: "purple",
  ISO45001: "orange",
};

export default function ReviewQueuePage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [active, setActive] = useState<any>(null);
  const [recommendation, setRecommendation] = useState("approve");
  const [comment, setComment] = useState("");

  const { data } = useQuery({
    queryKey: ["review-queue"],
    queryFn: async () => (await apiClient.get("/review/queue/")).data,
  });

  const submit = async () => {
    await apiClient.post(`/approval-steps/${active.step_id}/review/`, {
      recommendation,
      comment,
    });
    message.success("Review submitted");
    setActive(null);
    setComment("");
    qc.invalidateQueries({ queryKey: ["review-queue"] });
  };

  return (
    <Card>
      <Typography.Title level={3}>My Review Queue</Typography.Title>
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
                <Button type="primary" onClick={() => setActive(r)}>Review</Button>
              </Space>
            ),
          },
        ]}
      />
      <Modal
        open={!!active}
        title={`Review: ${active?.document.doc_number}`}
        onCancel={() => setActive(null)}
        onOk={submit}
        okText="Submit review"
      >
        <Space direction="vertical" style={{ width: "100%" }}>
          <Radio.Group
            value={recommendation}
            onChange={(e) => setRecommendation(e.target.value)}
          >
            <Radio value="approve">Recommend approve</Radio>
            <Radio value="changes_requested">Changes requested</Radio>
          </Radio.Group>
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
