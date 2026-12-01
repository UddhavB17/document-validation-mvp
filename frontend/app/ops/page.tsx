"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorMessage, LoadingMessage } from "@/components/Message";
import { LedgerStamp } from "@/components/ops/LedgerStamp";
import type { OpsTATWorklist } from "@/lib/api";
import { t, useLocale, type Locale } from "@/lib/i18n";
import { useAdminUsers, useClaimOpsCase, useCurrentUser, useOpsTatMetrics, useOpsWorklist, useReassignOpsCase, useReleaseOpsCase, useReviewNextOpsCase } from "@/lib/queries";
import { formatWaitingSince } from "@/lib/waiting";

const VIEWS = ["ready", "mine", "waiting", "completed", "processing", "all"] as const;
const PAGE_SIZE = 10;
type QueueView = (typeof VIEWS)[number];
type QueueItem = OpsTATWorklist["applications"][number];

function countLabel(locale: Locale, count: number, noun: "cases" | "evidence" | "internal" | "documents") {
  if (locale === "en" && count === 1) {
    return { cases: "case", evidence: "document check", internal: "internal question", documents: "document to request" }[noun];
  }
  return t(locale, `ops.queue.${noun}`);
}

function RemainingWork({ item, locale }: { item: QueueItem; locale: Locale }) {
  const counts = item.remaining_counts;
  if (item.workflow_state === "processing") return <span className="text-sm text-desk-muted">{t(locale, "ops.queue.processingCounts")}</span>;
  if (item.workflow_state === "completed") return <span aria-label={t(locale, "ops.queue.view.completed")}>—</span>;
  if (!counts) return <Link className="ledger-link text-sm" href={`/ops/applications/${item.application_id}`}>{t(locale, "ops.queue.countUnavailable")}</Link>;
  const categories = (["evidence", "internal", "documents"] as const).filter((key) => counts[key] > 0);
  if (!categories.length) return <span className="text-sm text-desk-muted">{t(locale, "ops.queue.none")}</span>;
  return (
    <ul className="space-y-1">
      {categories.map((key) => (
        <li key={key}>
          <Link className="ledger-link inline-flex items-baseline gap-2 text-sm" href={`/ops/applications/${item.application_id}?work=${key}`}>
            <span className="font-mono tabular-nums">{counts[key]}</span> {countLabel(locale, counts[key], key)}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function QueueStatus({ item, locale }: { item: QueueItem; locale: Locale }) {
  if (item.workflow_state === "completed") return <LedgerStamp tone="ok">{t(locale, "ops.queue.view.completed")}</LedgerStamp>;
  if (item.workflow_state === "waiting_documents") return <LedgerStamp tone="warn">{t(locale, "ops.queue.view.waiting")}</LedgerStamp>;
  const tone = { needs_review: "warn", clean: "ok", processing: "electric", failed: "danger" } as const;
  return <LedgerStamp tone={tone[item.status]}>{t(locale, `ops.review.status.${item.status}`)}</LedgerStamp>;
}

function OwnershipButton({ item, currentUserId, locale }: { item: QueueItem; currentUserId: number; locale: Locale }) {
  const claim = useClaimOpsCase(item.application_id);
  const release = useReleaseOpsCase(item.application_id);
  if (item.workflow_state !== "ready" || (item.owner_user_id !== null && item.owner_user_id !== currentUserId)) return null;
  const isMine = item.owner_user_id === currentUserId;
  const mutation = isMine ? release : claim;
  return (
    <>
      <button type="button" className="ledger-link text-sm" disabled={mutation.isPending} onClick={() => mutation.mutate(undefined)}>
        {t(locale, mutation.isPending ? "ops.queue.working" : isMine ? "ops.queue.release" : "ops.queue.claim")}
      </button>
      {mutation.isError ? <p role="alert" className="text-xs text-desk-danger">{t(locale, "ops.queue.ownershipError")}</p> : null}
    </>
  );
}

function ReassignControl({ item, locale }: { item: QueueItem; locale: Locale }) {
  const users = useAdminUsers();
  const reassign = useReassignOpsCase(item.application_id);
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const candidates = users.data?.users.filter((user) => user.is_active && user.id !== item.owner_user_id);
  if (!candidates?.length) return null;
  return (
    <details className="mt-1 w-full text-xs">
      <summary className="cursor-pointer text-desk-muted">{t(locale, "ops.queue.changeOwner")}</summary>
      <form className="mt-2 grid gap-2" onSubmit={(event) => {
        event.preventDefault();
        reassign.mutate({ user_id: Number(target), reason: reason.trim() }, { onSuccess: () => { setTarget(""); setReason(""); } });
      }}>
        <select required className="ledger-input !min-h-8 w-full min-w-0 text-xs" value={target} onChange={(event) => setTarget(event.target.value)} aria-label={t(locale, "ops.queue.chooseOwner")}>
          <option value="">{t(locale, "ops.queue.chooseOwner")}</option>
          {candidates.map((user) => <option key={user.id} value={user.id}>{user.display_name}</option>)}
        </select>
        {target ? <>
          <input required minLength={3} className="ledger-input !min-h-8 w-full min-w-0 text-xs" value={reason} onChange={(event) => setReason(event.target.value)} placeholder={t(locale, "ops.queue.reason")} aria-label={t(locale, "ops.queue.reason")} />
          <button type="submit" className="ledger-link justify-self-start" disabled={reason.trim().length < 3 || reassign.isPending}>
            {t(locale, reassign.isPending ? "ops.queue.working" : "ops.queue.assign")}
          </button>
        </> : null}
        {reassign.isError ? <p role="alert" className="text-desk-danger">{t(locale, "ops.queue.ownershipError")}</p> : null}
      </form>
    </details>
  );
}

function QueueMetrics({ locale }: { locale: Locale }) {
  const metrics = useOpsTatMetrics();
  const data = metrics.data;
  if (!data) return metrics.isError ? (
    <button type="button" className="ledger-link text-sm" onClick={() => void metrics.refetch()}>{t(locale, "ops.queue.metricError")} {t(locale, "ops.common.retry")}</button>
  ) : <LoadingMessage message={t(locale, "ops.queue.metrics")} />;
  const duration = (minutes: number | null) => minutes === null ? "—" : new Intl.NumberFormat(locale === "hi" ? "hi-IN" : "en-IN", { style: "unit", unit: "minute", unitDisplay: "short", maximumFractionDigits: 0 }).format(minutes);
  const timings = [
    ["firstTouch", data.first_touch],
    ["firstOutcome", data.first_outcome_after_start],
    ["completion", data.ready_to_completion],
    ["excludingWait", data.ready_to_completion_excluding_document_wait],
    ["documentWait", data.document_wait],
  ] as const;
  const outcomes = [
    ["reopened", data.cases_reopened_after_documents],
    ["undos", data.decision_undo_count],
    ["requests", data.document_request_rounds.total],
    ["repeat", data.document_request_rounds.cases_with_multiple_requests],
  ] as const;
  return (
    <>
      <p className="text-xs text-desk-muted">{t(locale, "ops.queue.metricLegend")}</p>
      <dl className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {timings.map(([key, metric]) => (
          <div key={key}><dt className="text-xs text-desk-muted">{t(locale, `ops.queue.${key}`)}</dt><dd className="font-semibold">{duration(metric.p50_minutes)} / {duration(metric.p90_minutes)} <span className="text-xs font-normal text-desk-muted">({metric.sample_count} {t(locale, "ops.queue.cases")})</span></dd></div>
        ))}
        {outcomes.map(([key, count]) => <div key={key}><dt className="text-xs text-desk-muted">{t(locale, `ops.queue.${key}`)}</dt><dd className="font-semibold">{count}</dd></div>)}
      </dl>
    </>
  );
}

export default function OpsWorklistPage() {
  const { locale } = useLocale();
  const router = useRouter();
  const [view, setView] = useState<QueueView>("ready");
  const [filter, setFilter] = useState("all");
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [metricsOpen, setMetricsOpen] = useState(false);
  const [feedback, setFeedback] = useState("");
  const currentUser = useCurrentUser();
  const reviewNext = useReviewNextOpsCase();
  const worklist = useOpsWorklist(view, offset, PAGE_SIZE, search, filter);
  const data = worklist.data;

  useEffect(() => {
    const term = draft.trim();
    if (term === search) return;
    const timer = window.setTimeout(() => { setOffset(0); setSearch(term); }, 250);
    return () => window.clearTimeout(timer);
  }, [draft, search]);

  useEffect(() => {
    if (data && offset > 0 && offset >= data.total) setOffset(Math.max(0, Math.floor((data.total - 1) / PAGE_SIZE)) * PAGE_SIZE);
  }, [data, offset]);

  function changeView(next: QueueView) {
    setView(next);
    setFilter("all");
    setOffset(0);
    setFeedback("");
  }
  function clearFilters() {
    setDraft("");
    setSearch("");
    setFilter("all");
    setOffset(0);
  }

  return (
    <div className="mx-auto max-w-[1180px] space-y-5 ledger-animate-in">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="font-display text-[36px] font-semibold tracking-[-0.035em] text-desk-ink">{t(locale, "ops.worklist.title")}</h1>
        <button type="button" className="ledger-btn ledger-btn--electric" disabled={!currentUser.data || !data || reviewNext.isPending} onClick={() => {
          setFeedback("");
          reviewNext.mutate(undefined, { onSuccess: (result) => {
            const id = (result as { application_id: number | null }).application_id;
            if (id) router.push(`/ops/applications/${id}`);
            else setFeedback(t(locale, "ops.queue.noNext"));
          } });
        }}>{t(locale, reviewNext.isPending ? "ops.queue.loading" : "ops.worklist.reviewNext")}</button>
      </header>
      {reviewNext.isError ? <ErrorMessage message={t(locale, "ops.queue.ownershipError")} /> : null}
      {feedback ? <p role="status" className="text-sm text-desk-muted">{feedback}</p> : null}

      <section className="ledger-surface" aria-label={t(locale, "ops.queue.views")}>
        <div className="space-y-4 border-b border-[color:var(--border)] p-4">
          <div className="flex flex-wrap gap-2" role="group" aria-label={t(locale, "ops.queue.views")}>
            {VIEWS.map((key) => <button key={key} type="button" className={`ledger-filter-chip${view === key ? " is-active" : ""}`} aria-pressed={view === key} onClick={() => changeView(key)}>{t(locale, `ops.queue.view.${key}`)}</button>)}
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <input type="search" className="ledger-input w-full sm:max-w-sm" placeholder={t(locale, "ops.worklist.search")} aria-label={t(locale, "ops.worklist.search")} value={draft} onChange={(event) => setDraft(event.target.value)} />
            {view !== "processing" && view !== "completed" && view !== "waiting" ? (
              <select className="ledger-input w-full sm:w-auto" value={filter} onChange={(event) => { setFilter(event.target.value); setOffset(0); }} aria-label={t(locale, "ops.queue.status")}>
                <option value="all">{t(locale, "ops.queue.anyStatus")}</option>
                <option value="needs_review">{t(locale, "ops.worklist.filter.needsReview")}</option>
                <option value="clean">{t(locale, "ops.worklist.filter.clean")}</option>
                <option value="failed">{t(locale, "ops.worklist.filter.failed")}</option>
                {view === "all" ? <option value="processing">{t(locale, "ops.worklist.filter.processing")}</option> : null}
              </select>
            ) : null}
          </div>
        </div>

        {worklist.isError ? <div className="space-y-2 p-4"><ErrorMessage message={t(locale, "ops.queue.queueError")} /><button type="button" className="ledger-link text-sm" onClick={() => void worklist.refetch()}>{t(locale, "ops.common.retry")}</button></div> : null}
        {worklist.isLoading ? <div className="p-4" aria-busy="true"><LoadingMessage message={t(locale, "ops.queue.loading")} /></div> : null}

        {data && data.total === 0 ? (
          <div className="p-8 text-center" role="status">
            <p className="font-display text-xl text-desk-ink">{t(locale, search || filter !== "all" ? "ops.queue.noMatches" : "ops.queue.noCases")}</p>
            {search || filter !== "all" ? <button type="button" className="ledger-link mt-2" onClick={clearFilters}>{t(locale, "ops.queue.clear")}</button> : null}
          </div>
        ) : null}
        {data && data.applications.length > 0 ? (
          <>
            <div className="hidden grid-cols-[minmax(0,1.4fr)_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)] gap-3 border-b border-[color:var(--border)] px-4 py-3 text-xs font-semibold text-desk-muted md:grid">
              <span>{t(locale, "ops.queue.case")}</span><span>{t(locale, "ops.queue.summary")}</span><span>{t(locale, "ops.worklist.col.status")}</span><span>{t(locale, "ops.queue.owner")}</span>
            </div>
            <ul className="divide-y divide-[color:var(--border)]" aria-label={t(locale, `ops.queue.view.${view}`)}>
              {data.applications.map((item) => (
                <li key={item.application_id} className="grid gap-3 px-4 py-4 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)] md:items-start">
                  <div className="min-w-0">
                    <Link href={`/ops/applications/${item.application_id}`} className="ledger-link break-words font-display text-base font-semibold">{item.applicant_name || item.loan_id || `APP-${item.application_id}`}</Link>
                    <p className="mt-1 break-words font-mono text-xs text-desk-muted">{item.loan_id ? `${item.loan_id} · ` : ""}APP-{String(item.application_id).padStart(4, "0")}</p>
                  </div>
                  <div><p className="mb-1 text-xs text-desk-muted md:hidden">{t(locale, "ops.queue.summary")}</p><RemainingWork item={item} locale={locale} /></div>
                  <div className="min-w-0 space-y-1">
                    <QueueStatus item={item} locale={locale} />
                    {item.workflow_state === "waiting_documents" && item.waiting_reason ? <p className="break-words text-xs text-desk-muted">{item.waiting_reason}</p> : null}
                    {item.workflow_state === "ready" && item.queue_entered_at ? <p className="text-xs text-desk-muted">{t(locale, "ops.queue.queueAge")} · {formatWaitingSince(item.queue_entered_at)}</p> : null}
                  </div>
                  <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1 md:flex-col">
                    <span className="break-words text-sm text-desk-muted">{item.owner_name || t(locale, "ops.queue.unassigned")}</span>
                    {currentUser.data ? <OwnershipButton item={item} currentUserId={currentUser.data.id} locale={locale} /> : null}
                    {currentUser.data?.role === "admin" && item.workflow_state === "ready" ? <ReassignControl item={item} locale={locale} /> : null}
                  </div>
                </li>
              ))}
            </ul>
            <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-[color:var(--border)] px-4 py-3 text-sm text-desk-muted">
              <p aria-live="polite">{offset + 1}–{offset + data.applications.length} {t(locale, "ops.worklist.of")} {data.total} {countLabel(locale, data.total, "cases")}</p>
              {data.total > PAGE_SIZE ? <div className="flex gap-4">
                <button type="button" className="ledger-link" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>{t(locale, "ops.queue.previous")}</button>
                <button type="button" className="ledger-link" disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>{t(locale, "ops.queue.next")}</button>
              </div> : null}
            </footer>
          </>
        ) : null}
      </section>
      <details className="ledger-surface px-4 py-3" onToggle={(event) => setMetricsOpen(event.currentTarget.open)}>
        <summary className="cursor-pointer text-sm font-semibold text-desk-ink">{t(locale, "ops.queue.metrics")}</summary>
        {metricsOpen ? <div className="mt-3"><QueueMetrics locale={locale} /></div> : null}
      </details>
    </div>
  );
}
