"use client";

import { useState } from "react";
import type { OpsReviewItem } from "@/lib/api";
import { t, useLocale } from "@/lib/i18n";
import {
  belongsToView,
  type CheckDecision,
  isOpenCheck,
  itemTitle,
  workLabel,
  type WorkView,
} from "./reviewWork";

export function FindingsList({ items, view, onView, onOpen }: {
  items: OpsReviewItem[];
  view: WorkView;
  onView: (view: WorkView) => void;
  onOpen: (item: OpsReviewItem) => void;
}) {
  const { locale } = useLocale();
  const hi = locale === "hi";
  const [limit, setLimit] = useState(12);
  const filtered = items.filter((item) => belongsToView(item, view));
  const open = filtered.filter(isOpenCheck);
  const saved = filtered.filter((item) => !isOpenCheck(item));
  const row = (item: OpsReviewItem) => (
    <li key={item.check_key} className="border-b border-[color:var(--border)] last:border-b-0">
      <button
        type="button"
        onClick={() =>
          onOpen(item)}
        className="block w-full rounded-md px-2 py-3 text-left hover:bg-[color:var(--surface-muted)]"
      >
        <span className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
          <span className="break-words font-semibold text-desk-ink">{itemTitle(item, locale)}</span>
          {item.status && (
            <span className="text-xs font-semibold text-desk-indigo">
              {workLabel(item.status as CheckDecision, locale)}
              {item.actor_name && " · " + item.actor_name}
            </span>
          )}
        </span>
        <span className="mt-1 block break-words text-sm text-desk-muted">
          {[
            item.person,
            item.document,
            item.pages.length > 0 ? t(locale, "ops.evidence.pageOf") + " " + item.pages[0] : undefined,
          ].filter(Boolean).join(" · ")}
        </span>
        {item.next_action?.[locale] && <span className="mt-1 block text-sm">{item.next_action[locale]}</span>}
      </button>
    </li>
  );
  return (
    <section
      className="ledger-surface space-y-3 p-4 sm:p-5"
      id="review-work"
      aria-labelledby="review-work-title"
    >
      <h2 id="review-work-title" tabIndex={-1} className="font-display text-2xl font-semibold">
        {hi ? "समीक्षा कार्य" : "Review work"}
      </h2>
      <div className="flex flex-wrap gap-2" role="group" aria-label={hi ? "जाँच का प्रकार" : "Type of work"}>
        {(["all", "evidence", "internal", "documents", "checklist"] as const).map((key) => (
          <button
            key={key}
            type="button"
            aria-pressed={view === key}
            className={`ledger-filter-chip${view === key ? " is-active" : ""}`}
            onClick={() => {
              setLimit(12);
              onView(key);
            }}
          >
            {workLabel(key, locale)}{" "}
            <span className="count">
              {items.filter((i) => belongsToView(i, key) && isOpenCheck(i)).length}
            </span>
          </button>
        ))}
      </div>
      {open[0]
        ? (
          <>
            <button type="button" className="ledger-btn ledger-btn--electric" onClick={() => onOpen(open[0])}>
              {hi ? "अगली खुली जाँच" : "Review next open check"} →
            </button>
            <ul>{open.slice(0, limit).map(row)}</ul>
            {open.length > limit && (
              <button
                type="button"
                className="ledger-link"
                onClick={() => setLimit(limit + 12)}
              >
                {hi ? "और जाँच दिखाएँ" : "Show more checks"} ({open.length - limit})
              </button>
            )}
          </>
        )
        : (
          <p className="text-sm text-desk-muted">
            {hi ? "इस सूची में कोई लंबित जाँच नहीं है।" : "No open checks in this list."}
          </p>
        )}
      {saved.length > 0 && (
        <details className="border-t border-[color:var(--border)] pt-3">
          <summary className="cursor-pointer text-sm font-bold">
            {hi ? "सहेजी गई जाँच" : "Completed checks"} ({saved.length})
          </summary>
          <ul>{saved.map(row)}</ul>
        </details>
      )}
    </section>
  );
}
