import { ArrowLeftOutlined, UploadOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import {
  Alert, Button, Card, Descriptions, Form, Input, Modal, Select, Space, Steps, Table, Tabs, Tag,
  Tooltip, Typography, Upload, message,
} from "antd";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { renderAsync } from "docx-preview";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import apiClient, { API_BASE_URL } from "../api/client";
import { useAuthStore } from "../stores/authStore";

function DocxPreview({ docId, token }: { docId: string; token: string | null }) {
  const ref = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    fetch(`${API_BASE_URL}/documents/${docId}/preview/`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => (r.ok ? r.blob() : Promise.reject()))
      .then(async (blob) => {
        if (cancelled || !ref.current) return;
        ref.current.innerHTML = "";
        await renderAsync(blob, ref.current, undefined, {
          className: "docx",
          inWrapper: true,
          ignoreWidth: false,
          ignoreHeight: false,
          breakPages: true,
        });
        if (!cancelled) setState("ok");
      })
      .catch(() => !cancelled && setState("error"));
    return () => { cancelled = true; };
  }, [docId, token]);

  return (
    <div>
      {state === "loading" && <Typography.Text type="secondary">Rendering document…</Typography.Text>}
      {state === "error" && <Alert type="warning" showIcon message="Could not render the document preview." />}
      <div
        ref={ref}
        style={{
          background: "#f5f5f5", padding: 16, borderRadius: 4,
          maxHeight: 720, overflow: "auto", display: state === "ok" ? "block" : "none",
        }}
      />
    </div>
  );
}

function DiffViewer({ raw }: { raw: string }) {
  if (!raw || raw === "(no textual difference)") {
    return <Typography.Text type="secondary">(no textual difference)</Typography.Text>;
  }
  const lines = raw.split("\n");
  // show only changed lines (+/-) and hunk headers (@@), skip file header lines (---/+++)
  const visible = lines.filter((l) => /^(\+\+\+|---|@@|\+|-)/.test(l) && !/^(\+\+\+|---)/.test(l));
  if (visible.length === 0) {
    return <Typography.Text type="secondary">(no textual difference)</Typography.Text>;
  }
  return (
    <div style={{ maxHeight: 400, overflow: "auto", fontFamily: "monospace", fontSize: 13 }}>
      {visible.map((line, i) => {
        const isAdd = line.startsWith("+");
        const isDel = line.startsWith("-");
        const isHunk = line.startsWith("@@");
        return (
          <div
            key={i}
            style={{
              background: isAdd ? "#f0fff4" : isDel ? "#fff0f0" : "#f5f5f5",
              color: isAdd ? "#237804" : isDel ? "#a8071a" : "#595959",
              padding: "1px 8px",
              whiteSpace: "pre-wrap",
              wordBreak: "break-all",
              borderLeft: `3px solid ${isAdd ? "#52c41a" : isDel ? "#ff4d4f" : "#d9d9d9"}`,
              marginBottom: 1,
            }}
          >
            {isHunk ? line : line.slice(1) || " "}
          </div>
        );
      })}
    </div>
  );
}

const STATUS_COLOR: Record<string, string> = {
  draft: "default", in_review: "blue", pending_approval: "gold",
  published: "green", rejected: "red", obsolete: "default",
};

