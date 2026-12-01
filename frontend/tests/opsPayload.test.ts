import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";

import { anomalySchema, fetchOpsTATWorklist, opsApplicationSchema } from "../lib/api";

const fixturesDir = join(process.cwd(), "tests", "fixtures");

test("queue requests preserve paging and literal search text and return remaining work by action", async (context) => {
  const counts = { evidence: 2, internal: 3, documents: 1 };
  const row = {
    application_id: 12, status: "needs_review", workflow_state: "ready",
    findings_count: 75, remaining_counts: counts, owner_user_id: null, next_action: "Claim and review",
  };
  const request = context.mock.method(globalThis, "fetch", async (url: string) => {
    const params = new URL(url).searchParams;
    assert.equal(params.get("offset"), "10");
    assert.equal(params.get("limit"), "10");
    assert.equal(params.get("search"), "A & B/01");
    assert.equal(params.get("validation_status"), "needs_review");
    assert.equal(params.get("view"), "mine");
    return Response.json({ applications: [row], total: 11, limit: 10, offset: 10, view: "mine" });
  });
  const result = await fetchOpsTATWorklist("mine", 10, 10, "A & B/01", "needs_review");
  assert.equal(request.mock.callCount(), 1);
  assert.deepEqual(result.applications[0]?.remaining_counts, counts);
});

test("ops payload schema parses the section-5 fixture", () => {
  const raw = JSON.parse(readFileSync(join(fixturesDir, "ops-application.json"), "utf-8")) as unknown;
  const parsed = opsApplicationSchema.parse(raw);
  assert.equal(parsed.application_id, 12);
  assert.equal(parsed.status, "needs_review");
  assert.ok(parsed.top_findings.length > 0);
  assert.equal(parsed.summary.en.length > 0, true);
  assert.equal(parsed.summary.hi.length > 0, true);
  assert.equal(parsed.pages_to_verify[0]?.page, 7);
  assert.equal(parsed.checklist.total, 4);
});

test("ops payload schema accepts a null evidence box", () => {
  const raw = JSON.parse(readFileSync(join(fixturesDir, "ops-application.json"), "utf-8")) as unknown as {
    top_findings: Array<{ evidence: { bbox: unknown } }>;
  };
  assert.equal(raw.top_findings[2]?.evidence.bbox, null);
  const parsed = opsApplicationSchema.parse(raw);
  assert.equal(parsed.top_findings[2]?.evidence?.bbox, null);
});

test("ops payload rejects technical internals", () => {
  const raw = JSON.parse(readFileSync(join(fixturesDir, "ops-application.json"), "utf-8")) as unknown;
  const parsed = opsApplicationSchema.parse(raw);
  for (const finding of parsed.top_findings) {
    assert.ok(!("rule_id" in finding));
  }
  assert.ok(!("ocr_text" in parsed));
});

test("anomaly schema parses the backend anomalies fixture including evidence boxes", () => {
  const raw = JSON.parse(readFileSync(join(fixturesDir, "anomalies.json"), "utf-8")) as unknown;
  const parsed = raw as Array<Record<string, unknown>>;
  assert.ok(parsed.length > 0);
  for (const item of parsed) {
    anomalySchema.parse(item);
  }
});
