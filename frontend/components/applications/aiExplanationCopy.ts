import type { ApplicationReview } from "@/lib/api";
import { reviewerOverallSummaryText } from "@/lib/llmSummaryParse";

export function buildAiExplanationBlock({ application }: Pick<ApplicationReview, "application">) {
  const english = application.ops_summary_en?.trim();
  if (english && !english.startsWith("AI exception review unavailable.")) {
    return { body: english, lang: "en", legacy: false } as const;
  }
  const legacy = reviewerOverallSummaryText(application.llm_summary);
  if (english) {
    const body = legacy ? `${english}\n\nSaved validation summary\n${legacy}` : english;
    return { body, lang: "en", legacy: false } as const;
  }
  if (legacy) return { body: legacy, lang: "en", legacy: true } as const;
  const hindi = application.ops_summary_hi?.trim();
  return hindi ? { body: hindi, lang: "hi", legacy: false } as const : null;
}
