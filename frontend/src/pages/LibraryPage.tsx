import { EyeInvisibleOutlined, LockOutlined, PlusOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, Layout, Segmented, Select, Space, Table, Tag, Tooltip, Tree, Typography } from "antd";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import apiClient from "../api/client";
import CreateDocumentDrawer from "../components/CreateDocumentDrawer";
import ExportPdfButton from "../components/ExportPdfButton";
import { useAuthStore } from "../stores/authStore";

const STATUS_COLOR: Record<string, string> = {
  draft: "default",
  in_review: "blue",
  pending_approval: "gold",
  published: "green",
  rejected: "red",
  obsolete: "default",
  archived: "default",
};

const ISO_STANDARDS = ["ISO9001", "ISO14001", "ISO17025", "ISO45001"];
const ISO_TYPES = ["QM", "SOP", "TM", "TMV", "WI", "FM", "QMS", "DOC"];
const CORP_TYPES = ["POL", "MAN", "REG", "BYL", "SOP", "ANN", "ORD", "MEMO", "CIR", "CTR", "APV", "MOM", "POA"];
const STATUSES = ["draft", "in_review", "pending_approval", "rejected", "published", "obsolete", "archived"];

type Ctx = "ISO" | "CORP";

function buildTree(categories: any[]) {
  const byId: Record<string, any> = {};
  categories.forEach((c) => (byId[c.id] = { title: c.name || c.path, key: c.path, raw: c, children: [] }));
  const roots: any[] = [];
  categories.forEach((c) => {
    const node = byId[c.id];
    if (c.parent && byId[c.parent]) byId[c.parent].children.push(node);
    else roots.push(node);
  });
  return roots;
}

