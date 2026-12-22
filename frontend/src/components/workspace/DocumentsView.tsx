"use client";

import { AnimatePresence, motion } from "motion/react";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button, ErrorNote, Eyebrow, PageTitle, Spinner, StatusPill, formatBytes } from "@/components/ui";
import { ACCEPTED_EXTENSIONS, ApiError, api, errorMessage } from "@/lib/api";
import { useInterval } from "@/lib/hooks";
import type { Chunk, DocumentInfo } from "@/lib/types";
import { useOrg } from "./OrgShell";

interface UploadItem {
  key: string;
  name: string;
  size: number;
  state: "uploading" | "done" | "error";
  message?: string;
}

const KIND: Record<string, string> = {
  "application/pdf": "PDF",
  "text/plain": "TXT",
  "text/markdown": "MD",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX",
};

export function DocumentsView() {
  const { org, touchUsage } = useOrg();
  const router = useRouter();
  const params = useSearchParams();
  const openId = params.get("doc");
  const [docs, setDocs] = useState<DocumentInfo[] | null>(null);
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const dragDepth = useRef(0);

  const refresh = useCallback(() => {
    api
      .listDocuments(org.id)
      .then(setDocs)
      .catch((e) => setError(errorMessage(e)));
  }, [org.id]);

  useEffect(refresh, [refresh]);

  // While the worker is processing something, watch it tick over to "ready".
  const working = docs?.some((d) => d.status === "queued" || d.status === "processing") ?? false;
  useInterval(refresh, 2000, working);

  async function uploadFiles(files: File[]) {
    setError(null);
    for (const file of files) {
      const key = crypto.randomUUID();
      setUploads((u) => [{ key, name: file.name, size: file.size, state: "uploading" }, ...u]);
      try {
        const doc = await api.uploadDocument(org.id, file);
        setUploads((u) => u.map((x) => (x.key === key ? { ...x, state: "done" } : x)));
        setDocs((d) => [doc, ...(d ?? []).filter((x) => x.id !== doc.id)]);
        touchUsage();
      } catch (e) {
        const message =
          e instanceof ApiError && e.status === 409 ? "Already in this library." : errorMessage(e);
        setUploads((u) => u.map((x) => (x.key === key ? { ...x, state: "error", message } : x)));
      }
    }
    // let finished items fade from the tray after a moment
    window.setTimeout(() => setUploads((u) => u.filter((x) => x.state !== "done")), 4000);
  }

  async function remove(doc: DocumentInfo) {
    if (!window.confirm(`Delete “${doc.filename}” and everything indexed from it?`)) return;
    try {
      await api.deleteDocument(org.id, doc.id);
      setDocs((d) => (d ?? []).filter((x) => x.id !== doc.id));
      if (openId === doc.id) setOpen(null);
      touchUsage();
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 403
          ? "Only the person who uploaded this document, or an owner, can delete it."
          : errorMessage(e),
      );
    }
  }

  function setOpen(id: string | null) {
    router.replace(id ? `?doc=${id}` : "?", { scroll: false });
  }

  const counts = {
    ready: docs?.filter((d) => d.status === "ready").length ?? 0,
    working: docs?.filter((d) => d.status === "queued" || d.status === "processing").length ?? 0,
    failed: docs?.filter((d) => d.status === "failed").length ?? 0,
  };

  return (
    <div
      className="relative min-h-dvh px-5 py-10 sm:px-10"
      onDragEnter={(e) => {
        if (!e.dataTransfer.types.includes("Files")) return;
        dragDepth.current += 1;
        setDragging(true);
      }}
      onDragLeave={() => {
        dragDepth.current = Math.max(0, dragDepth.current - 1);
        if (dragDepth.current === 0) setDragging(false);
      }}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        dragDepth.current = 0;
        setDragging(false);
        const files = Array.from(e.dataTransfer.files);
        if (files.length) uploadFiles(files);
      }}
    >
      <PageTitle eyebrow={`${org.name} · library`} title="Documents">
        <div className="flex items-center gap-3">
          <input
            ref={inputRef}
            type="file"
            multiple
            accept={ACCEPTED_EXTENSIONS.join(",")}
            className="hidden"
            onChange={(e) => {
              const files = Array.from(e.target.files ?? []);
              e.target.value = "";
              if (files.length) uploadFiles(files);
            }}
          />
          <Button onClick={() => inputRef.current?.click()}>Add documents</Button>
        </div>
      </PageTitle>

      <div className="mt-6 flex flex-wrap gap-x-8 gap-y-2 font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim">
        <span>
          <span className="text-moss">{counts.ready}</span> ready
        </span>
        {counts.working > 0 && (
          <span className="flex items-center gap-2">
            <Spinner className="h-2.5 w-2.5 text-amber" /> {counts.working} processing
          </span>
        )}
        {counts.failed > 0 && (
          <span>
            <span className="text-rust">{counts.failed}</span> failed
          </span>
        )}
        <span className="text-paper-faint">PDF · DOCX · TXT · MD · up to 25 MB · drop anywhere</span>
      </div>

      {error && (
        <div className="mt-6">
          <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
        </div>
      )}

      {/* upload tray */}
      <AnimatePresence>
        {uploads.length > 0 && (
          <motion.ul
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="mt-6 space-y-2 overflow-hidden"
          >
            {uploads.map((u) => (
              <li key={u.key} className="flex items-center gap-4 border border-line bg-ink-2 px-4 py-3 text-sm">
                {u.state === "uploading" && <Spinner className="text-amber" />}
                {u.state === "done" && <span className="text-moss">✓</span>}
                {u.state === "error" && <span className="text-rust">!</span>}
                <span className="min-w-0 flex-1 truncate">{u.name}</span>
                <span className="font-mono text-xs text-paper-faint">{formatBytes(u.size)}</span>
                {u.state === "error" && <span className="text-rust">{u.message}</span>}
                {u.state === "error" && (
                  <button
                    onClick={() => setUploads((all) => all.filter((x) => x.key !== u.key))}
                    className="text-paper-faint hover:text-paper"
                    aria-label="Dismiss"
                  >
                    ×
                  </button>
                )}
              </li>
            ))}
          </motion.ul>
        )}
      </AnimatePresence>

      {/* the library */}
      <div className="mt-10">
        {docs === null ? (
          <p className="flex items-center gap-3 text-paper-dim">
            <Spinner /> Loading the library…
          </p>
        ) : docs.length === 0 ? (
          <button
            onClick={() => inputRef.current?.click()}
            className="group flex w-full flex-col items-center justify-center border border-dashed border-line-strong px-6 py-24 text-center transition-colors hover:border-amber"
          >
            <span className="font-display text-5xl tracking-tight">An empty shelf.</span>
            <span className="mt-4 max-w-md text-paper-dim">
              Drop files here, or click to choose. Every answer in this room will come from them.
            </span>
          </button>
        ) : (
          <ul className="border-t border-line">
            {docs.map((d) => (
              <li key={d.id} className="border-b border-line">
                <div className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-2 py-4 sm:grid-cols-[3.5rem_1fr_6rem_8rem_auto]">
                  <span className="hidden font-mono text-[11px] text-paper-faint sm:block">
                    {KIND[d.content_type] ?? "FILE"}
                  </span>
                  <button
                    onClick={() => setOpen(d.id)}
                    className="min-w-0 text-left text-lg transition-colors hover:text-amber"
                  >
                    <span className="block truncate">{d.filename}</span>
                    {d.error && <span className="block truncate text-xs text-rust">{d.error}</span>}
                  </button>
                  <span className="hidden font-mono text-xs text-paper-dim sm:block">{formatBytes(d.size_bytes)}</span>
                  <span className="order-3 sm:order-none">
                    <StatusPill status={d.status} />
                  </span>
                  <div className="order-4 flex justify-end gap-1 sm:order-none">
                    <Button variant="quiet" className="px-3 py-1.5 text-xs" onClick={() => setOpen(d.id)}>
                      View
                    </Button>
                    <Button variant="quiet" className="px-3 py-1.5 text-xs hover:text-rust" onClick={() => remove(d)}>
                      Delete
                    </Button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* drop overlay */}
      <AnimatePresence>
        {dragging && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-ink/85 backdrop-blur-sm"
          >
            <div className="border-2 border-dashed border-amber px-16 py-20 text-center">
              <p className="font-display text-6xl tracking-tight">Let go.</p>
              <p className="mt-3 text-paper-dim">We&apos;ll shelve them in {org.name}.</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {openId && (
          <DocumentDrawer
            key={openId}
            orgId={org.id}
            docId={openId}
            onClose={() => setOpen(null)}
            onDelete={(doc) => remove(doc)}
          />
        )}
      </AnimatePresence>
    </div>
  );
}

function DocumentDrawer({
  orgId,
  docId,
  onClose,
  onDelete,
}: {
  orgId: string;
  docId: string;
  onClose: () => void;
  onDelete: (doc: DocumentInfo) => void;
}) {
  const [doc, setDoc] = useState<DocumentInfo | null>(null);
  const [chunks, setChunks] = useState<Chunk[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api
      .getDocument(orgId, docId)
      .then((d) => {
        if (!alive) return;
        setDoc(d);
        return api.listChunks(orgId, docId).then((c) => alive && setChunks(c));
      })
      .catch((e) => alive && setError(errorMessage(e)));
    return () => {
      alive = false;
    };
  }, [orgId, docId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={onClose}
        className="fixed inset-0 z-40 bg-ink/70"
      />
      <motion.aside
        role="dialog"
        aria-modal="true"
        aria-label="Document details"
        initial={{ x: "100%" }}
        animate={{ x: 0 }}
        exit={{ x: "100%" }}
        transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
        className="scroll-quiet fixed inset-y-0 right-0 z-50 w-full max-w-xl overflow-y-auto border-l border-line bg-ink-2 px-7 py-8 sm:px-10"
      >
        <div className="flex items-start justify-between gap-6">
          <Eyebrow>Document</Eyebrow>
          <button onClick={onClose} className="font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim hover:text-paper">
            Close ✕
          </button>
        </div>

        {error && (
          <div className="mt-6">
            <ErrorNote>{error}</ErrorNote>
          </div>
        )}
        {!doc && !error && (
          <p className="mt-8 flex items-center gap-3 text-paper-dim">
            <Spinner /> Loading…
          </p>
        )}

        {doc && (
          <>
            <h2 className="mt-4 break-words font-display text-4xl leading-tight tracking-tight">{doc.filename}</h2>
            <dl className="mt-8 grid grid-cols-2 gap-x-6 gap-y-5 border-y border-line py-6 text-sm">
              <div>
                <dt className="font-mono text-[10px] uppercase tracking-[0.16em] text-paper-faint">Status</dt>
                <dd className="mt-1.5">
                  <StatusPill status={doc.status} />
                </dd>
              </div>
              <div>
                <dt className="font-mono text-[10px] uppercase tracking-[0.16em] text-paper-faint">Size</dt>
                <dd className="mt-1.5">{formatBytes(doc.size_bytes)}</dd>
              </div>
              <div>
                <dt className="font-mono text-[10px] uppercase tracking-[0.16em] text-paper-faint">Type</dt>
                <dd className="mt-1.5">{KIND[doc.content_type] ?? doc.content_type}</dd>
              </div>
              <div>
                <dt className="font-mono text-[10px] uppercase tracking-[0.16em] text-paper-faint">Passages</dt>
                <dd className="mt-1.5">{chunks?.length ?? "—"}</dd>
              </div>
              <div className="col-span-2">
                <dt className="font-mono text-[10px] uppercase tracking-[0.16em] text-paper-faint">SHA-256</dt>
                <dd className="mt-1.5 break-all font-mono text-xs text-paper-dim">{doc.content_hash}</dd>
              </div>
              {doc.error && (
                <div className="col-span-2">
                  <dt className="font-mono text-[10px] uppercase tracking-[0.16em] text-paper-faint">Problem</dt>
                  <dd className="mt-1.5 text-rust">{doc.error}</dd>
                </div>
              )}
            </dl>

            <h3 className="mt-10 font-mono text-[11px] uppercase tracking-[0.18em] text-paper-dim">
              Indexed passages
            </h3>
            {chunks === null ? (
              <p className="mt-4 flex items-center gap-3 text-paper-dim">
                <Spinner /> Loading passages…
              </p>
            ) : chunks.length === 0 ? (
              <p className="mt-4 text-paper-faint">
                {doc.status === "ready" ? "No passages." : "Passages appear once processing finishes."}
              </p>
            ) : (
              <ol className="mt-4 space-y-4">
                {chunks.map((c) => (
                  <li key={c.chunk_index} className="bg-paper p-5 text-[14px] leading-relaxed text-ink/85">
                    <span className="mb-2 block font-mono text-[10px] uppercase tracking-[0.16em] text-ink/45">
                      §{c.chunk_index}
                    </span>
                    {c.text}
                  </li>
                ))}
              </ol>
            )}

            <div className="mt-10 border-t border-line pt-6">
              <Button variant="danger" onClick={() => onDelete(doc)}>
                Delete document
              </Button>
            </div>
          </>
        )}
      </motion.aside>
    </>
  );
}
