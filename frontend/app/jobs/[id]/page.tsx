"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { apiRequest, toAbsoluteUrl } from "../../../lib/api";

type StatusPayload = {
  analysis_id: string;
  status: "queued" | "processing" | "done" | "failed";
  progress: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
};

type ResultPayload = {
  analysis_id: string;
  source: {
    type: string;
    filename: string;
    mime_type: string;
    size_bytes: number;
    width: number;
    height: number;
    image_url: string | null;
  };
  hook: {
    text: string | null;
    timestamp_sec: number | null;
    confidence: number | null;
    source?: "openai_vision" | "ocr_fallback" | "none";
    frame_url: string | null;
  };
  description: {
    short: string;
    language: string;
    criteria_text_used: string | null;
  };
  created_at: string;
};

export default function JobDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;

  const [userId, setUserId] = useState("demo-user");
  const [statusPayload, setStatusPayload] = useState<StatusPayload | null>(null);
  const [resultPayload, setResultPayload] = useState<ResultPayload | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const loadStatus = useCallback(async () => {
    const status = await apiRequest<StatusPayload>(`/api/v1/analyses/${id}`, { method: "GET" }, userId);
    setStatusPayload(status);

    if (status.status === "done") {
      const result = await apiRequest<ResultPayload>(`/api/v1/analyses/${id}/result`, { method: "GET" }, userId);
      setResultPayload(result);
    }
  }, [id, userId]);

  useEffect(() => {
    void loadStatus().catch((error) => setMessage((error as Error).message));

    const interval = setInterval(() => {
      void loadStatus().catch((error) => setMessage((error as Error).message));
    }, 2500);

    return () => clearInterval(interval);
  }, [loadStatus]);

  async function retry() {
    try {
      await apiRequest(`/api/v1/analyses/${id}/retry`, { method: "POST" }, userId);
      setMessage("Retry gestartet.");
      setResultPayload(null);
      await loadStatus();
    } catch (error) {
      setMessage(`Retry fehlgeschlagen: ${(error as Error).message}`);
    }
  }

  const imageUrl = useMemo(() => {
    if (!resultPayload?.source.image_url) {
      return null;
    }
    return toAbsoluteUrl(resultPayload.source.image_url);
  }, [resultPayload]);

  return (
    <main>
      <Link href="/">Zurück</Link>
      <h1>Analyse {id}</h1>

      <section className="panel">
        <label htmlFor="user-id">X-User-Id</label>
        <input id="user-id" value={userId} onChange={(event) => setUserId(event.target.value)} />
      </section>

      <section className="panel" style={{ marginTop: 16 }}>
        <h2>Status</h2>
        {!statusPayload && <p>Lade Status...</p>}
        {statusPayload && (
          <>
            <p>
              <span className="badge">
                {statusPayload.status} ({statusPayload.progress}%)
              </span>
            </p>
            {statusPayload.error_code && <p>Fehlercode: {statusPayload.error_code}</p>}
            {statusPayload.error_message && <p>{statusPayload.error_message}</p>}
            {(statusPayload.status === "failed" || statusPayload.status === "done") && (
              <button onClick={retry} className="secondary" style={{ marginTop: 8 }}>
                Retry
              </button>
            )}
          </>
        )}
      </section>

      {resultPayload && (
        <section className="panel" style={{ marginTop: 16 }}>
          <h2>Ergebnis</h2>
          <p>
            <strong>Datei:</strong> {resultPayload.source.filename}
          </p>
          <p>
            <strong>Format:</strong> {resultPayload.source.mime_type}
          </p>
          <p>
            <strong>Dimensionen:</strong> {resultPayload.source.width}x{resultPayload.source.height}
          </p>
          <p>
            <strong>Hook:</strong> {resultPayload.hook.text || "Kein Text erkannt"}
          </p>
          {resultPayload.hook.source && (
            <p>
              <strong>Hook-Quelle:</strong> {resultPayload.hook.source}
            </p>
          )}
          <p>
            <strong>Confidence:</strong> {resultPayload.hook.confidence?.toFixed(2) ?? "-"}
          </p>
          <p>
            <strong>Beschreibung:</strong> {resultPayload.description.short}
          </p>
          {resultPayload.description.criteria_text_used && (
            <p>
              <strong>Kriterien:</strong> {resultPayload.description.criteria_text_used}
            </p>
          )}
          {imageUrl && <img src={imageUrl} alt="Uploaded Screenshot" className="preview" />}
        </section>
      )}

      {message && (
        <section className="panel" style={{ marginTop: 16 }}>
          <strong>Status</strong>
          <p>{message}</p>
        </section>
      )}
    </main>
  );
}
