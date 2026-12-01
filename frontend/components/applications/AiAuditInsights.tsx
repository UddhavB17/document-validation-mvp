import { useState } from "react";

import { ReviewNarrative } from "@/components/ReviewNarrative";
import { Anomaly, ApplicationReview } from "@/lib/api";
import { buildAiExplanationBlock } from "@/components/applications/aiExplanationCopy";
import { getSeverityBadgeColor } from "@/components/applications/reviewUtils";
import {
  parseLlmSummary,
  reviewerSummaryText,
} from "@/lib/llmSummaryParse";

export function getAiExplanation(
  data: ApplicationReview,
  anomaly?: Anomaly,
  pageNumber?: number,
): string | null {
  return reviewerSummaryText(data.application.llm_summary, {
    pageNumber,
    ruleId: anomaly?.rule_id ?? null,
  });
}

export function AiExplanationDisclosure({
  data,
}: {
  data: ApplicationReview;
}) {
  const block = buildAiExplanationBlock(data);
  if (!block) return null;

  return (
    <details className="rounded-xl border border-violet-200 bg-violet-50/40">
      <summary className="cursor-pointer px-4 py-3 text-sm font-bold text-violet-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet-700">
        File review summary
      </summary>
      <div lang={block.lang} className="border-t border-violet-200 px-4 py-3 text-sm leading-relaxed text-violet-950">
        <ReviewNarrative text={block.body} />
      </div>
    </details>
  );
}

export function AiAuditInsights({
  data,
  onSelectEvidence,
}: {
  data: ApplicationReview;
  onSelectEvidence?: (anomaly: Anomaly, pageNumber: number | null) => void;
}) {
  const [visibleNotes, setVisibleNotes] = useState(3);
  const block = buildAiExplanationBlock(data);
  if (!block) return null;

  const parsed = parseLlmSummary(data.application.llm_summary);

  const pageSummaries = parsed?.page_summaries?.slice(0, visibleNotes) ?? [];
  const remainingPageSummaries = Math.max(0, (parsed?.page_summaries?.length ?? 0) - pageSummaries.length);

  return (
    <section aria-labelledby="ai-audit-insights-heading" className="rounded-2xl border border-violet-200 bg-violet-50/30">
        <h3 id="ai-audit-insights-heading" className="px-5 py-3 text-base font-bold text-slate-900">File review summary</h3>

        <div className="space-y-4 border-t border-violet-200 px-5 py-4 text-sm leading-relaxed text-slate-700">
          <div lang={block.lang}><ReviewNarrative text={block.body} moreLabel="Read full summary" /></div>
          {block.legacy && parsed?.final_recommendation ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs">Saved recommendation</span>
              <span
                className={`rounded border px-2 py-1 text-[10px] font-bold uppercase ${getSeverityBadgeColor(parsed.final_recommendation)}`}
              >
                {parsed.final_recommendation}
              </span>
            </div>
          ) : null}
          {pageSummaries.length > 0 ? (
            <div className="space-y-2">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Page notes</div>
              {pageSummaries.map((item, index) => {
                const pageNumber = typeof item.page_number === "number" ? item.page_number : undefined;
                const anomaly: Anomaly = {
                  page_number: pageNumber,
                  document_type: item.document_type,
                  rule_id: item.rule_id ?? "AI_PAGE_REVIEW",
                  severity: "INFO",
                  reason: item.problem_description ?? item.summary_points?.[0] ?? "AI page note",
                };
                return (
                  <div
                    key={`${item.rule_id ?? "page"}-${item.page_number ?? "unknown"}-${index}`}
                    className="rounded-lg border border-violet-100 bg-white/70 p-3"
                  >
                    <div className="flex items-center justify-between gap-3 font-semibold text-slate-800">
                      <span>
                        {pageNumber ? `Page ${pageNumber}` : "General note"}
                        {item.document_type ? ` · ${item.document_type}` : ""}
                      </span>
                      {pageNumber && onSelectEvidence ? (
                        <button
                          type="button"
                          onClick={() => onSelectEvidence(anomaly, pageNumber)}
                          className="rounded-md border border-violet-200 bg-white px-2 py-1 text-[10px] font-bold text-violet-800 hover:bg-violet-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet-700"
                        >
                          Review page
                        </button>
                      ) : null}
                    </div>
                    {item.problem_description ? <p className="mt-1 text-xs">{item.problem_description}</p> : null}
                    {item.summary_points?.length ? (
                      <p className="mt-1 text-xs">{item.summary_points.join(" ")}</p>
                    ) : null}
                  </div>
                );
              })}
              {remainingPageSummaries > 0 ? (
                <button type="button" className="ledger-link text-sm" onClick={() => setVisibleNotes(visibleNotes + 10)}>
                  Show more page notes ({remainingPageSummaries} remaining)
                </button>
              ) : null}
            </div>
          ) : null}
        </div>
    </section>
  );
}
