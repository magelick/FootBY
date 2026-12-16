import { expect, test } from "vitest";
import {
  categoryKey,
  comparableSeries,
  finite,
  type Assessment,
  type MethodVersion,
} from "../src/features/assessments-model";
const versions = [
  {
    id: "v1",
    label: "1",
    protocols: [
      { id: 1, category: "Technique", unit: "%", criterion_name: "Passing" },
    ],
  },
  {
    id: "v2",
    label: "2",
    protocols: [
      { id: 2, category: "technical", unit: "%", criterion_name: "Passing" },
    ],
  },
] as MethodVersion[];
function record(
  id: string,
  version: string,
  protocol: number,
  value: number | null,
  status: "draft" | "published" = "published",
  current = true,
): Assessment {
  return {
    id,
    version,
    version_label: version,
    author_name: "Synthetic Coach",
    tested_on: `2026-06-${id === "missing" ? "15" : "14"}`,
    created_at: "2026-06-14",
    status,
    is_current: current,
    metrics: [
      {
        protocol,
        status: value === null ? "not_measured" : "measured",
        result: value,
        unit: "%",
      },
    ],
  } as Assessment;
}
test("current published graph excludes replaced and draft observations, preserves null gaps and distinct versions", () => {
  const corrected = record("corrected", "v1", 1, 90);
  const series = comparableSeries(
    [
      record("old", "v1", 1, 80, "published", false),
      record("draft", "v1", 1, 99, "draft"),
      corrected,
      corrected,
      record("missing", "v1", 1, null),
      record("other", "v2", 2, 40),
    ],
    versions,
  );
  expect(series).toHaveLength(2);
  expect(series[0].points.map((p) => p.value)).toEqual([90, null]);
  expect(series[1].points.map((p) => p.value)).toEqual([40]);
  expect(series[0].key).not.toBe(series[1].key);
  expect(series[0].category).toBe("technical");
  expect(series.every((s) => s.comparable)).toBe(true);
});
test("unknown version or changed unit is not plotted as comparable and missing values never become zero", () => {
  const changed = record("changed", "v1", 1, 0);
  changed.metrics[0].unit = "m";
  const unknown = record("unknown", "missing-version", 1, 42);
  const series = comparableSeries([changed, unknown], versions);
  expect(series.every((s) => !s.comparable)).toBe(true);
  expect(series[0].points[0].value).toBe(0);
  for (const v of [null, undefined, "", NaN, Infinity, "invalid"])
    expect(finite(v)).toBeNull();
  expect(finite("80.000000")).toBe(80);
  expect(categoryKey("Командное взаимодействие")).toBe("teamwork");
});
