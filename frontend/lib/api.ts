const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8001";

export type JobStatus = "queued" | "processing" | "done" | "failed";

export type AnalysisListItem = {
  id: string;
  status: JobStatus;
  progress: number;
  created_at: string;
  source_name: string;
};

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  userId: string,
): Promise<T> {
  const isFormData = options.body instanceof FormData;
  const headers: Record<string, string> = {
    "x-user-id": userId,
    ...(options.headers as Record<string, string> | undefined),
  };
  if (!isFormData) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `Request failed with ${response.status}`);
  }

  return response.json() as Promise<T>;
}

export async function apiDownload(
  path: string,
  options: RequestInit = {},
  userId: string,
): Promise<{ blob: Blob; contentDisposition: string | null }> {
  const isFormData = options.body instanceof FormData;
  const headers: Record<string, string> = {
    "x-user-id": userId,
    ...(options.headers as Record<string, string> | undefined),
  };
  if (!isFormData) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `Request failed with ${response.status}`);
  }

  return {
    blob: await response.blob(),
    contentDisposition: response.headers.get("content-disposition"),
  };
}

export function toAbsoluteUrl(pathOrUrl: string): string {
  if (pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://")) {
    return pathOrUrl;
  }
  return `${API_BASE}${pathOrUrl}`;
}
