"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { AnalysisListItem, apiDownload, apiRequest } from "../lib/api";

type JobListResponse = { items: AnalysisListItem[] };
type CreateResponse = { analysis_id: string; status: string };

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8001";

const SUPPORTED_IMAGE_EXTENSIONS = new Set([".heic", ".heif", ".png", ".jpg", ".jpeg"]);
const SUPPORTED_IMAGE_MIME_TYPES = new Set(["image/heic", "image/heif", "image/png", "image/jpeg"]);

function extractDownloadFilename(contentDisposition: string | null, fallback: string): string {
  if (!contentDisposition) {
    return fallback;
  }
  const match = contentDisposition.match(/filename="([^"]+)"/i);
  if (!match || !match[1]) {
    return fallback;
  }
  return match[1];
}

function isSupportedImageFile(file: File): boolean {
  const type = (file.type || "").toLowerCase();
  if (SUPPORTED_IMAGE_MIME_TYPES.has(type)) {
    return true;
  }
  const name = (file.name || "").toLowerCase();
  const dot = name.lastIndexOf(".");
  if (dot === -1) {
    return false;
  }
  const ext = name.slice(dot);
  return SUPPORTED_IMAGE_EXTENSIONS.has(ext);
}

export default function HomePage() {
  const [userId, setUserId] = useState("demo-user");
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [language, setLanguage] = useState<"de" | "en">("de");
  const [criteriaText, setCriteriaText] = useState("");
  const [jobs, setJobs] = useState<AnalysisListItem[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [csvMessage, setCsvMessage] = useState<string | null>(null);

  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [folderFiles, setFolderFiles] = useState<File[]>([]);
  const [folderTotalCount, setFolderTotalCount] = useState(0);
  const [folderSkippedCount, setFolderSkippedCount] = useState(0);
  const [csvFilenameColumn, setCsvFilenameColumn] = useState("Datei");
  const [csvDescriptionColumn, setCsvDescriptionColumn] = useState("Visuelle Beschreibung");
  const [csvLanguage, setCsvLanguage] = useState<"de" | "en">("de");
  const [csvCriteriaText, setCsvCriteriaText] = useState("");
  const [csvOverwrite, setCsvOverwrite] = useState(false);
  const [csvOutputFormat, setCsvOutputFormat] = useState<"csv" | "json">("csv");
  const [csvBusy, setCsvBusy] = useState(false);
  const [csvDownload, setCsvDownload] = useState<{ url: string; filename: string } | null>(null);

  const folderInputRef = useRef<HTMLInputElement | null>(null);

  const loadJobs = useCallback(async () => {
    try {
      const payload = await apiRequest<JobListResponse>("/api/v1/analyses", { method: "GET" }, userId);
      setJobs(payload.items);
    } catch (error) {
      setMessage(`Job-Liste konnte nicht geladen werden: ${(error as Error).message}`);
    }
  }, [userId]);

  useEffect(() => {
    void loadJobs();
    const interval = setInterval(() => {
      void loadJobs();
    }, 5000);
    return () => clearInterval(interval);
  }, [loadJobs]);

  useEffect(() => {
    // Keep for older browsers, but also set attributes in JSX for no-JS fallback.
    const input = folderInputRef.current;
    if (!input) return;
    input.setAttribute("webkitdirectory", "");
    input.setAttribute("directory", "");
    input.setAttribute("mozdirectory", "");
  }, []);

  useEffect(() => {
    return () => {
      if (csvDownload?.url) {
        window.URL.revokeObjectURL(csvDownload.url);
      }
    };
  }, [csvDownload]);

  async function onCreateAnalysis(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage(null);

    if (!imageFile) {
      setMessage("Bitte zuerst einen Screenshot auswählen.");
      return;
    }

    const formData = new FormData();
    formData.append("image_file", imageFile);
    formData.append("language", language);
    formData.append("output_mode", "hook_and_description");
    if (criteriaText.trim()) {
      formData.append("criteria_text", criteriaText.trim());
    }

    try {
      const response = await apiRequest<CreateResponse>(
        "/api/v1/analyses",
        {
          method: "POST",
          body: formData,
        },
        userId,
      );
      setMessage(`Analyse gestartet (${response.analysis_id}).`);
      setImageFile(null);
      setCriteriaText("");
      const fileInput = document.getElementById("image-file") as HTMLInputElement | null;
      if (fileInput) {
        fileInput.value = "";
      }
      await loadJobs();
    } catch (error) {
      setMessage(`Analyse konnte nicht erstellt werden: ${(error as Error).message}`);
    }
  }

  async function onEnrichCsv(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage(null);
    setCsvMessage(null);

    if (csvBusy) {
      return;
    }
    if (!csvFile) {
      setCsvMessage("Bitte eine CSV-Datei auswählen.");
      return;
    }
    if (folderFiles.length === 0) {
      setCsvMessage("Bitte einen lokalen Bildordner auswählen.");
      return;
    }

    setCsvBusy(true);
    setCsvMessage("Bereite Export vor...");
    // Yield once so React can render the busy state before we build large FormData payloads.
    await new Promise<void>((resolve) => window.setTimeout(resolve, 0));

    try {
      if (csvDownload?.url) {
        window.URL.revokeObjectURL(csvDownload.url);
        setCsvDownload(null);
      }

      const supportedImages = folderFiles.filter(isSupportedImageFile);
      if (supportedImages.length === 0) {
        setCsvMessage(
          "Im ausgewählten Ordner wurden keine unterstützten Bilddateien gefunden (HEIC/HEIF/PNG/JPG/JPEG).",
        );
        return;
      }

      setCsvMessage(
        `Upload wird vorbereitet (${supportedImages.length} Bilddatei(en)). Das kann je nach Anzahl Bilder kurz dauern...`,
      );
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));

      const formData = new FormData();
      formData.append("csv_file", csvFile);
      for (let i = 0; i < supportedImages.length; i += 1) {
        const file = supportedImages[i];
        formData.append("image_files", file, file.name);

        // Keep the UI responsive for very large folders.
        if (i > 0 && i % 50 === 0) {
          setCsvMessage(`Upload wird vorbereitet (${i}/${supportedImages.length})...`);
          await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        }
      }
      formData.append("filename_column", csvFilenameColumn.trim() || "Datei");
      formData.append("description_column", csvDescriptionColumn.trim() || "Visuelle Beschreibung");
      formData.append("language", csvLanguage);
      formData.append("overwrite", String(csvOverwrite));
      formData.append("output_format", csvOutputFormat);
      if (csvCriteriaText.trim()) {
        formData.append("criteria_text", csvCriteriaText.trim());
      }

      setCsvMessage(
        `Export wird verarbeitet (${supportedImages.length} Bilddatei(en)). Das kann je nach Anzahl Bilder ein paar Minuten dauern...`,
      );
      const download = await apiDownload(
        "/api/v1/csv/enrich",
        {
          method: "POST",
          body: formData,
        },
        userId,
      );
      const filename = extractDownloadFilename(
        download.contentDisposition,
        csvOutputFormat === "json" ? "enriched.json" : "enriched.csv",
      );
      const url = window.URL.createObjectURL(download.blob);
      setCsvDownload({ url, filename });

      // Attempt auto-download, but keep a visible link as fallback (Safari may block async-triggered downloads).
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setCsvMessage(`${csvOutputFormat.toUpperCase()} erzeugt: ${filename}`);
    } catch (error) {
      setCsvMessage(`Export fehlgeschlagen: ${(error as Error).message}`);
    } finally {
      setCsvBusy(false);
    }
  }

  return (
    <main>
      <h1>Screenshot Hook Analyzer</h1>
      <p>Upload eines Screenshots (HEIC/HEIF/PNG/JPG) für Hook-Erkennung und Bildbeschreibung.</p>

      {message && (
        <section className="panel" style={{ marginTop: 16 }}>
          <strong>Status</strong>
          <p>{message}</p>
        </section>
      )}

      <div className="grid" style={{ marginTop: 16 }}>
        <section className="panel">
          <h3>User</h3>
          <label htmlFor="user-id">X-User-Id (für Demo-Auth)</label>
          <input id="user-id" value={userId} onChange={(event) => setUserId(event.target.value)} />
        </section>

        <section className="panel">
          <h3>Neue Analyse</h3>
          <form onSubmit={onCreateAnalysis}>
            <label htmlFor="image-file">Screenshot</label>
            <input
              id="image-file"
              type="file"
              accept=".heic,.heif,.png,.jpg,.jpeg,image/heic,image/heif,image/png,image/jpeg"
              onChange={(event) => setImageFile(event.target.files?.[0] || null)}
              required
            />

            <label htmlFor="language" style={{ marginTop: 8 }}>
              Sprache
            </label>
            <select
              id="language"
              value={language}
              onChange={(event) => setLanguage(event.target.value as "de" | "en")}
            >
              <option value="de">Deutsch</option>
              <option value="en">English</option>
            </select>

            <label htmlFor="criteria" style={{ marginTop: 8 }}>
              Kriterien (optional, sonst Standard-Prompt)
            </label>
            <textarea
              id="criteria"
              value={criteriaText}
              onChange={(event) => setCriteriaText(event.target.value)}
              placeholder="z. B. Fokus auf CTA, visuelle Hierarchie, Farbwirkung"
              rows={4}
              maxLength={2000}
            />

            <button type="submit" style={{ marginTop: 10 }}>
              Analyse starten
            </button>
          </form>
        </section>
      </div>

      <section className="panel" style={{ marginTop: 16 }}>
        <h2>CSV anreichern (lokal -> lokal)</h2>
        <p>Du lädst eine CSV + Bildordner hoch und bekommst eine CSV mit einer zusätzlichen Beschreibungsspalte zurück.</p>
        {csvMessage && (
          <p>
            <strong>Status:</strong> {csvMessage}
          </p>
        )}
        {csvDownload && (
          <p>
            <strong>Download:</strong>{" "}
            <a href={csvDownload.url} download={csvDownload.filename}>
              {csvDownload.filename}
            </a>
          </p>
        )}
        <form
          onSubmit={onEnrichCsv}
          // Fallback when JS is not available: submit directly to the API and download via Content-Disposition.
          action={`${API_BASE}/api/v1/csv/enrich`}
          method="post"
          encType="multipart/form-data"
          target="_blank"
        >
          <label htmlFor="csv-file">CSV-Datei</label>
          <input
            id="csv-file"
            type="file"
            accept=".csv,text/csv"
            name="csv_file"
            onChange={(event) => setCsvFile(event.target.files?.[0] || null)}
            required
          />

          <label htmlFor="folder-files" style={{ marginTop: 8 }}>
            Bildordner
          </label>
          <input
            id="folder-files"
            ref={folderInputRef}
            type="file"
            multiple
            accept=".heic,.heif,.png,.jpg,.jpeg,image/heic,image/heif,image/png,image/jpeg"
            name="image_files"
            {...({ webkitdirectory: "", directory: "", mozdirectory: "" } as any)}
            onChange={(event) => {
              const all = Array.from(event.target.files || []);
              const supported = all.filter(isSupportedImageFile);
              setFolderTotalCount(all.length);
              setFolderSkippedCount(Math.max(0, all.length - supported.length));
              setFolderFiles(supported);
            }}
          />
          <small>
            {folderFiles.length} Bilddatei(en) ausgewählt
            {folderTotalCount > 0 && folderSkippedCount > 0 && ` (${folderSkippedCount} ignoriert)`}
          </small>

          <label htmlFor="csv-filename-column" style={{ marginTop: 8 }}>
            Dateiname-Spalte in CSV
          </label>
          <input
            id="csv-filename-column"
            name="filename_column"
            value={csvFilenameColumn}
            onChange={(event) => setCsvFilenameColumn(event.target.value)}
          />

          <label htmlFor="csv-description-column" style={{ marginTop: 8 }}>
            Neue Beschreibungs-Spalte
          </label>
          <input
            id="csv-description-column"
            name="description_column"
            value={csvDescriptionColumn}
            onChange={(event) => setCsvDescriptionColumn(event.target.value)}
          />

          <label htmlFor="csv-output-format" style={{ marginTop: 8 }}>
            Ausgabeformat
          </label>
          <select
            id="csv-output-format"
            name="output_format"
            value={csvOutputFormat}
            onChange={(event) => setCsvOutputFormat(event.target.value as "csv" | "json")}
          >
            <option value="csv">CSV</option>
            <option value="json">JSON</option>
          </select>

          <label htmlFor="csv-language" style={{ marginTop: 8 }}>
            Sprache
          </label>
          <select
            id="csv-language"
            name="language"
            value={csvLanguage}
            onChange={(event) => setCsvLanguage(event.target.value as "de" | "en")}
          >
            <option value="de">Deutsch</option>
            <option value="en">English</option>
          </select>

          <label htmlFor="csv-criteria" style={{ marginTop: 8 }}>
            Kriterien (optional, sonst Standard-Prompt)
          </label>
          <textarea
            id="csv-criteria"
            name="criteria_text"
            value={csvCriteriaText}
            onChange={(event) => setCsvCriteriaText(event.target.value)}
            placeholder="Leer lassen für den Standard-Visual-Prompt"
            rows={4}
            maxLength={2000}
          />

          <label style={{ marginTop: 8 }}>
            <input type="hidden" name="overwrite" value="false" />
            <input
              type="checkbox"
              name="overwrite"
              value="true"
              checked={csvOverwrite}
              onChange={(event) => setCsvOverwrite(event.target.checked)}
              style={{ width: "auto", marginRight: 8 }}
            />
            Bestehende Beschreibungen überschreiben
          </label>

          <button
            type="submit"
            disabled={csvBusy || !csvFile || folderFiles.length === 0}
            style={{ marginTop: 10 }}
          >
            {csvBusy
              ? "Bitte warten..."
              : csvOutputFormat === "json"
                ? "JSON erzeugen und herunterladen"
                : "CSV erzeugen und herunterladen"}
          </button>
          {!csvBusy && (!csvFile || folderFiles.length === 0) && (
            <small style={{ display: "block", marginTop: 8 }}>
              Hinweis: Button wird aktiv, sobald CSV und Bildordner ausgewählt sind.
            </small>
          )}
        </form>
      </section>

      <section className="panel" style={{ marginTop: 16 }}>
        <h2>Jobs</h2>
        {jobs.length === 0 && <p>Noch keine Analysen.</p>}
        {jobs.map((job) => (
          <div key={job.id} className="job-row">
            <div>
              <small>{job.source_name}</small>
              <div>
                <span className="badge">
                  {job.status} ({job.progress}%)
                </span>
              </div>
            </div>
            <Link href={`/jobs/${job.id}`}>Details</Link>
          </div>
        ))}
      </section>

    </main>
  );
}
