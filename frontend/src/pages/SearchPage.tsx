import { CloseOutlined } from "@ant-design/icons";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, Checkbox, Input, Layout, List, Space, Tag, Tooltip, Typography, message } from "antd";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import apiClient from "../api/client";

export default function SearchPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [searchParams] = useSearchParams();
  const initialQ = searchParams.get("q") ?? "";
  const [q, setQ] = useState(initialQ);
  const [submitted, setSubmitted] = useState(initialQ);
  const [filters, setFilters] = useState<Record<string, string>>({});

  const { data, isFetching } = useQuery({
    queryKey: ["search", submitted, filters],
    queryFn: async () =>
      (await apiClient.get("/search/", { params: { q: submitted, ...filters } })).data,
    enabled: submitted.length > 0 || Object.keys(filters).length > 0,
  });

  const { data: saved } = useQuery({
    queryKey: ["saved-searches"],
    queryFn: async () => (await apiClient.get("/saved-searches/")).data,
  });

  const toggleFacet = (field: string, value: string) =>
    setFilters((f) => {
      const next = { ...f };
      if (next[field] === value) delete next[field];
      else next[field] = value;
      return next;
    });

  const save = async () => {
    const name = prompt("Name this search:");
    if (!name) return;
    await apiClient.post("/saved-searches/", { name, query_params: { q: submitted, ...filters } });
    message.success("Saved");
    qc.invalidateQueries({ queryKey: ["saved-searches"] });
  };

  const applySaved = (s: any) => {
    setSubmitted(s.query_params.q || "");
    setQ(s.query_params.q || "");
    const { q: _q, ...rest } = s.query_params;
    setFilters(rest);
  };

  const deleteSaved = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    await apiClient.delete(`/saved-searches/${id}/`);
    message.success("Saved search deleted");
    qc.invalidateQueries({ queryKey: ["saved-searches"] });
  };

  const facets = data?.facets ?? {};

  return (
    <Card>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>Search</Typography.Title>
        <Space>
          {(saved ?? []).map((s: any) => (
            <Button
              key={s.id} size="small" onClick={() => applySaved(s)}
            >
              {s.name}
              <Tooltip title="Delete saved search">
                <CloseOutlined
                  style={{ marginLeft: 6, fontSize: 10 }}
                  onClick={(e) => deleteSaved(e, s.id)}
                />
              </Tooltip>
            </Button>
          ))}
          {(submitted || Object.keys(filters).length > 0) && (
            <Button size="small" type="dashed" onClick={save}>★ Save search</Button>
          )}
        </Space>
      </Space>

      <Input.Search
        style={{ marginTop: 12 }}
        placeholder="Search by code, title, or content (e.g. calibration, SOP-QMS)"
        enterButton size="large" value={q}
        onChange={(e) => setQ(e.target.value)}
        onSearch={(v) => setSubmitted(v)}
        loading={isFetching}
      />

      <Layout style={{ background: "#fff", marginTop: 16 }}>
        <Layout.Sider width={220} style={{ background: "#fafafa", padding: 12 }}>
          <Typography.Text strong>Facets</Typography.Text>
          {["standard", "doc_type", "status"].map((field) => (
            <div key={field} style={{ marginTop: 12 }}>
              <Typography.Text type="secondary">{field}</Typography.Text>
              {(facets[field] ?? []).map((f: any) => (
                <div key={f.value}>
                  <Checkbox
                    checked={filters[field] === f.value}
                    onChange={() => toggleFacet(field, f.value)}
                  >
                    {f.value} ({f.count})
                  </Checkbox>
                </div>
              ))}
            </div>
          ))}
        </Layout.Sider>
        <Layout.Content style={{ padding: "0 16px" }}>
          {data && (
            <List
              header={`${data.count} results`}
              dataSource={data.results}
              renderItem={(item: any) => (
                <List.Item
                  onClick={() => navigate(`/documents/${item.id}`)}
                  style={{ cursor: "pointer" }}
                >
                  <List.Item.Meta
                    title={
                      <span>
                        {item.doc_number} — {item.title_en} <Tag>{item.standard}</Tag>
                        <Tag color="green">{item.status}</Tag>
                      </span>
                    }
                    description={item.title_th}
                  />
                </List.Item>
              )}
            />
          )}
        </Layout.Content>
      </Layout>
    </Card>
  );
}
