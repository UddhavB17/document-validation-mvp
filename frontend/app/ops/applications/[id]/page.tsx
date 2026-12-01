"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ErrorMessage, LoadingMessage } from "@/components/Message";
const EvidenceWizard = dynamic(
  () => import("@/components/ops/EvidenceWizard").then((module) => module.EvidenceWizard),
  { ssr: false },
);
import type { WizardMode } from "@/components/ops/EvidenceWizard";
import { FindingsList } from "@/components/ops/FindingsList";
import { LedgerStamp } from "@/components/ops/LedgerStamp";
import { OpsChecklist } from "@/components/ops/OpsChecklist";
import { ReviewNarrative } from "@/components/ReviewNarrative";
import { clampPercentage, pickText, statusProgressPercentage } from "@/components/ops/opsUtils";
import { opsStatusSchema, type OpsReviewItem } from "@/lib/api";
import { t, useLocale } from "@/lib/i18n";
import { isApplicationReviewPollingStatus, useApplicationStatus, useClaimOpsCase, useCurrentUser, useOpsApplication, useOpsWorkflow, useReleaseOpsCase, useRequestOpsDocuments, useReviewNextOpsCase, useSaveOpsCheck, useUpdateOpsDocumentItem } from "@/lib/queries";

import { belongsToView, isOpenCheck, workView, type CheckDecision } from "@/components/ops/reviewWork";

