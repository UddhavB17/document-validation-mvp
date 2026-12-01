"use client";

import { type OpsChecklistRow, api } from "@/lib/api";
import { t, type Locale, useLocale } from "@/lib/i18n";

import { LedgerStamp } from "./LedgerStamp";

function ChecklistItem({ row, locale, onOpenPage }: {
  row: OpsChecklistRow;
  locale: Locale;
  onOpenPage: (page: number) => void;
}) {
  const statuses = {
    FOUND: t(locale, "ops.review.statusFound"),
    MISSING: t(locale, "ops.review.checklistMissing"),
    NOT_CHECKED: t(locale, "ops.review.checklistManual"),
  };
  const pageLink = (page: number) => (
    <button key={page} type="button" className="ledger-link" onClick={() => onOpenPage(page)}>
      {t(locale, "ops.evidence.pageOf")} {page}
    </button>
  );
  return (
    <li className="space-y-1.5 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <span className="min-w-0 break-words text-sm font-semibold text-desk-ink">{row.description}</span>
        <span className="text-xs text-desk-muted">{statuses[row.status]}</span>
      </div>
      {row.pages.length > 0 ? (
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
          {row.pages.slice(0, 3).map(pageLink)}
          {row.pages.length > 3 ? (
            <details className="w-full">
              <summary className="cursor-pointer text-desk-muted">
                {t(locale, "ops.review.morePages")} ({row.pages.length - 3})
              </summary>
              <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">{row.pages.slice(3).map(pageLink)}</div>
            </details>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

export function OpsChecklist({ rows, applicationId, counts, onOpenPage }: {
  rows: OpsChecklistRow[];
  applicationId: number;
  counts: { found: number; missing: number; not_checked: number };
  onOpenPage: (page: number) => void;
}) {
  const { locale } = useLocale();
  const foundRows = rows.filter(row => row.status === "FOUND");
  const actionRows = rows.filter(row => row.status !== "FOUND");
  const collapseFound = foundRows.length > 0 && rows.length > 8;
  const renderRow = (row: OpsChecklistRow) => (
    <ChecklistItem key={row.s_no} row={row} locale={locale} onOpenPage={onOpenPage} />
  );
  return (
    <aside className="ledger-surface min-w-0 p-4" aria-labelledby="ops-checklist-heading">
      <h2 id="ops-checklist-heading" className="font-display text-[22px] font-semibold text-desk-ink">
        {t(locale, "ops.review.checklist")}
      </h2>
      <div className="mt-3 flex flex-wrap gap-2">
        <LedgerStamp tone="ok">{counts.found} {t(locale, "ops.review.checklistFound")}</LedgerStamp>
        <LedgerStamp tone={counts.missing ? "danger" : "muted"}>{counts.missing} {t(locale, "ops.review.checklistMissing")}</LedgerStamp>
        <LedgerStamp tone={counts.not_checked ? "warn" : "muted"}>{counts.not_checked} {t(locale, "ops.review.checklistManual")}</LedgerStamp>
      </div>
      <ul className="mt-3 divide-y divide-[color:var(--border)]">
        {actionRows.map(renderRow)}
        {!collapseFound ? foundRows.map(renderRow) : null}
      </ul>
      {collapseFound ? (
        <details className="mt-2 rounded-desk border border-[color:var(--border)] px-3 py-2">
          <summary className="cursor-pointer text-sm font-semibold text-desk-muted">
            {t(locale, "ops.review.statusFound")} ({foundRows.length})
          </summary>
          <ul className="mt-2 divide-y divide-[color:var(--border)]">{foundRows.map(renderRow)}</ul>
        </details>
      ) : null}
      <a className="ledger-link mt-4 inline-block text-sm" href={api.sourcePdfUrl(applicationId)} target="_blank" rel="noreferrer">
        {t(locale, "ops.review.checklistFullPdf")}
      </a>
    </aside>
  );
}
