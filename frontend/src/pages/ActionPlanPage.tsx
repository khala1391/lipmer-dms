import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  ExclamationCircleOutlined,
  MinusCircleOutlined,
  PlusOutlined,
  SyncOutlined,
} from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Calendar,
  Card,
  Descriptions,
  List,
  Modal,
  Popconfirm,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
  message,
} from "antd";
import type { Dayjs } from "dayjs";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import apiClient from "../api/client";
import { useAuthStore } from "../stores/authStore";
import ActionItemDrawer, {
  CATEGORY_OPTIONS,
  STATUS_OPTIONS,
} from "../components/ActionItemDrawer";
import ExportPdfButton from "../components/ExportPdfButton";

const STANDARDS = ["ISO9001", "ISO14001", "ISO17025", "ISO45001"];

// ISO family → distinct color (tag) for quick visual grouping.
const FAMILY_COLOR: Record<string, string> = {
  ISO9001: "blue",
  ISO14001: "green",
  ISO17025: "purple",
  ISO45001: "orange",
};

const STATUS_COLOR: Record<string, string> = {
  planned: "default",
  in_progress: "processing",
  done: "success",
  overdue: "error",
  cancelled: "warning",
};

// Category → tag color (differentiates the kind of activity at a glance).
const CATEGORY_COLOR: Record<string, string> = {
  gap_analysis: "geekblue",
  implementation: "cyan",
  training: "blue",
  internal_audit: "volcano",
  management_review: "magenta",
  quality_control: "green",
  calibration: "gold",
  capa: "red",
  monitoring: "lime",
  risk: "orange",
  other: "default",
};

const CAT_LABEL = Object.fromEntries(CATEGORY_OPTIONS.map((c) => [c.value, c.label]));
const STATUS_LABEL = Object.fromEntries(STATUS_OPTIONS.map((s) => [s.value, s.label]));

const STATUS_ICON: Record<string, React.ReactNode> = {
  planned: <ClockCircleOutlined />,
  in_progress: <SyncOutlined spin />,
  done: <CheckCircleOutlined />,
  overdue: <ExclamationCircleOutlined />,
  cancelled: <MinusCircleOutlined />,
};

const FamilyTag = ({ s }: { s: string }) => <Tag color={FAMILY_COLOR[s] ?? "default"}>{s}</Tag>;
const CategoryTag = ({ c }: { c: string }) => (
  <Tag color={CATEGORY_COLOR[c] ?? "default"}>{CAT_LABEL[c] ?? c}</Tag>
);
const StatusTag = ({ s }: { s: string }) => (
  <Tag color={STATUS_COLOR[s]} icon={STATUS_ICON[s]}>
    {STATUS_LABEL[s] ?? s}
  </Tag>
);

// Render comma-separated clause codes as links to Search (existing, indexes clause).
function ClauseLinks({ value }: { value?: string }) {
  const navigate = useNavigate();
  if (!value) return <>—</>;
  const codes = value.split(",").map((s) => s.trim()).filter(Boolean);
  return (
    <Space size={4} wrap>
      {codes.map((code) => (
        <a
          key={code}
          onClick={(e) => {
            e.stopPropagation();
            navigate(`/search?q=${encodeURIComponent(code)}`);
          }}
        >
          {code}
        </a>
      ))}
    </Space>
  );
}