export default function LibraryPage() {
  const navigate = useNavigate();
  const { hasPerm } = useAuthStore();
  const [ctx, setCtx] = useState<Ctx>("ISO");
  const [categoryPath, setCategoryPath] = useState<string>();
  const [stdFilter, setStdFilter] = useState<string[]>([]);
  const [typeFilter, setTypeFilter] = useState<string[]>([]);
  const [statusFilter, setStatusFilter] = useState<string[]>([]);
  const [page, setPage] = useState(1);
  const [drawerOpen, setDrawerOpen] = useState(false);

  // Standard scope for the active context: ISO honours the multi-select (or all 4),
  // CORP is the single organizational namespace.
  const standardScope = ctx === "CORP" ? "CORP" : (stdFilter.length ? stdFilter.join(",") : ISO_STANDARDS.join(","));
  const typeOptions = ctx === "CORP" ? CORP_TYPES : ISO_TYPES;

  const switchCtx = (next: Ctx) => {
    setCtx(next);
    setCategoryPath(undefined);
    setStdFilter([]);
    setTypeFilter([]);
    setStatusFilter([]);
    setPage(1);
  };

  const { data: categories } = useQuery({
    queryKey: ["categories", ctx],
    queryFn: async () =>
      (await apiClient.get("/categories/", { params: { standard: standardScope } })).data,
  });

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["documents", ctx, categoryPath, stdFilter, typeFilter, statusFilter, page],
    queryFn: async () => {
      const params: any = { page, page_size: 20, ordering: "doc_number", standard: standardScope };
      if (typeFilter.length) params.doc_type = typeFilter.join(",");
      if (statusFilter.length) params.status = statusFilter.join(",");
      // category subtree filter is applied server-side (boundary-aware path prefix)
      if (categoryPath) params.category_path = categoryPath;
      return (await apiClient.get("/documents/", { params })).data;
    },
  });

  const treeData = useMemo(() => buildTree(categories ?? []), [categories]);

  const columns = useMemo<any[]>(() => {
    const docNoCol = {
      title: "Doc No.",
      dataIndex: "doc_number",
      width: 150,
      defaultSortOrder: "ascend" as const,
      sorter: (a: any, b: any) => a.doc_number.localeCompare(b.doc_number, undefined, { numeric: true }),
      render: (v: string, r: any) => (
        <span>
          {r.checked_out_by && (
            <Tooltip title="Checked out">
              <LockOutlined style={{ color: "#faad14", marginRight: 6 }} />
            </Tooltip>
          )}
          {v}
        </span>
      ),
    };
    const titleCol = {
      title: "Title",
      dataIndex: "title_en",
      sorter: (a: any, b: any) => (a.title_en || "").localeCompare(b.title_en || ""),
      render: (v: string, r: any) => (
        <span>
          {r.accessible === false && (
            <Tooltip title="No access — open to request access">
              <EyeInvisibleOutlined style={{ color: "#bbb", marginRight: 6 }} />
            </Tooltip>
          )}
          {v}
        </span>
      ),
    };
    const typeCol = { title: "Type", dataIndex: "doc_type", width: 70, sorter: (a: any, b: any) => a.doc_type.localeCompare(b.doc_type) };
    const revCol = { title: "Rev", dataIndex: "rev", width: 55, sorter: (a: any, b: any) => a.rev - b.rev };
    const statusCol = {
      title: "Status",
      dataIndex: "status",
      width: 130,
      sorter: (a: any, b: any) => a.status.localeCompare(b.status),
      render: (s: string) => <Tag color={STATUS_COLOR[s]}>{s}</Tag>,
    };
    const tagsCol = {
      title: "Tags",
      dataIndex: "tags",
      width: 160,
      render: (tags: string[]) => (tags?.length ? tags.map((t) => <Tag key={t}>{t}</Tag>) : null),
    };
    if (ctx === "CORP") {
      return [
        docNoCol,
        titleCol,
        typeCol,
        { title: "Dept", dataIndex: "area", width: 80, sorter: (a: any, b: any) => (a.area || "").localeCompare(b.area || "") },
        revCol,
        statusCol,
        { title: "Effective", dataIndex: "effective_date", width: 110, sorter: (a: any, b: any) => (a.effective_date || "").localeCompare(b.effective_date || "") },
        tagsCol,
      ];
    }
    return [
      docNoCol,
      titleCol,
      { title: "Std", dataIndex: "standard", width: 100, sorter: (a: any, b: any) => a.standard.localeCompare(b.standard) },
      typeCol,
      revCol,
      statusCol,
      { title: "Clause", dataIndex: "clause", width: 90, sorter: (a: any, b: any) => (a.clause || "").localeCompare(b.clause || "") },
      tagsCol,
    ];
  }, [ctx]);

  return (
    <Card bodyStyle={{ padding: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", padding: 16, gap: 12, flexWrap: "wrap" }}>
        <Space wrap>
          <Typography.Title level={3} style={{ margin: 0 }}>
            Document Library
          </Typography.Title>
          <Segmented
            value={ctx}
            onChange={(v) => switchCtx(v as Ctx)}
            options={[
              { label: "📐 ISO Standards", value: "ISO" },
              { label: "🏢 เอกสารองค์กร", value: "CORP" },
            ]}
          />
        </Space>
        <Space wrap>
          {ctx === "ISO" && (
            <Select
              mode="multiple" allowClear placeholder="All Std" style={{ minWidth: 160 }} value={stdFilter}
              onChange={(v) => { setStdFilter(v); setPage(1); }}
              options={ISO_STANDARDS.map((s) => ({ value: s, label: s }))}
            />
          )}
          <Select
            mode="multiple" allowClear placeholder="All Type" style={{ minWidth: 150 }} value={typeFilter}
            onChange={(v) => { setTypeFilter(v); setPage(1); }}
            options={typeOptions.map((t) => ({ value: t, label: t }))}
          />
          <Select
            mode="multiple" allowClear placeholder="All status" style={{ minWidth: 180 }} value={statusFilter}
            onChange={(v) => { setStatusFilter(v); setPage(1); }}
            options={STATUSES.map((s) => ({ value: s, label: s }))}
          />
          <ExportPdfButton
            url="/documents/export-pdf/"
            filename="document_library.pdf"
            filters={[
              { name: "standard", label: "Std", options: (ctx === "CORP" ? ["CORP"] : ISO_STANDARDS).map((s) => ({ value: s, label: s })), defaultValue: ctx === "CORP" ? ["CORP"] : stdFilter },
              { name: "doc_type", label: "Type", options: typeOptions.map((t) => ({ value: t, label: t })), defaultValue: typeFilter },
              { name: "status", label: "Status", options: STATUSES.map((s) => ({ value: s, label: s })), defaultValue: statusFilter },
            ]}
          />
          {hasPerm("doc.create") && (
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setDrawerOpen(true)}>
              New Document
            </Button>
          )}
        </Space>
      </div>
      <Layout style={{ background: "#fff" }}>
        <Layout.Sider width={260} style={{ background: "#fafafa", padding: 12 }}>
          <Tree
            treeData={[{ title: "All", key: "", children: treeData }]}
            defaultExpandedKeys={[""]}
            onSelect={(keys) => {
              setCategoryPath((keys[0] as string) || undefined);
              setPage(1);
            }}
          />
        </Layout.Sider>
        <Layout.Content style={{ padding: 12 }}>
          <Table
            rowKey="id"
            loading={isLoading}
            dataSource={data?.results ?? []}
            onRow={(r: any) => ({
              onClick: () => navigate(`/documents/${r.id}`),
              style: { cursor: "pointer" },
            })}
            pagination={{
              current: page,
              pageSize: 20,
              total: data?.count ?? 0,
              onChange: setPage,
              showSizeChanger: false,
            }}
            columns={columns}
          />
        </Layout.Content>
      </Layout>
      <CreateDocumentDrawer
        open={drawerOpen}
        ctx={ctx}
        onClose={() => setDrawerOpen(false)}
        onCreated={(id) => {
          setDrawerOpen(false);
          refetch();
          navigate(`/documents/${id}`);
        }}
      />
    </Card>
  );
}