function OpsWorkflowPanel({ applicationId, draft }: { applicationId: number; draft: string | null }) {
  const workflow = useOpsWorkflow(applicationId);
  const currentUser = useCurrentUser();
  const claimCase = useClaimOpsCase(applicationId);
  const releaseCase = useReleaseOpsCase(applicationId);
  const requestDocuments = useRequestOpsDocuments(applicationId);
  const updateDocument = useUpdateOpsDocumentItem(applicationId);
  const nextCase = useReviewNextOpsCase();
  const [requestedItems, setRequestedItems] = useState("");
  const [requestMessage, setRequestMessage] = useState("");
  const [followUpAt, setFollowUpAt] = useState("");
  const [linkedFileIds, setLinkedFileIds] = useState<Record<number, string>>({});
  const documentInput = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (draft) {
      setRequestedItems(draft);
      documentInput.current?.focus();
    }
  }, [draft]);
  const [feedback, setFeedback] = useState("");
  const data = workflow.data;
  const ownerId = data?.case.owner_user_id;
  const isOwner = ownerId != null && ownerId === currentUser.data?.id;
  async function sendDocumentRequest() {
    const items = requestedItems.split("\n").map((item) => item.trim()).filter(Boolean);
    try {
      await requestDocuments.mutateAsync({ message: requestMessage, items, follow_up_at: followUpAt ? new Date(followUpAt).toISOString() : undefined });
      setRequestedItems(""); setRequestMessage(""); setFollowUpAt(""); setFeedback("Document request saved. This case is now waiting for documents.");
    } catch (error) {
      setFeedback(error instanceof Error ? error.message : "Could not save the document request.");
    }
  }

  if (workflow.isLoading) return <div className="ledger-surface p-4 text-sm text-desk-muted">Loading Ops workflow…</div>;
  if (workflow.isError || !data) return <div className="ledger-surface p-4 text-sm text-desk-muted">Could not load Ops ownership and follow-up. <button type="button" className="ledger-link" onClick={() => void workflow.refetch()}>Retry</button></div>;
  return (
    <section className="ledger-surface space-y-5 p-4 sm:p-5" aria-label="Ops workflow">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-xl font-semibold text-desk-ink">Case ownership and progress</h2>
          <p className="mt-1 text-xs text-desk-muted">{data.case.owner_name ? `Owned by ${data.case.owner_name}` : "No reviewer owns this case"} · Ready since {data.case.ready_at ? new Date(data.case.ready_at).toLocaleString() : "time unknown"}</p>
          {data.case.waiting_reason ? <p className="mt-1 text-xs font-semibold text-desk-muted">{data.case.waiting_reason}</p> : null}
        </div>
        {isOwner ? (
          <button type="button" className="ledger-btn ledger-btn--outline" disabled={releaseCase.isPending} onClick={() => void releaseCase.mutateAsync(undefined).catch((error) => setFeedback(error instanceof Error ? error.message : "Could not release this case."))}>Release case</button>
        ) : ownerId === null && data.case.workflow_state === "ready" ? (
          <button type="button" className="ledger-btn ledger-btn--electric" disabled={claimCase.isPending} onClick={() => void claimCase.mutateAsync(undefined).catch((error) => setFeedback(error instanceof Error ? error.message : "Could not claim this case."))}>Claim case</button>
        ) : null}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-2">
          <h3 className="text-sm font-bold text-desk-ink">Request documents</h3>
          <label className="block text-xs font-semibold text-desk-muted">Items, one per line<textarea ref={documentInput} className="ledger-input mt-1 min-h-20 w-full" value={requestedItems} onChange={(event) => setRequestedItems(event.target.value)} /></label>
          <label className="block text-xs font-semibold text-desk-muted">Message<textarea className="ledger-input mt-1 min-h-20 w-full" value={requestMessage} onChange={(event) => setRequestMessage(event.target.value)} /></label>
          <label className="block text-xs font-semibold text-desk-muted">Follow-up date<input className="ledger-input mt-1 w-full" type="date" value={followUpAt} onChange={(event) => setFollowUpAt(event.target.value)} /></label>
          <button type="button" className="ledger-btn ledger-btn--electric" disabled={!isOwner || requestDocuments.isPending || !requestedItems.trim() || !requestMessage.trim()} onClick={() => void sendDocumentRequest()}>{requestDocuments.isPending ? "Saving…" : "Save request and wait"}</button>
        </div>
        <div>
          <h3 className="text-sm font-bold text-desk-ink">Document follow-up</h3>
          {data.document_requests.length === 0 ? <p className="mt-2 text-sm text-desk-faint">No document requests recorded.</p> : null}
          {data.document_requests.map((request) => (
            <div key={request.id} className="mt-2 rounded-desk border border-[color:var(--border)] p-3">
              <p className="text-sm font-semibold text-desk-ink">{request.status === "open" ? "Waiting for documents" : "Request resolved"}</p>
              <p className="mt-1 whitespace-pre-wrap text-xs text-desk-muted">{request.message}</p>
              {request.follow_up_at ? <p className="mt-1 text-xs text-desk-muted">Follow up: {new Date(request.follow_up_at).toLocaleDateString()}</p> : null}
              {data.document_request_items.filter((item) => item.request_id === request.id).map((item) => (
                <div key={item.id} className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[color:var(--border)] pt-2 text-xs">
                  <span>{item.item} · {item.status}{item.uploaded_file_id ? ` · file ${item.uploaded_file_id}` : ""}</span>
                  {request.status === "open" && isOwner ? <div className="flex gap-2"><input aria-label="Uploaded file ID" className="ledger-input !min-h-8 w-24" type="number" min="1" value={linkedFileIds[item.id] ?? ""} onChange={(event) => setLinkedFileIds((ids) => ({...ids, [item.id]: event.target.value}))} placeholder="File ID" /><button type="button" className="ledger-link" onClick={() => void updateDocument.mutateAsync({ requestId: request.id, itemId: item.id, status: "received", uploadedFileId: linkedFileIds[item.id] ? Number(linkedFileIds[item.id]) : undefined }).catch((error) => setFeedback(error instanceof Error ? error.message : "Could not update this item."))}>Received</button><button type="button" className="ledger-link" onClick={() => void updateDocument.mutateAsync({ requestId: request.id, itemId: item.id, status: "outstanding" }).catch((error) => setFeedback(error instanceof Error ? error.message : "Could not update this item."))}>Still outstanding</button></div> : null}
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>

      <div>
        <h3 className="text-sm font-bold text-desk-ink">Case history</h3>
        <ul className="mt-2 space-y-1 text-xs text-desk-muted">{data.events.slice(0, 8).map((event) => <li key={event.id}>{event.actor_name || "System"} · {event.action.replace(/_/g, " ")} · {new Date(event.occurred_at).toLocaleString()}{event.reason ? ` · ${event.reason}` : ""}</li>)}</ul>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="ledger-btn ledger-btn--outline" disabled={nextCase.isPending} onClick={() => void nextCase.mutateAsync(undefined).then((result) => { const nextId = (result as { application_id?: number | null }).application_id; if (nextId) window.location.assign(`/ops/applications/${nextId}`); else setFeedback("No other ready case is available."); }).catch((e) => setFeedback(e instanceof Error ? e.message : "Could not open the next case."))}>Review next</button>
        {data.latest_decision ? <p className="text-sm font-semibold text-desk-muted">Latest outcome: {data.latest_decision.decision} · {data.latest_decision.decided_at ? new Date(data.latest_decision.decided_at).toLocaleString() : "time unknown"}</p> : null}
        {feedback ? <p role="status" className="text-sm text-desk-muted">{feedback}</p> : null}
      </div>
    </section>
  );
}

export default function OpsApplicationPage() {
  const params = useParams<{ id: string }>();
  const applicationId = Number(params.id);
  const isValid = Number.isInteger(applicationId) && applicationId > 0;
  const { locale } = useLocale();
  const ops = useOpsApplication(isValid ? applicationId : null);
  const status = useApplicationStatus(isValid ? applicationId : null);
  const [wizard, setWizard] = useState<WizardMode | null>(null);
  const paramsQuery = useSearchParams();
  const requestedView = workView(paramsQuery.get("work"));
  const [view, setView] = useState(requestedView);
  useEffect(() => setView(requestedView), [requestedView]);
  const workflow = useOpsWorkflow(isValid && !!ops.data && ops.data.status !== "processing" && ops.data.status !== "failed" ? applicationId : null);
  const user = useCurrentUser();
  const save = useSaveOpsCheck(applicationId);
  const claim = useClaimOpsCase(applicationId);
  const [feedback, setFeedback] = useState("");
  const opener = useRef<HTMLElement | null>(null);
  const [requestDraft, setRequestDraft] = useState<string | null>(null);
  const wasProcessing = useRef(false);

  const liveStatus = status.data?.status ?? ops.data?.status;
  const opsStatus = opsStatusSchema.parse(liveStatus);
  const processing = opsStatus === "processing";

  useEffect(() => {
    if (processing) {
      wasProcessing.current = true;
    }
  }, [processing]);

  useEffect(() => {
    if (wasProcessing.current && liveStatus && !isApplicationReviewPollingStatus(liveStatus)) {
      wasProcessing.current = false;
      void ops.refetch();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [liveStatus]);

  useEffect(() => {
    setFeedback("");
    setRequestDraft(null);
    setWizard(null);
  }, [applicationId]);

  const items = workflow.data?.review_items ?? [];
  const selected = wizard?.kind === "check" ? items.find((item) => item.check_key === wizard.key) : undefined;
  const owner = workflow.data?.case.owner_user_id;
  const ready = workflow.data?.case.workflow_state === "ready";
  const isOwner = ready && owner != null && owner === user.data?.id;
  const openItem = (item: OpsReviewItem) => {
    if (!wizard) opener.current = document.activeElement as HTMLElement;
    setRequestDraft(null);
    setFeedback("");
    setWizard({ kind: "check", key: item.check_key });
  };
  const closeViewer = () => {
    setWizard(null);
    requestAnimationFrame(() => {
      const target = opener.current?.isConnected ? opener.current : document.getElementById("review-work-title");
      target?.focus();
    });
  };
  async function saveDecision(decision: CheckDecision, note: string) {
    if (!selected || !isOwner) return;
    try {
      await save.mutateAsync({ check_key: selected.check_key, evidence_revision: selected.evidence_revision, status: decision, note });
      setFeedback(locale === "hi" ? "जाँच सहेजी गई।" : "Review saved.");
    } catch (error) {
      setFeedback(error instanceof Error ? error.message : "Could not save the review.");
      void workflow.refetch();
    }
  }
  if (!isValid) {
    return (
      <div className="mx-auto max-w-[1100px] space-y-4">
        <ErrorMessage message={t(locale, "ops.review.loadError")} />
        <Link href="/ops" className="ledger-link text-sm">
          {t(locale, "ops.review.back")}
        </Link>
      </div>
    );
  }

  if (ops.isLoading) {
    return (
      <div className="mx-auto max-w-[1180px] space-y-4">
        <div className="h-16 rounded-desk ledger-shimmer" />
        <div className="h-28 rounded-desk ledger-shimmer" />
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(280px,.8fr)]">
          <div className="h-80 rounded-desk ledger-shimmer" />
          <div className="h-80 rounded-desk ledger-shimmer" />
        </div>
        <LoadingMessage message={t(locale, "ops.review.loading")} />
      </div>
    );
  }

  if (ops.isError || !ops.data) {
    return (
      <div className="mx-auto max-w-[1100px] space-y-4">
        <ErrorMessage message={t(locale, "ops.review.loadError")} />
        <div className="flex gap-3">
          <button type="button" onClick={() => void ops.refetch()} className="ledger-btn ledger-btn--outline">
            {t(locale, "ops.common.retry")}
          </button>
          <Link href="/ops" className="ledger-btn ledger-btn--electric">
            {t(locale, "ops.review.back")}
          </Link>
        </div>
      </div>
    );
  }

  const data = ops.data;
  const statusPercentage = statusProgressPercentage(status.data);
  const percentage = statusPercentage ?? clampPercentage(data.processing.percentage);
  const failureReason = status.data?.job?.failure_reason ?? data.processing.failure_reason;

  let viewer = null;
  if (wizard && (wizard.kind === "page" || selected)) {
    const related = items.filter((i) => selected?.related_check_keys?.includes(i.check_key));
    const next = items.find((i) => i.check_key !== selected?.check_key && belongsToView(i, view) && isOpenCheck(i));
    viewer = (
      <EvidenceWizard key={wizard.kind === "check" ? wizard.key : wizard.page}
        applicationId={applicationId} mode={wizard} item={selected} files={workflow.data?.source_files ?? []}
        isOwner={isOwner} saving={save.isPending || claim.isPending} feedback={feedback} onClose={closeViewer}
        onRequest={() => {
          if (!selected) return;
          setRequestDraft([selected.document, selected.person].filter(Boolean).join(" · ") || (locale === "hi" ? "आवश्यक दस्तावेज़" : "Required document"));
          setWizard(null);
        }}
        onSave={saveDecision} onOpenItem={openItem} related={related} next={next}
        onClaim={ready && owner === null ? () => void claim.mutateAsync(undefined).catch((e) => setFeedback(e instanceof Error ? e.message : "Could not claim case.")) : undefined}
      />
    );
  }

  return (<>
    {viewer}
    <div hidden={Boolean(viewer)} className="mx-auto max-w-[1180px] space-y-4">
      <div className="ledger-surface flex flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div className="min-w-0">
          <Link href="/ops" className="ledger-link text-sm">
            ← {t(locale, "ops.review.back")}
          </Link>
          <h1 className="mt-1 font-display text-[30px] font-semibold tracking-[-0.03em] text-desk-ink">
            {data.applicant_name || t(locale, "ops.common.unknown")}
          </h1>
          <p className="mt-0.5 font-mono text-xs text-desk-muted">
            {data.loan_id || t(locale, "ops.common.unknown")} · APP-{String(data.application_id).padStart(4, "0")}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <LedgerStamp
            tone={
              opsStatus === "needs_review"
                ? "warn"
                : opsStatus === "clean"
                  ? "ok"
                  : opsStatus === "failed"
                    ? "danger"
                    : "electric"
            }
          >
            {t(locale, `ops.review.status.${opsStatus}`)}
          </LedgerStamp>
          <button type="button" onClick={() => { void ops.refetch(); if (workflow.data) void workflow.refetch(); }} className="ledger-btn ledger-btn--outline !min-h-[36px] !px-3 !text-xs">
            {t(locale, "ops.review.refresh")}
          </button>
        </div>
      </div>

      {opsStatus === "processing" ? (
        <section className="ledger-hero px-5 py-4" role="status" aria-live="polite">
          <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-[color:var(--electric)]">
            {t(locale, "ops.review.processing")}
          </p>
          <p className="mt-2 text-sm text-[color:var(--hero-muted)]">{t(locale, "ops.review.processingDetail")}</p>
          <div
            className="mt-3 h-2 overflow-hidden rounded-full bg-white/15"
            role="progressbar"
            aria-valuenow={Math.round(percentage)}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-label={t(locale, "ops.review.processing")}
          >
            <div className="h-full rounded-full bg-[color:var(--electric)] transition-all" style={{ width: `${percentage}%` }} />
          </div>
          <p className="mt-1 font-mono text-xs text-[color:var(--hero-muted)]">
            {Math.round(percentage)}% {t(locale, "ops.review.progress")}
          </p>
        </section>
      ) : null}

      {opsStatus === "failed" && failureReason ? (
        <p role="alert" className="rounded-desk border border-[color:var(--danger)] bg-[color:var(--danger-muted)] px-4 py-3 text-sm font-semibold text-desk-danger">
          {failureReason}
        </p>
      ) : null}

      {opsStatus !== "processing" && opsStatus !== "failed" && (
        <section className="ledger-surface space-y-3 p-5 text-desk-ink" aria-labelledby="ops-summary-heading" lang={locale}>
          <h2 id="ops-summary-heading" className="font-display text-[22px] font-semibold">
            {t(locale, "ops.review.summaryHeading")}
          </h2>
          <ReviewNarrative text={pickText(data.summary, locale)} moreLabel={t(locale, "ops.review.readSummary")} />
        </section>
      )}

      {opsStatus !== "processing" && opsStatus !== "failed" && <>
        {feedback && <p role="status" className="text-sm text-desk-muted">{feedback}</p>}
        {workflow.data && workflow.data.changed_review_items > 0 && <p role="status" className="ledger-surface p-3 text-sm">{locale === "hi" ? "पुराने निर्णयों के साक्ष्य बदल गए हैं। दोबारा जाँचें।" : "Some earlier decisions apply to different evidence. Review the current open checks."}</p>}
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.45fr)_minmax(280px,.85fr)]">
          {workflow.data ? <FindingsList items={items} view={view} onOpen={openItem} onView={(value) => {
            setView(value);
            const url = new URL(window.location.href);
            url.searchParams.set("work", value);
            window.history.replaceState(null, "", url);
          }} /> : workflow.isError ? <div role="alert" className="ledger-surface p-4"><p>{locale === "hi" ? "जाँच लोड नहीं हुई।" : "Review checks could not be loaded."}</p><button type="button" className="ledger-link" onClick={() => void workflow.refetch()}>{t(locale, "ops.common.retry")}</button></div> : <LoadingMessage message={t(locale, "ops.review.loading")} />}
        <OpsChecklist
          rows={data.checklist.rows}
          applicationId={applicationId}
          counts={{
            found: data.checklist.found,
            missing: data.checklist.missing,
            not_checked: data.checklist.not_checked,
          }}
          onOpenPage={(page) => setWizard({ kind: "page", page })}
        />
      </div>

      <OpsWorkflowPanel applicationId={applicationId} draft={requestDraft} />
      </>}
    </div>
  </>);
}
