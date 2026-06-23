import { useQuery } from "@tanstack/react-query";
import { Card, Col, Row, Select, Space, Statistic, Table, Tag, Timeline, Typography } from "antd";
import { useState } from "react";
import apiClient from "../api/client";

const STANDARDS = ["ISO9001", "ISO14001", "ISO17025", "ISO45001"];

// Keep ISO-family colors consistent with the Action Plan / Library tags.
const FAMILY_COLOR: Record<string, string> = {
  ISO9001: "blue",
  ISO14001: "green",
  ISO17025: "purple",
  ISO45001: "orange",
};
const FAMILY_ORDER = ["ISO9001", "ISO14001", "ISO17025", "ISO45001"];

// Status colors consistent with the Library page tags.
const STATUS_COLOR: Record<string, string> = {
  draft: "default",
  in_review: "blue",
  pending_approval: "gold",
  published: "green",
  rejected: "red",
  obsolete: "default",
  archived: "default",
};

const ACTION_COLOR: Record<string, string> = {
  create: "blue",
  submit: "cyan",
  review: "geekblue",
  approve: "green",
  publish: "green",
  reject: "red",
  obsolete: "default",
  checkout: "gold",
  checkin: "purple",
  delete: "red",
};

function FamilyBreakdown({ counts }: { counts?: Record<string, number> }) {
  const entries = FAMILY_ORDER.filter((f) => counts?.[f]).map((f) => [f, counts![f]] as const);
  return (
    <Space size={4} wrap style={{ marginTop: 8, minHeight: 22 }}>
      {entries.length === 0 ? (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>—</Typography.Text>
      ) : (
        entries.map(([fam, n]) => (
          <Tag key={fam} color={FAMILY_COLOR[fam]} style={{ marginInlineEnd: 0 }}>
            {fam.replace("ISO", "")}: {n}
          </Tag>
        ))
      )}
    </Space>
  );
}

export default function DashboardHome() {
  const [families, setFamilies] = useState<string[]>([]);
  const { data } = useQuery({
    queryKey: ["dashboard", families],
    queryFn: async () => {
      const params: any = {};
      if (families.length) params.standard = families.join(",");
      return (await apiClient.get("/dashboard/", { params })).data;
    },
  });

  const byStatus = data?.by_status ?? {};
  const byStatusFamily = data?.by_status_family ?? {};
  const statusRows = Object.entries(byStatus).map(([k, v]) => ({
    status: k, count: v, families: byStatusFamily[k] ?? {},
  }));
  const fam = data?.by_family ?? {};

  const cards = [
    { key: "total", title: "Total documents", value: data?.total },
    { key: "review_pending", title: "Awaiting my review", value: data?.review_pending },
    { key: "approval_pending", title: "Awaiting my approval", value: data?.approval_pending },
    { key: "my_drafts", title: "My drafts", value: data?.my_drafts },
    { key: "review_due_soon", title: "Review due soon", value: data?.review_due_soon },
    { key: "my_pending_acks", title: "My pending acks", value: data?.my_pending_acks },
  ];

  return (
    <div>
      <Space style={{ width: "100%", justifyContent: "space-between", marginBottom: 8 }}>
        <Typography.Title level={3} style={{ margin: 0 }}>Dashboard</Typography.Title>
        <Select
          mode="multiple"
          allowClear
          placeholder="All ISO families"
          style={{ minWidth: 240 }}
          value={families}
          onChange={setFamilies}
          options={STANDARDS.map((s) => ({ value: s, label: s }))}
        />
      </Space>
      <Row gutter={[16, 16]}>
        {cards.map((c) => (
          <Col span={4} key={c.key}>
            <Card>
              <Statistic title={c.title} value={c.value ?? 0} />
              <FamilyBreakdown counts={fam[c.key]} />
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={16} style={{ marginTop: 16 }}>
        <Col span={12}>
          <Card title="Documents by status">
            <Table
              rowKey="status"
              pagination={false}
              dataSource={statusRows as any}
              columns={[
                { title: "Status", dataIndex: "status", render: (s: string) => <Tag color={STATUS_COLOR[s]}>{s}</Tag> },
                { title: "Count", dataIndex: "count", width: 70 },
                {
                  title: "By ISO family",
                  dataIndex: "families",
                  render: (f: Record<string, number>) => <FamilyBreakdown counts={f} />,
                },
              ]}
            />
          </Card>
        </Col>
        <Col span={12}>
          <Card title="Recent activity">
            <Timeline
              items={(data?.recent_activity ?? []).map((a: any) => ({
                color: a.action === "reject" || a.action === "delete" ? "red"
                  : a.action === "approve" || a.action === "publish" ? "green"
                  : a.action === "obsolete" ? "gray" : "blue",
                children: (
                  <Space size={4} wrap>
                    <Tag color={ACTION_COLOR[a.action]}>{a.action}</Tag>
                    <span>{a.entity_type}</span>
                    {a.standard && <Tag color={FAMILY_COLOR[a.standard]}>{a.standard.replace("ISO", "")}</Tag>}
                    {a.doc_status && <Tag color={STATUS_COLOR[a.doc_status]}>{a.doc_status}</Tag>}
                    <Typography.Text type="secondary">
                      · {a.actor_name || "system"} · {new Date(a.created_at).toLocaleString()}
                    </Typography.Text>
                  </Space>
                ),
              }))}
            />
          </Card>
        </Col>
      </Row>
    </div>
  );
}
