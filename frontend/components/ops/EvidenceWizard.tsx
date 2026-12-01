"use client";

import { useEffect, useRef, useState } from "react";
import { EvidencePageImage } from "@/components/evidence/EvidencePageImage";
import { api, type OpsReviewItem } from "@/lib/api";
import { evidenceProxyDocumentUrl } from "@/lib/evidenceProxy";
import { t, useLocale } from "@/lib/i18n";
import { bboxToStyle, severityBoxClass } from "./bbox";
import { type CheckDecision, itemTitle, workLabel } from "./reviewWork";

export type WizardMode = { kind: "check"; key: string } | { kind: "page"; page: number };

export function EvidenceWizard(
  {
    applicationId,
    mode,
    item,
    files,
    isOwner,
    saving,
    feedback,
    onClose,
    onSave,
    onClaim,
    related,
    next,
    onOpenItem,
    onRequest,
  }: {
    applicationId: number;
    mode: WizardMode;
    item?: OpsReviewItem;
    files: string[];
    isOwner: boolean;
    saving: boolean;
    feedback: string;
    onClose: () => void;
    onSave: (status: CheckDecision, note: string) => void;
    onClaim?: () => void;
    related: OpsReviewItem[];
    next?: OpsReviewItem;
    onRequest: () => void;
    onOpenItem: (item: OpsReviewItem) => void;
  },
) {
  const { locale } = useLocale();
  const hi = locale === "hi";
  const [selected, setSelected] = useState<number | null>(null);
  const [note, setNote] = useState(item?.note ?? "");
  const [failedPage, setFailedPage] = useState<number | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const pages = item?.pages ?? [];
  const page = mode.kind === "page" ? mode.page : selected ?? item?.evidence?.page ?? pages[0];
  const source = item?.sources?.find((row) => row.page === page);
  const box = item?.evidence?.page === page && item?.evidence?.bbox ? bboxToStyle(item.evidence.bbox) : null;
  const title = item ? itemTitle(item, locale) : t(locale, "ops.evidence.pageOf") + " " + page;
  useEffect(() => {
    heading.current?.focus();
  }, []);
  useEffect(() => {
    const handle = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !saving) onClose();
    };
    document.addEventListener("keydown", handle);
    return () => document.removeEventListener("keydown", handle);
  }, [onClose, saving]);

  return (
    <section className="mx-auto max-w-[1024px] space-y-4">
      <button type="button" className="ledger-link" disabled={saving} onClick={onClose}>
        ← {t(locale, "ops.evidence.backToCase")}
      </button>
      <div className="ledger-surface space-y-3 p-4 sm:p-6">
        {item?.category && (
          <p className="text-xs font-bold text-desk-indigo">{workLabel(item.category, locale)}</p>
        )}
        <h1
          ref={heading}
          tabIndex={-1}
          className="break-words font-display text-3xl font-semibold text-desk-ink"
        >
          {title}
        </h1>
        {item?.detail?.[locale] && (
          <p className="max-w-prose whitespace-pre-line break-words text-sm text-desk-muted">
            {item.detail[locale]}
          </p>
        )}
        {item?.ai_detail?.[locale] && (locale !== "hi" || item.ai_detail.hi !== item.ai_detail.en) && (
          <div className="rounded-desk border-l-2 border-[color:var(--electric)] px-3 text-sm">
            <strong>{hi ? "एआई समीक्षा" : "AI review"}</strong>
            <p className="whitespace-pre-line break-words">{item.ai_detail[locale]}</p>
          </div>
        )}
        {item?.next_action?.[locale] && (
          <p className="text-sm font-semibold text-desk-ink">{item.next_action[locale]}</p>
        )}
        {item && (item.expected || item.found) && (
          <dl className="grid gap-3 rounded-desk bg-[color:var(--surface-muted)] p-3 text-sm sm:grid-cols-2">
            {[[hi ? "अपेक्षित मान" : "Expected value", item.expected], [
              hi ? "दस्तावेज़ में" : "In the document",
              item.found,
            ]].map(([label, value]) =>
              value && (
                <div key={label}>
                  <dt className="text-xs text-desk-muted">{label}</dt>
                  <dd className="break-words font-semibold">{value}</dd>
                </div>
              )
            )}
          </dl>
        )}
        {page
          ? (
            <div className="flex flex-wrap items-center gap-3 border-t border-[color:var(--border)] pt-3 text-sm">
              {pages.length > 1 && (
                <label>
                  {hi ? "साक्ष्य पृष्ठ" : "Evidence page"}{" "}
                  <select
                    className="ledger-input"
                    value={page}
                    onChange={(event) => setSelected(Number(event.target.value))}
                  >
                    {pages.map((p) => <option key={p} value={p}>{p}</option>)}
                  </select>
                </label>
              )}
              {source && (
                <span className="min-w-0 break-all">
                  {source.filename} · {t(locale, "ops.evidence.pageOf")} {source.source_page}
                </span>
              )}
              {source?.source_document_id && (
                <a
                  className="ledger-link"
                  href={evidenceProxyDocumentUrl(applicationId, page, source.source_page)}
                  target="_blank"
                  rel="noreferrer"
                >
                  {hi ? "मूल दस्तावेज़ खोलें" : "Open source document"} ↗
                </a>
              )}
              <a
                className="ledger-link"
                href={api.sourcePdfUrl(applicationId, page)}
                target="_blank"
                rel="noreferrer"
              >
                {hi ? "पूरी फ़ाइल खोलें" : "Open full file"} · {t(locale, "ops.evidence.pageOf")} {page} ↗
              </a>
            </div>
          )
          : (
            <div className="rounded-desk bg-[color:var(--surface-muted)] p-3 text-sm">
              <p>{hi ? "इस जाँच के लिए कोई पृष्ठ दर्ज नहीं है।" : "No source page was cited for this check."}</p>
              {files.length > 0 && (
                <details className="mt-2">
                  <summary className="cursor-pointer font-semibold">
                    {hi ? "जमा की गई फ़ाइलें" : "Submitted files"} ({files.length})
                  </summary>
                  <ul className="mt-2 max-h-60 list-disc space-y-1 overflow-auto pl-5">
                    {files.map((file, i) => <li className="break-all" key={i}>{file}</li>)}
                  </ul>
                </details>
              )}
            </div>
          )}
      </div>
      {item && (
        <div className="ledger-surface space-y-3 p-4">
          {item.status && (
            <p className="text-sm font-semibold">
              {workLabel(item.status as CheckDecision, locale)}
              {item.actor_name ? " · " + item.actor_name : ""}
              {item.updated_at
                ? " · " + new Date(item.updated_at).toLocaleString(hi ? "hi-IN" : "en-IN")
                : ""}
            </p>
          )}
          {isOwner
            ? (
              <>
                <label className="block text-sm font-semibold">
                  {hi ? "टिप्पणी (वैकल्पिक)" : "Review note (optional)"}
                  <textarea
                    className="ledger-input mt-1 w-full"
                    rows={2}
                    maxLength={2000}
                    value={note}
                    onChange={(event) => setNote(event.target.value)}
                  />
                </label>
                <div className="flex flex-wrap gap-2">
                  {(["checked", "exception_confirmed", "needs_help"] as const).map((decision) => (
                    <button
                      key={decision}
                      type="button"
                      disabled={saving}
                      className={decision === "checked"
                        ? "ledger-btn ledger-btn--electric"
                        : "ledger-btn ledger-btn--outline"}
                      onClick={() => onSave(decision, note)}
                    >
                      {decision === "checked"
                        ? t(locale, "ops.evidence.markOk")
                        : workLabel(decision, locale)}
                    </button>
                  ))}
                </div>
              </>
            )
            : (
              <>
                <p className="text-sm text-desk-muted">
                  {hi ? "इस मामले का समीक्षक जाँच सहेज सकता है।" : "The assigned reviewer can save this check."}
                </p>
                {onClaim && (
                  <button
                    type="button"
                    className="ledger-btn ledger-btn--electric"
                    onClick={onClaim}
                    disabled={saving}
                  >
                    {hi ? "मामला लें" : "Claim case"}
                  </button>
                )}
                {item.note && <p className="whitespace-pre-wrap text-sm">{item.note}</p>}
              </>
            )}
          {item.category === "documents" && isOwner && (
            <button
              type="button"
              disabled={saving}
              className="ledger-btn ledger-btn--outline"
              onClick={onRequest}
            >
              {hi ? "दस्तावेज़ अनुरोध तैयार करें" : "Prepare document request"}
            </button>
          )}
          {next && (
            <button
              type="button"
              className="ledger-link text-sm"
              disabled={saving}
              onClick={() => onOpenItem(next)}
            >
              {hi ? "अगली खुली जाँच" : "Next open check"} →
            </button>
          )}
          {feedback && <p role="status" className="text-sm font-semibold">{feedback}</p>}
          {related.length > 0 && (
            <div className="border-t border-[color:var(--border)] pt-2 text-sm">
              <p className="font-semibold">{hi ? "संबंधित जाँच" : "Related checks"}</p>
              {related.map((r) => (
                <button
                  type="button"
                  key={r.check_key}
                  disabled={saving}
                  onClick={() => onOpenItem(r)}
                  className="ledger-link mr-3"
                >
                  {itemTitle(r, locale)} →
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      {page && (
        <div className="ledger-surface overflow-hidden p-2 sm:p-4">
          {failedPage === page
            ? (
              <div role="alert" className="space-y-2 p-4">
                <p>{hi ? "यह पृष्ठ नहीं खुल सका।" : "This source page could not be loaded."}</p>
                <button className="ledger-link" onClick={() => setFailedPage(null)}>
                  {t(locale, "ops.common.retry")}
                </button>
              </div>
            )
            : (
              <div className="relative mx-auto w-fit max-w-full">
                <EvidencePageImage
                  key={page}
                  applicationId={applicationId}
                  pageNumber={page}
                  alt={t(locale, "ops.evidence.pageOf") + " " + page}
                  className="mx-auto h-auto max-w-full"
                  onError={() => setFailedPage(page)}
                />
                {box && (
                  <div
                    aria-hidden
                    className={`pointer-events-none absolute border-2 ${severityBoxClass(item?.severity)}`}
                    style={box}
                  />
                )}
              </div>
            )}
        </div>
      )}
    </section>
  );
}