export default function DocumentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const token = useAuthStore((s) => s.accessToken);
  const me = useAuthStore((s) => s.user);
  const [downloadOpen, setDownloadOpen] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [checkinOpen, setCheckinOpen] = useState(false);
  const [checkinFile, setCheckinFile] = useState<File | null>(null);
  const [chainReviewers, setChainReviewers] = useState<string[]>([]);
  const [chainApprovers, setChainApprovers] = useState<string[]>([]);
  const [selectedVersions, setSelectedVersions] = useState<string[]>([]);
  const [compareData, setCompareData] = useState<any>(null);
  const [distOpen, setDistOpen] = useState(false);
  const [distUsers, setDistUsers] = useState<string[]>([]);
  const [distRows, setDistRows] = useState<{ copy_no: string; holder: string; location: string }[]>([]);
  const [reqOpen, setReqOpen] = useState(false);
  const [reqReason, setReqReason] = useState("");
  const [reqPermission, setReqPermission] = useState("read");
  const [obsoleteOpen, setObsoleteOpen] = useState(false);
  const [obsoleteText, setObsoleteText] = useState("");
  const [editOpen, setEditOpen] = useState(false);
  const [editForm] = Form.useForm();

  const { data: doc, refetch } = useQuery({
    queryKey: ["document", id],
    queryFn: async () => (await apiClient.get(`/documents/${id}/`)).data,
  });
  const { data: audit } = useQuery({
    queryKey: ["document-audit", id],
    queryFn: async () => (await apiClient.get(`/documents/${id}/audit/`)).data,
  });
  const { data: acl } = useQuery({
    queryKey: ["document-acl", id],
    queryFn: async () => (await apiClient.get(`/acl/`, { params: { document: id } })).data,
  });
  const { data: users } = useQuery({
    queryKey: ["users-lite"],
    queryFn: async () => (await apiClient.get(`/accounts/users-lite/`)).data,
    enabled: submitOpen || distOpen,
  });
  const { data: ackStatus } = useQuery({
    queryKey: ["ack-status", id],
    queryFn: async () => (await apiClient.get(`/documents/${id}/ack-status/`)).data,
  });
  const { data: clauseOpts } = useQuery({
    queryKey: ["clauses", doc?.standard],
    queryFn: async () => (await apiClient.get(`/clauses/`, { params: { standard: doc.standard } })).data,
    enabled: editOpen && !!doc?.standard,
  });
  const { data: familyDocs } = useQuery({
    queryKey: ["family-docs", doc?.standard],
    queryFn: async () => (await apiClient.get(`/documents/`, { params: { standard: doc.standard, page_size: 500 } })).data,
    enabled: editOpen && !!doc?.standard,
  });

  if (!doc) return null;
  const perms: string[] = doc.my_permissions ?? [];
  const isObsolete = doc.status === "obsolete";

  const fetchDownload = (path: string, filename: string) => {
    fetch(`${API_BASE_URL}${path}`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.blob() : Promise.reject()))
      .then((blob) => {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = filename;
        a.click();
      })
      .catch(() => message.error("Download failed"));
  };
  const downloadTemplate = () =>
    fetchDownload(`/documents/${id}/template/`, `${doc.doc_number}_template.docx`);

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn();
      message.success(ok);
      refetch();
    } catch (e: any) {
      // surface the backend's explanation + a suggestion instead of a generic failure
      const data = e?.response?.data;
      const firstField =
        data && typeof data === "object" ? (Object.values(data)[0] as any) : null;
      const detail =
        data?.detail ||
        (Array.isArray(firstField) ? firstField[0] : null) ||
        null;
      const status = e?.response?.status;
      let hint = "";
      if (status === 403) hint = " — you may not have permission; try Request access.";
      else if (status === 409) hint = " — the document is not in the right state for this action.";
      message.error(detail ? `${detail}${hint}` : `Action failed${hint || " (permission/state)."}`);
    }
  };

  const doSubmit = async () => {
    const chain = [
      ...chainReviewers.map((u) => ({ order: 1, type: "review", approver_id: u })),
      ...chainApprovers.map((u, i) => ({ order: 2 + i, type: "approve", approver_id: u })),
    ];
    await act(() => apiClient.post(`/documents/${id}/submit/`, { chain }), "Submitted for review");
    setSubmitOpen(false);
  };

  const submit = async () => {
    if (chainReviewers.length === 0) return message.warning("Select at least one reviewer.");
    if (chainApprovers.length === 0) return message.warning("Select at least one approver.");
    // warn (allow) if the same person is both a reviewer and an approver
    const overlap = chainReviewers.filter((u) => chainApprovers.includes(u));
    if (overlap.length > 0) {
      Modal.confirm({
        title: "Same person reviews and approves",
        content:
          "One or more people are set as both reviewer and approver. ISO best practice keeps these roles separate. Proceed anyway?",
        okText: "Proceed",
        onOk: doSubmit,
      });
      return;
    }
    await doSubmit();
  };

  const checkin = async () => {
    if (!checkinFile) return message.warning("Select a file.");
    const fd = new FormData();
    fd.append("file", checkinFile);
    await act(
      () => apiClient.post(`/documents/${id}/checkin/`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      }),
      "Checked in (new version)"
    );
    setCheckinOpen(false);
    setCheckinFile(null);
  };

  const doCompare = async () => {
    if (selectedVersions.length !== 2) return message.warning("Select exactly 2 versions.");
    const { data } = await apiClient.get(`/documents/${id}/compare/`, {
      params: { from: selectedVersions[0], to: selectedVersions[1] },
    });
    setCompareData(data);
  };

  const openDistribution = async () => {
    setDistUsers([]);
    setDistRows((doc.distribution_rows ?? []).map((r: any) => ({
      copy_no: r.copy_no, holder: r.holder, location: r.location,
    })));
    try {
      const { data } = await apiClient.get(`/documents/${id}/distribution/`);
      setDistUsers((data.users ?? []).map((u: any) => u.id));
      if (data.rows?.length) setDistRows(data.rows.map((r: any) => ({
        copy_no: r.copy_no, holder: r.holder, location: r.location,
      })));
    } catch { /* fall back to detail data */ }
    setDistOpen(true);
  };

  const saveDistribution = async () => {
    await act(
      () => apiClient.post(`/documents/${id}/distribution/`, { users: distUsers, rows: distRows }),
      "Distribution updated"
    );
    setDistOpen(false);
  };

  const addDistRow = () => setDistRows((r) => [...r, { copy_no: "", holder: "", location: "" }]);
  const setDistRow = (i: number, k: string, v: string) =>
    setDistRows((rows) => rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const removeDistRow = (i: number) => setDistRows((rows) => rows.filter((_, j) => j !== i));

  const openEdit = () => {
    editForm.setFieldsValue({
      title_en: doc.title_en,
      title_th: doc.title_th,
      description: doc.description,
      clause: doc.clause ? doc.clause.split(",").map((c: string) => c.trim()).filter(Boolean) : [],
      tags: doc.tags ?? [],
      references: (doc.references ?? []).map((r: any) => r.id),
    });
    setEditOpen(true);
  };

  const saveEdit = async () => {
    const v = await editForm.validateFields();
    await act(
      () =>
        apiClient.patch(`/documents/${id}/`, {
          title_en: v.title_en,
          title_th: v.title_th,
          description: v.description,
          clause: (v.clause || []).join(", "),
          tags: v.tags || [],
          references: v.references || [],
        }),
      "Document details updated"
    );
    setEditOpen(false);
  };

  const requestAccess = async () => {
    if (!reqReason.trim()) return message.warning("Please give a brief reason for the request.");
    await act(
      () => apiClient.post(`/access-requests/`, { document: id, permission: reqPermission, reason: reqReason }),
      "Access request submitted — a Document Controller will review it."
    );
    setReqOpen(false);
    setReqReason("");
  };

  const userOptions = (users ?? []).map((u: any) => ({
    value: u.id,
    label: `${u.username} (${u.roles.join("/") || "no role"})`,
  }));

  const checkedOutByMe = doc.checked_out_by === me?.id;

  return (
    <Card>
      <Button
        type="link"
        icon={<ArrowLeftOutlined />}
        style={{ paddingLeft: 0, marginBottom: 8 }}
        onClick={() => navigate(-1)}
      >
        Back
      </Button>
      <Space style={{ width: "100%", justifyContent: "space-between" }} align="start">
        <div>
          <Typography.Title level={3} style={{ marginBottom: 0 }}>
            {doc.doc_number} — {doc.title_en}
          </Typography.Title>
          <Typography.Text type="secondary">{doc.title_th}</Typography.Text>
        </div>
        <Tag color={STATUS_COLOR[doc.status]}>{doc.status} · Rev {doc.rev}</Tag>
      </Space>

      {isObsolete && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: 12 }}
          message="OBSOLETE — DO NOT USE"
          description="This controlled document has been withdrawn and is retained for reference only."
        />
      )}

      <Descriptions bordered size="small" column={2} style={{ marginTop: 16 }}>
        <Descriptions.Item label="Standard">{doc.standard}</Descriptions.Item>
        <Descriptions.Item label="Type">{doc.doc_type} (L{doc.level})</Descriptions.Item>
        <Descriptions.Item label="Category">{doc.category_path}</Descriptions.Item>
        <Descriptions.Item label="Clause">{doc.clause || "-"}</Descriptions.Item>
        <Descriptions.Item label="SOP ref">{doc.sop_ref || "-"}</Descriptions.Item>
        <Descriptions.Item label="Effective">{doc.effective_date_raw || doc.effective_date || "-"}</Descriptions.Item>
        <Descriptions.Item label="Review due">{doc.review_due_date || "-"}</Descriptions.Item>
        <Descriptions.Item label="Current version">{doc.current_version_label || "-"}</Descriptions.Item>
        <Descriptions.Item label="Tags" span={2}>
          {doc.tags?.length ? doc.tags.map((t: string) => <Tag key={t}>{t}</Tag>) : "-"}
        </Descriptions.Item>
        <Descriptions.Item label="Description" span={2}>
          {doc.description || "-"}
        </Descriptions.Item>
      </Descriptions>

      {!perms.includes("read") && (
        <Alert
          type="info"
          showIcon
          style={{ marginTop: 12 }}
          message="You don't have access to this document's content"
          description="You can see its catalog details above. Use “Request access” to ask a Document Controller for read, download, or edit rights."
        />
      )}

      {doc.references?.length > 0 && (
        <Typography.Paragraph style={{ marginTop: 12 }}>
          <Typography.Text strong>References: </Typography.Text>
          {doc.references.map((r: any, i: number) => (
            <span key={r.id}>
              {i > 0 && ", "}
              <a onClick={() => navigate(`/documents/${r.id}`)}>{r.doc_number}</a>
            </span>
          ))}
        </Typography.Paragraph>
      )}

      <Space style={{ marginTop: 16 }} wrap>
        {perms.includes("read") && (
          <Button type="primary" onClick={() => setDownloadOpen(true)}>
            Download
          </Button>
        )}
        <Button onClick={() => act(() => apiClient.post(`/documents/${id}/acknowledge/`), "Acknowledged")}>
          Acknowledge reading
        </Button>
        {perms.includes("edit") &&
          (["draft", "rejected"].includes(doc.status) || doc.checked_out_by_me) && (
            <Button onClick={openEdit}>Edit details</Button>
          )}
        {perms.includes("edit") && ["draft", "rejected", "published"].includes(doc.status) && !doc.checked_out_by && (
          <Button
            onClick={() =>
              Modal.confirm({
                title: "Check out this document?",
                content:
                  "Checking out locks the document for your edits. You can then edit the header or check in a new version — or cancel the checkout to release it without uploading.",
                okText: "Check out",
                onOk: () => act(() => apiClient.post(`/documents/${id}/checkout/`), "Checked out"),
              })
            }
          >
            Check-out
          </Button>
        )}
        {perms.includes("edit") && checkedOutByMe && (
          <Button type="dashed" onClick={() => setCheckinOpen(true)}>Check-in new version</Button>
        )}
        {(checkedOutByMe || (perms.includes("manage") && doc.checked_out_by)) && (
          <Button
            danger
            onClick={() =>
              Modal.confirm({
                title: checkedOutByMe ? "Cancel your checkout?" : "Force-unlock this document?",
                content: checkedOutByMe
                  ? "Releases the lock without uploading a new version. Any header edits you saved are kept."
                  : "Releases another user's checkout lock so the document can be edited again.",
                okText: checkedOutByMe ? "Cancel checkout" : "Force-unlock",
                okButtonProps: { danger: true },
                onOk: () =>
                  act(() => apiClient.post(`/documents/${id}/cancel-checkout/`), "Checkout released"),
              })
            }
          >
            {checkedOutByMe ? "Cancel checkout" : "Force-unlock"}
          </Button>
        )}
        {perms.includes("edit") && ["draft", "rejected"].includes(doc.status) && !doc.checked_out_by && (
          <Button type="primary" onClick={() => setSubmitOpen(true)}>Submit for review</Button>
        )}
        {perms.includes("manage") && doc.status === "published" && (
          <Button danger onClick={() => { setObsoleteText(""); setObsoleteOpen(true); }}>
            Obsolete
          </Button>
        )}
        {!perms.includes("read") && (
          <Button type="dashed" onClick={() => setReqOpen(true)}>Request access</Button>
        )}
      </Space>

      <Tabs
        style={{ marginTop: 16 }}
        items={[
          {
            key: "preview", label: "Preview",
            children: (
              <Tabs
                type="card"
                items={[
                  {
                    key: "docx", label: "Document view",
                    children: <DocxPreview docId={id as string} token={token} />,
                  },
                  {
                    key: "text", label: "Source text",
                    children: doc.content_text ? (
                      <div className="markdown-body">
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm, remarkMath]}
                          rehypePlugins={[rehypeKatex]}
                        >
                          {doc.content_text}
                        </ReactMarkdown>
                      </div>
                    ) : (
                      <Typography.Text type="secondary">No source text.</Typography.Text>
                    ),
                  },
                ]}
              />
            ),
          },
          {
            key: "versions", label: "Versions",
            children: (
              <>
              <Space style={{ marginBottom: 8 }}>
                <Button size="small" disabled={selectedVersions.length !== 2} onClick={doCompare}>
                  Compare selected (2)
                </Button>
                <Typography.Text type="secondary">
                  {selectedVersions.length} selected
                </Typography.Text>
              </Space>
              <Table
                rowKey="id" pagination={false} dataSource={doc.versions ?? []}
                rowSelection={{
                  selectedRowKeys: selectedVersions,
                  onChange: (keys) => setSelectedVersions(keys as string[]),
                }}
                columns={[
                  { title: "Version", dataIndex: "version_label" },
                  { title: "Rev", dataIndex: "rev" },
                  { title: "Author", dataIndex: "author_name" },
                  { title: "Summary", dataIndex: "change_summary" },
                  { title: "Immutable", dataIndex: "is_immutable", render: (b: boolean) => (b ? "✔" : "") },
                  { title: "Created", dataIndex: "created_at" },
                  {
                    title: "",
                    render: (_, v: any) => (
                      <Space>
                        {perms.includes("read") && (
                          <Button
                            size="small"
                            onClick={() =>
                              fetchDownload(
                                `/documents/${id}/download-pdf/?version=${v.id}`,
                                `${doc.doc_number}${v.is_current ? "" : `_v${v.version_label}`}.pdf`
                              )
                            }
                          >
                            PDF
                          </Button>
                        )}
                        {perms.includes("edit") && !v.is_current && (
                          <Button size="small" onClick={() =>
                            act(() => apiClient.post(`/versions/${v.id}/restore/`), "Restored as new draft")
                          }>Restore</Button>
                        )}
                      </Space>
                    ),
                  },
                ]}
              />
              </>
            ),
          },
          {
            key: "approval", label: "Approval",
            children: (
              <Table
                rowKey="id" pagination={false} dataSource={doc.approval_steps ?? []}
                columns={[
                  { title: "Order", dataIndex: "step_order", width: 70 },
                  { title: "Type", dataIndex: "type", width: 90 },
                  { title: "Approver", dataIndex: "approver_name" },
                  { title: "Decision", dataIndex: "decision", render: (d: string) => <Tag>{d}</Tag> },
                  { title: "Comment", dataIndex: "comment" },
                  {
                    title: "Signature",
                    render: (_, s: any) =>
                      s.signed_at ? (
                        <Tooltip title={s.signature_hash}>
                          <Tag color="green">e-signed {new Date(s.signed_at).toLocaleString()}</Tag>
                        </Tooltip>
                      ) : null,
                  },
                ]}
              />
            ),
          },
          {
            key: "workflow", label: "Workflow",
            children: (() => {
              const steps = doc.approval_steps ?? [];
              const reviews = steps.filter((s: any) => s.type === "review");
              const approvals = steps.filter((s: any) => s.type === "approve");
              const stat = (s: any) =>
                s.decision === "pending" ? "wait"
                : s.decision === "rejected" || s.decision === "changes_requested" ? "error"
                : "finish";
              if (steps.length === 0)
                return <Typography.Text type="secondary">Not yet submitted for review.</Typography.Text>;
              return (
                <Steps
                  direction="vertical"
                  items={[
                    {
                      title: "Review (parallel)",
                      status: reviews.every((s: any) => s.decision !== "pending") ? "finish" : "process",
                      description: reviews.map((s: any) =>
                        `${s.approver_name}: ${s.decision}`).join(" · ") || "—",
                    },
                    ...approvals.map((s: any) => ({
                      title: `Approve — ${s.approver_name} (step ${s.step_order})`,
                      status: stat(s) as any,
                      description: s.signed_at
                        ? `e-signed ${new Date(s.signed_at).toLocaleString()}`
                        : s.decision,
                    })),
                    {
                      title: "Published",
                      status: doc.status === "published" ? "finish" : "wait",
                      description: doc.effective_date_raw || doc.effective_date || "",
                    },
                  ]}
                />
              );
            })(),
          },
          {
            key: "access", label: "Access",
            children: (
              <>
              <Space style={{ marginBottom: 12 }} wrap>
                {ackStatus && ackStatus.total > 0 && (
                  <Tag color="blue">
                    Acknowledgement: {ackStatus.done}/{ackStatus.total} ({ackStatus.completion_pct}%)
                    {ackStatus.outstanding?.length
                      ? ` · outstanding: ${ackStatus.outstanding.map((o: any) => o.user).join(", ")}`
                      : ""}
                  </Tag>
                )}
                {perms.includes("manage") && (
                  <Button size="small" onClick={openDistribution}>Manage distribution</Button>
                )}
                {!perms.includes("edit") && (
                  <Button size="small" type="dashed" onClick={() => setReqOpen(true)}>
                    Request access
                  </Button>
                )}
              </Space>
              <Table
                rowKey="id" pagination={false} dataSource={acl ?? []}
                columns={[
                  { title: "Scope", render: (_, e: any) => (e.document ? "This document" : e.category_path) },
                  { title: "Role", dataIndex: "role_name" },
                  { title: "User", dataIndex: "user_name" },
                  { title: "Permission", dataIndex: "permission", render: (p: string) => <Tag>{p}</Tag> },
                ]}
              />
              </>
            ),
          },
          {
            key: "audit", label: "Audit",
            children: (
              <Table
                rowKey="id" pagination={{ pageSize: 10 }} dataSource={audit ?? []}
                columns={[
                  { title: "When", dataIndex: "created_at" },
                  { title: "Actor", dataIndex: "actor_name" },
                  { title: "Action", dataIndex: "action", render: (a: string) => <Tag>{a}</Tag> },
                ]}
              />
            ),
          },
        ]}
      />

      <Modal
        open={downloadOpen}
        title="Download document"
        onCancel={() => setDownloadOpen(false)}
        footer={null}
      >
        <Space direction="vertical" style={{ width: "100%" }}>
          <Typography.Text type="secondary">
            Choose a format. The PDF is a controlled copy stamped with your name and the time.
          </Typography.Text>
          {/* PDF — available to anyone with read access */}
          <Button
            block
            type="primary"
            onClick={() => {
              fetchDownload(`/documents/${id}/download-pdf/`, `${doc.doc_number}.pdf`);
              setDownloadOpen(false);
            }}
          >
            PDF — stamped controlled copy (.pdf)
          </Button>
          {/* Editable Word file — requires download right; .docx only if edit right */}
          {perms.includes("download") && (
            <Button
              block
              onClick={() => {
                fetchDownload(
                  `/documents/${id}/download/`,
                  `${doc.doc_number}.${perms.includes("edit") ? "docx" : "pdf"}`
                );
                setDownloadOpen(false);
              }}
            >
              {perms.includes("edit")
                ? "Word document (.docx)"
                : "Controlled copy (.pdf)"}
            </Button>
          )}
          {perms.includes("download") && doc.current_version_label && (
            <Button
              block
              onClick={() => {
                fetchDownload(`/documents/${id}/download-source/`, `${doc.doc_number}_source`);
                setDownloadOpen(false);
              }}
            >
              Source file (original upload)
            </Button>
          )}
          <Button
            block
            onClick={() => {
              downloadTemplate();
              setDownloadOpen(false);
            }}
          >
            Blank template (.docx)
          </Button>
        </Space>
      </Modal>

      <Modal
        open={submitOpen}
        title="Submit for review"
        onCancel={() => setSubmitOpen(false)}
        onOk={submit}
        okText="Submit"
      >
        <Alert
          type="info" showIcon style={{ marginBottom: 12 }}
          message="Workflow"
          description="All reviewers review in parallel. Once every reviewer completes, the document moves to the approvers, who approve sequentially in the order selected. If any reviewer requests changes, the document is returned to the author."
        />
        <div style={{ marginBottom: 12 }}>
          <Typography.Text strong>Reviewers (parallel) *</Typography.Text>
          <Select
            mode="multiple" style={{ width: "100%" }} options={userOptions}
            value={chainReviewers} onChange={setChainReviewers}
            placeholder="Select reviewers (required)"
          />
        </div>
        <div>
          <Typography.Text strong>Approvers (sequential, in order) *</Typography.Text>
          <Select
            mode="multiple" style={{ width: "100%" }} options={userOptions}
            value={chainApprovers} onChange={setChainApprovers}
            placeholder="Select approvers (required)"
          />
        </div>
      </Modal>

      <Modal
        open={checkinOpen}
        title="Check-in new version"
        onCancel={() => setCheckinOpen(false)}
        onOk={checkin}
        okText="Check-in"
      >
        <Upload
          beforeUpload={(f) => { setCheckinFile(f); return false; }}
          maxCount={1}
          onRemove={() => setCheckinFile(null)}
        >
          <Button icon={<UploadOutlined />}>Select file</Button>
        </Upload>
      </Modal>

      <Modal
        open={!!compareData}
        title="Version comparison"
        width={760}
        footer={null}
        onCancel={() => setCompareData(null)}
      >
        {compareData && (
          <>
            <Typography.Paragraph>
              <Tag>{compareData.from.version_label}</Tag> →{" "}
              <Tag color="green">{compareData.to.version_label}</Tag> · changed:{" "}
              {compareData.changed_fields.join(", ") || "none"}
            </Typography.Paragraph>
            <DiffViewer raw={compareData.diff} />
          </>
        )}
      </Modal>

      <Modal
        open={distOpen}
        title="Manage controlled distribution"
        onCancel={() => setDistOpen(false)}
        onOk={saveDistribution}
        width={680}
        okText="Save"
      >
        <Typography.Text strong>Acknowledgement recipients</Typography.Text>
        <Typography.Paragraph type="secondary" style={{ marginBottom: 6 }}>
          These users must acknowledge each published version.
        </Typography.Paragraph>
        <Select
          mode="multiple" style={{ width: "100%" }} options={userOptions}
          value={distUsers} onChange={setDistUsers} placeholder="Select distribution recipients"
        />

        <Typography.Text strong style={{ display: "block", marginTop: 16 }}>
          Controlled-copy distribution list (printed in the document)
        </Typography.Text>
        <Table
          size="small"
          rowKey={(_, i) => String(i)}
          dataSource={distRows}
          pagination={false}
          style={{ marginTop: 8 }}
          columns={[
            {
              title: "Copy no.", width: 90,
              render: (_: any, _r: any, i: number) => (
                <Input value={distRows[i].copy_no} placeholder="01"
                  onChange={(e) => setDistRow(i, "copy_no", e.target.value)} />
              ),
            },
            {
              title: "Holder",
              render: (_: any, _r: any, i: number) => (
                <Input value={distRows[i].holder} placeholder="e.g. Quality Manager"
                  onChange={(e) => setDistRow(i, "holder", e.target.value)} />
              ),
            },
            {
              title: "Location",
              render: (_: any, _r: any, i: number) => (
                <Input value={distRows[i].location} placeholder="e.g. Lab / Intranet"
                  onChange={(e) => setDistRow(i, "location", e.target.value)} />
              ),
            },
            {
              title: "", width: 40,
              render: (_: any, _r: any, i: number) => (
                <Button size="small" danger type="text" onClick={() => removeDistRow(i)}>✕</Button>
              ),
            },
          ]}
        />
        <Button size="small" type="dashed" style={{ marginTop: 8 }} onClick={addDistRow}>
          + Add copy
        </Button>
      </Modal>

      <Modal
        open={obsoleteOpen}
        title="Obsolete document"
        okText="Obsolete"
        okButtonProps={{ danger: true, disabled: obsoleteText !== "OBSOLETE" }}
        onCancel={() => setObsoleteOpen(false)}
        onOk={async () => {
          await act(() => apiClient.post(`/documents/${id}/obsolete/`), "Obsoleted");
          setObsoleteOpen(false);
        }}
      >
        <Alert
          type="warning" showIcon style={{ marginBottom: 12 }}
          message="This withdraws the document from use (retained for reference only)."
        />
        <Typography.Paragraph>
          Type <Typography.Text strong>OBSOLETE</Typography.Text> to confirm:
        </Typography.Paragraph>
        <Input value={obsoleteText} onChange={(e) => setObsoleteText(e.target.value)} placeholder="OBSOLETE" />
      </Modal>

      <Modal
        open={editOpen}
        title="Edit document details"
        onCancel={() => setEditOpen(false)}
        onOk={saveEdit}
        okText="Save"
        width={620}
      >
        <Alert
          type="info" showIcon style={{ marginBottom: 12 }}
          message="Editable while in Draft/Rejected, or when checked out for revision"
          description="Doc number, standard and type are fixed. Clause and referenced documents are re-applied to the document content when it is next published."
        />
        <Form form={editForm} layout="vertical">
          <Form.Item name="title_en" label="Title (EN)" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="title_th" label="Title (TH)">
            <Input />
          </Form.Item>
          <Form.Item name="description" label="Description / Scope">
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item name="clause" label="ISO clause(s)">
            <Select
              mode="multiple" allowClear showSearch optionFilterProp="label"
              placeholder="Select clauses"
              options={(clauseOpts ?? []).map((c: any) => ({
                value: c.code, label: `${c.code} — ${c.description}`,
              }))}
            />
          </Form.Item>
          <Form.Item name="tags" label="Tags">
            <Select mode="tags" placeholder="Type and press Enter" tokenSeparators={[","]} />
          </Form.Item>
          <Form.Item name="references" label="Referenced documents">
            <Select
              mode="multiple" allowClear showSearch optionFilterProp="label"
              placeholder="Link related documents"
              options={(familyDocs?.results ?? [])
                .filter((d: any) => d.id !== id)
                .map((d: any) => ({ value: d.id, label: `${d.doc_number} — ${d.title_en}` }))}
            />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={reqOpen}
        title="Request access"
        onCancel={() => setReqOpen(false)}
        onOk={requestAccess}
        okText="Submit request"
      >
        <Typography.Paragraph type="secondary">
          A Document Controller will approve or deny your request. You can track its status under
          Admin → Access Requests (or it appears in your own request list).
        </Typography.Paragraph>
        <div style={{ marginBottom: 12 }}>
          <Typography.Text strong>Permission requested</Typography.Text>
          <Select
            style={{ width: "100%", marginTop: 4 }}
            value={reqPermission}
            onChange={setReqPermission}
            options={[
              { value: "read", label: "Read — view this document" },
              { value: "download", label: "Download — read + download files" },
              { value: "edit", label: "Edit — author / revise the document" },
            ]}
          />
        </div>
        <Input.TextArea
          rows={3} placeholder="Reason (required)" value={reqReason}
          onChange={(e) => setReqReason(e.target.value)}
        />
      </Modal>
    </Card>
  );
}
