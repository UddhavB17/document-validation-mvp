import type { OpsReviewItem } from "@/lib/api";
import type { Locale } from "@/lib/i18n";

export type WorkCategory = "evidence" | "internal" | "documents";
export type WorkView = WorkCategory | "all" | "checklist";
export type CheckDecision = "checked" | "exception_confirmed" | "needs_help";

const labels = {
  all: ["All findings", "सभी निष्कर्ष"],
  evidence: ["Document checks", "दस्तावेज़ की जाँच"],
  internal: ["Internal questions", "आंतरिक प्रश्न"],
  documents: ["Documents to request", "माँगने वाले दस्तावेज़"],
  checklist: ["Checklist", "चेकलिस्ट"],
  checked: ["Checked", "जाँचा गया"],
  exception_confirmed: ["Exception confirmed", "समस्या की पुष्टि हुई"],
  needs_help: ["Needs help", "सहायता चाहिए"],
} as const;

export function workLabel(value: keyof typeof labels, locale: Locale) {
  return labels[value][locale === "hi" ? 1 : 0];
}

export function workView(value: string | null): WorkView {
  return value === "internal" || value === "documents" || value === "evidence" || value === "checklist"
    ? value
    : "all";
}

export function belongsToView(item: OpsReviewItem, view: WorkView) {
  if (view === "checklist") {
    return item.kind === "checklist" && (item.presence !== "FOUND" || Boolean(item.status));
  }
  return item.kind === "finding" && (view === "all" || (item.category ?? "evidence") === view);
}

export function isOpenCheck(item: OpsReviewItem) {
  return item.status !== "checked" && item.status !== "exception_confirmed";
}

export function itemTitle(item: OpsReviewItem, locale: Locale) {
  if (typeof item.title === "string") return item.title;
  if (item.title && typeof item.title === "object") {
    const title = item.title as Record<string, unknown>;
    for (const key of [locale, "en", "hi"]) {
      if (typeof title[key] === "string" && title[key]) return title[key];
    }
  }
  return locale === "hi" ? "समीक्षा" : "Review check";
}
