import apiClient from "./client";

/** Download a PDF (or any blob) through the authenticated API client. A plain
 * <a download> can't send the JWT header, so we fetch the blob then save it. */
export async function downloadPdf(
  url: string,
  params: Record<string, string> = {},
  filename = "report.pdf",
) {
  const res = await apiClient.get(url, { params, responseType: "blob" });
  const blobUrl = URL.createObjectURL(res.data as Blob);
  const a = document.createElement("a");
  a.href = blobUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(blobUrl);
}