export default function ActionPlanPage() {
  const { hasPerm } = useAuthStore();
  const canManage = hasPerm("action_plan.manage");

  const [standard, setStandard] = useState<string[]>([]);
  const [category, setCategory] = useState<string[]>([]);
  const [statusFilter, setStatusFilter] = useState<string[]>([]);
  const [responsible, setResponsible] = useState<string[]>([]);
  const [frequency, setFrequency] = useState<string[]>([]);
  const [view, setView] = useState<string | number>("Table");
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("due_date");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editItem, setEditItem] = useState<any | null>(null);
  const [detailItem, setDetailItem] = useState<any | null>(null);
  const [dayModal, setDayModal] = useState<string | null>(null); // "YYYY-MM-DD"
  const [monthFam, setMonthFam] = useState<{ month: string; fam: string } | null>(null);

  const baseParams = () => {
    const p: any = {};
    if (standard.length) p.standard = standard.join(",");
    if (category.length) p.category = category.join(",");
    if (statusFilter.length) p.status = statusFilter.join(",");
    if (responsible.length) p.responsible = responsible.join(",");
    if (frequency.length) p.frequency = frequency.join(",");
    return p;
  };

  // distinct responsible/frequency values for the filter dropdowns (scoped to family)
  const { data: facets } = useQuery({
    queryKey: ["action-item-facets", standard],
    queryFn: async () => {
      const params: any = {};
      if (standard.length) params.standard = standard.join(",");
      return (await apiClient.get("/action-items/facets/", { params })).data;
    },
  });
  const responsibleOpts = (facets?.responsible ?? []).map((v: string) => ({ value: v, label: v }));
  const frequencyOpts = (facets?.frequency ?? []).map((v: string) => ({ value: v, label: v }));

  // Table view: server-side pagination + ordering
  const tableQuery = useQuery({
    queryKey: ["action-items", "table", standard, category, statusFilter, responsible, frequency, page, ordering],
    queryFn: async () => {
      const params = { ...baseParams(), page, page_size: 20, ordering };
      return (await apiClient.get("/action-items/", { params })).data;
    },
    enabled: view === "Table",
  });

  // Calendar view: fetch the whole filtered set (calendar is a full-period overview)
  const calendarQuery = useQuery({
    queryKey: ["action-items", "calendar", standard, category, statusFilter, responsible, frequency],
    queryFn: async () => {
      const params = { ...baseParams(), page_size: 1000, ordering: "due_date" };
      return (await apiClient.get("/action-items/", { params })).data;
    },
    enabled: view === "Calendar",
  });

  const refetch = () => {
    tableQuery.refetch();
    calendarQuery.refetch();
  };

  const tableItems: any[] = tableQuery.data?.results ?? [];
  const calItems: any[] = calendarQuery.data?.results ?? calendarQuery.data ?? [];

  const remove = async (id: string) => {
    try {
      await apiClient.delete(`/action-items/${id}/`);
      message.success("Deleted.");
      refetch();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || "Delete failed.");
    }
  };

  const openCreate = () => {
    setEditItem(null);
    setDrawerOpen(true);
  };
  const openEdit = (item: any) => {
    setEditItem(item);
    setDrawerOpen(true);
  };

  // group calendar items by ISO date (month grid) and by YYYY-MM (year grid)
  const byDate = useMemo(() => {
    const m: Record<string, any[]> = {};
    for (const it of calItems) {
      if (!it.due_date) continue;
      (m[it.due_date] ??= []).push(it);
    }
    return m;
  }, [calItems]);

  const byMonth = useMemo(() => {
    const m: Record<string, any[]> = {};
    for (const it of calItems) {
      if (!it.due_date) continue;
      const key = it.due_date.slice(0, 7); // "YYYY-MM"
      (m[key] ??= []).push(it);
    }
    return m;
  }, [calItems]);

  const unscheduled = calItems.filter((it) => !it.due_date);

  const onTableChange = (_pagination: any, _filters: any, sorter: any) => {
    if (sorter && sorter.field) {
      const dir = sorter.order === "descend" ? "-" : "";
      setOrdering(sorter.order ? `${dir}${sorter.field}` : "due_date");
      setPage(1);
    }
  };

  const actionButtons = (r: any) => (
    <Space>
      <Button size="small" onClick={(e) => { e.stopPropagation(); openEdit(r); }}>
        Edit
      </Button>
      <Popconfirm
        title="Delete this item?"
        onConfirm={() => remove(r.id)}
        onCancel={(e) => e?.stopPropagation()}
      >
        <Button size="small" danger onClick={(e) => e.stopPropagation()}>
          Delete
        </Button>
      </Popconfirm>
    </Space>
  );

  const columns = [
    {
      title: "Family",
      dataIndex: "standard",
      key: "standard",
      width: 110,
      sorter: true,
      render: (s: string) => <FamilyTag s={s} />,
    },
    { title: "Title", dataIndex: "title", key: "title", sorter: true },
    {
      title: "Category",
      dataIndex: "category",
      key: "category",
      sorter: true,
      render: (c: string) => <CategoryTag c={c} />,
      width: 160,
    },
    {
      title: "Clause",
      dataIndex: "clause_ref",
      key: "clause_ref",
      width: 150,
      render: (v: string) => <ClauseLinks value={v} />,
    },
    { title: "Responsible", dataIndex: "responsible", key: "responsible", width: 150 },
    { title: "Frequency", dataIndex: "frequency", key: "frequency", width: 130 },
    {
      title: "Due",
      dataIndex: "due_date",
      key: "due_date",
      width: 110,
      sorter: true,
      render: (d: string) => d || <Typography.Text type="secondary">—</Typography.Text>,
    },
    {
      title: "Status",
      dataIndex: "status",
      key: "status",
      width: 120,
      sorter: true,
      render: (s: string) => <StatusTag s={s} />,
    },
    ...(canManage
      ? [{ title: "Actions", key: "actions", width: 150, render: (_: any, r: any) => actionButtons(r) }]
      : []),
  ];

  // Month grid: list each day's items. Year grid: per-family counts for the month.
  const cellRender = (value: Dayjs, info: { type: string }) => {
    if (info.type === "month") {
      const monthKey = value.format("YYYY-MM");
      const monthItems = byMonth[monthKey] ?? [];
      if (!monthItems.length) return null;
      const byFam: Record<string, number> = {};
      for (const it of monthItems) byFam[it.standard] = (byFam[it.standard] ?? 0) + 1;
      return (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            columnGap: 8,
            rowGap: 2,
            fontSize: 11,
          }}
        >
          {Object.entries(byFam).map(([fam, n]) => (
            <a
              key={fam}
              onClick={(e) => { e.stopPropagation(); setMonthFam({ month: monthKey, fam }); }}
              style={{ whiteSpace: "nowrap" }}
            >
              <Badge color={FAMILY_COLOR[fam]} text={<span style={{ fontSize: 11 }}>{`${fam}: ${n}`}</span>} />
            </a>
          ))}
        </div>
      );
    }
    const dayItems = byDate[value.format("YYYY-MM-DD")] ?? [];
    return (
      <ul style={{ margin: 0, padding: 0, listStyle: "none", fontSize: 11, lineHeight: "15px" }}>
        {dayItems.map((it) => (
          <li
            key={it.id}
            style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}
          >
            <Tooltip title={`${it.standard} · ${CAT_LABEL[it.category] ?? it.category} · ${it.title}`}>
              <Badge
                color={FAMILY_COLOR[it.standard]}
                text={
                  <span style={{ fontSize: 11, color: it.status === "overdue" ? "#cf1322" : undefined }}>
                    {it.title}
                  </span>
                }
              />
            </Tooltip>
          </li>
        ))}
      </ul>
    );
  };

  return (
    <Card
      title="Action Plan"
      extra={
        <Space wrap>
          <Select
            mode="multiple"
            allowClear
            placeholder="All ISO families"
            style={{ minWidth: 180 }}
            value={standard}
            onChange={(v) => { setStandard(v); setPage(1); }}
            options={STANDARDS.map((s) => ({ value: s, label: s }))}
          />
          <Select
            mode="multiple"
            allowClear
            placeholder="All categories"
            style={{ minWidth: 180 }}
            value={category}
            onChange={(v) => { setCategory(v); setPage(1); }}
            options={CATEGORY_OPTIONS}
          />
          <Select
            mode="multiple"
            allowClear
            placeholder="All statuses"
            style={{ minWidth: 160 }}
            value={statusFilter}
            onChange={(v) => { setStatusFilter(v); setPage(1); }}
            options={STATUS_OPTIONS}
          />
          <Select
            mode="multiple"
            allowClear
            placeholder="All responsible"
            style={{ minWidth: 180 }}
            value={responsible}
            onChange={(v) => { setResponsible(v); setPage(1); }}
            options={responsibleOpts}
          />
          <Select
            mode="multiple"
            allowClear
            placeholder="All frequency"
            style={{ minWidth: 160 }}
            value={frequency}
            onChange={(v) => { setFrequency(v); setPage(1); }}
            options={frequencyOpts}
          />
          <Segmented value={view} onChange={setView} options={["Table", "Calendar"]} />
          <ExportPdfButton
            url="/action-items/export-pdf/"
            filename="action_plan.pdf"
            filters={[
              { name: "standard", label: "ISO family", options: STANDARDS.map((s) => ({ value: s, label: s })), defaultValue: standard },
              { name: "category", label: "Category", options: CATEGORY_OPTIONS, defaultValue: category },
              { name: "status", label: "Status", options: STATUS_OPTIONS, defaultValue: statusFilter },
              { name: "responsible", label: "Responsible", options: responsibleOpts, defaultValue: responsible },
              { name: "frequency", label: "Frequency", options: frequencyOpts, defaultValue: frequency },
            ]}
          />
          {canManage && (
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              New
            </Button>
          )}
        </Space>
      }
    >
      {view === "Table" ? (
        <Table
          rowKey="id"
          size="small"
          loading={tableQuery.isLoading}
          dataSource={tableItems}
          columns={columns as any}
          onChange={onTableChange}
          onRow={(r: any) => ({
            onClick: () => setDetailItem(r),
            style: { cursor: "pointer" },
          })}
          pagination={{
            current: page,
            pageSize: 20,
            total: tableQuery.data?.count ?? 0,
            onChange: setPage,
            showSizeChanger: false,
            showTotal: (t) => `${t} items`,
          }}
        />
      ) : (
        <>
          <Calendar
            cellRender={cellRender}
            onSelect={(d, info) => {
              if (info.source === "date") {
                const key = d.format("YYYY-MM-DD");
                if ((byDate[key] ?? []).length) setDayModal(key);
              }
            }}
          />
          <Typography.Title level={5} style={{ marginTop: 16 }}>
            Unscheduled (no due date) — {unscheduled.length}
          </Typography.Title>
          <List
            size="small"
            bordered
            loading={calendarQuery.isLoading}
            dataSource={unscheduled}
            renderItem={(it) => (
              <List.Item
                actions={[
                  <a key="v" onClick={() => setDetailItem(it)}>View</a>,
                  ...(canManage ? [<a key="e" onClick={() => openEdit(it)}>Edit</a>] : []),
                ]}
              >
                <Space>
                  <FamilyTag s={it.standard} />
                  <CategoryTag c={it.category} />
                  <StatusTag s={it.status} />
                  <span>{it.title}</span>
                  {it.frequency && (
                    <Typography.Text type="secondary">({it.frequency})</Typography.Text>
                  )}
                </Space>
              </List.Item>
            )}
          />
        </>
      )}

      <ActionItemDrawer
        open={drawerOpen}
        item={editItem}
        defaultStandard={standard[0] ?? "ISO17025"}
        onClose={() => setDrawerOpen(false)}
        onSaved={refetch}
      />

      <Modal
        open={!!detailItem}
        title={detailItem?.title}
        onCancel={() => setDetailItem(null)}
        width={640}
        footer={
          canManage && detailItem
            ? [
                <Button key="edit" onClick={() => { const it = detailItem; setDetailItem(null); openEdit(it); }}>
                  Edit
                </Button>,
                <Button key="close" type="primary" onClick={() => setDetailItem(null)}>
                  Close
                </Button>,
              ]
            : [<Button key="close" type="primary" onClick={() => setDetailItem(null)}>Close</Button>]
        }
      >
        {detailItem && (
          <Descriptions bordered size="small" column={2}>
            <Descriptions.Item label="ISO family"><FamilyTag s={detailItem.standard} /></Descriptions.Item>
            <Descriptions.Item label="Category"><CategoryTag c={detailItem.category} /></Descriptions.Item>
            <Descriptions.Item label="Clause(s)" span={2}>
              <ClauseLinks value={detailItem.clause_ref} />
            </Descriptions.Item>
            <Descriptions.Item label="Responsible">{detailItem.responsible || "—"}</Descriptions.Item>
            <Descriptions.Item label="Frequency">{detailItem.frequency || "—"}</Descriptions.Item>
            <Descriptions.Item label="Due date">{detailItem.due_date || "—"}</Descriptions.Item>
            <Descriptions.Item label="Status">
              <StatusTag s={detailItem.status} />
            </Descriptions.Item>
            <Descriptions.Item label="Source">{detailItem.source_doc || "—"}</Descriptions.Item>
            <Descriptions.Item label="Assigned to">{detailItem.assigned_to_name || "—"}</Descriptions.Item>
            <Descriptions.Item label="Description" span={2}>
              {detailItem.description || "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Created by">{detailItem.created_by_name || "—"}</Descriptions.Item>
            <Descriptions.Item label="Created at">
              {detailItem.created_at ? detailItem.created_at.slice(0, 10) : "—"}
            </Descriptions.Item>
          </Descriptions>
        )}
      </Modal>

      <Modal
        open={!!dayModal}
        title={dayModal ? `Items due ${dayModal}` : ""}
        onCancel={() => setDayModal(null)}
        footer={[<Button key="close" type="primary" onClick={() => setDayModal(null)}>Close</Button>]}
        width={640}
      >
        <List
          size="small"
          dataSource={dayModal ? byDate[dayModal] ?? [] : []}
          renderItem={(it) => (
            <List.Item
              style={{ cursor: "pointer" }}
              onClick={() => { setDayModal(null); setDetailItem(it); }}
              actions={canManage ? [<a key="e" onClick={(e) => { e.stopPropagation(); setDayModal(null); openEdit(it); }}>Edit</a>] : []}
            >
              <Space wrap>
                <FamilyTag s={it.standard} />
                <CategoryTag c={it.category} />
                <StatusTag s={it.status} />
                <span>{it.title}</span>
              </Space>
            </List.Item>
          )}
        />
      </Modal>

      <Modal
        open={!!monthFam}
        title={monthFam ? `${monthFam.fam} — ${monthFam.month}` : ""}
        onCancel={() => setMonthFam(null)}
        footer={[<Button key="close" type="primary" onClick={() => setMonthFam(null)}>Close</Button>]}
        width={680}
      >
        <List
          size="small"
          dataSource={
            monthFam
              ? (byMonth[monthFam.month] ?? []).filter((it) => it.standard === monthFam.fam)
              : []
          }
          renderItem={(it) => (
            <List.Item
              style={{ cursor: "pointer" }}
              onClick={() => { setMonthFam(null); setDetailItem(it); }}
              actions={canManage ? [<a key="e" onClick={(e) => { e.stopPropagation(); setMonthFam(null); openEdit(it); }}>Edit</a>] : []}
            >
              <Space wrap>
                <CategoryTag c={it.category} />
                <StatusTag s={it.status} />
                <span>{it.title}</span>
                {it.due_date && <Typography.Text type="secondary">{it.due_date}</Typography.Text>}
              </Space>
            </List.Item>
          )}
        />
      </Modal>
    </Card>
  );
}
