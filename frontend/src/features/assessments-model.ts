export type Protocol = {
  id: number;
  criterion_code: string;
  criterion_name: string;
  category: string;
  age_category: number;
  min_age: number;
  max_age: number;
  formula: "percent" | "identity" | "observation";
  unit: string;
  conditions: string;
  frequency_days: number;
  minimum: string;
  maximum: string;
  required: boolean;
  anchors: Record<string, string>;
};
export type MethodVersion = {
  id: string;
  methodology: string;
  methodology_name: string;
  label: string;
  status: string;
  protocols: Protocol[];
};
export type Metric = {
  protocol: number;
  status: "measured" | "not_measured";
  raw_values: Record<string, number>;
  result: number | string | null;
  unit: string;
  conditions: string;
};
export type Assessment = {
  id: string;
  player_id: string;
  team_id: string;
  author: string;
  author_name: string;
  version: string;
  version_label: string;
  methodology_name: string;
  age_category: number;
  tested_on: string;
  status: "draft" | "published";
  comment: string;
  supersedes: string | null;
  correction_reason: string;
  chain_id: string;
  is_current: boolean;
  created_at: string;
  metrics: Metric[];
};
export function finite(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null;
  if (typeof value === "string" && !value.trim()) return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}
export function categoryKey(value: string): string {
  const key = value.trim().toLowerCase();
  return (
    {
      technique: "technical",
      technical: "technical",
      "техническая подготовка": "technical",
      physical: "physical",
      "физическая подготовка": "physical",
      tactics: "tactical",
      tactical: "tactical",
      "тактическая подготовка": "tactical",
      team: "teamwork",
      teamwork: "teamwork",
      "командное взаимодействие": "teamwork",
    }[key] ?? value
  );
}
export const categoryName = (value: string) =>
  ({
    technical: "Техническая подготовка",
    physical: "Физическая подготовка",
    tactical: "Тактическая подготовка",
    teamwork: "Командное взаимодействие",
  })[categoryKey(value)] ?? value;
export type Series = {
  key: string;
  protocol: Protocol | undefined;
  version: MethodVersion | undefined;
  category: string;
  unit: string;
  comparable: boolean;
  points: {
    id: string;
    date: string;
    author: string;
    version: string;
    value: number | null;
  }[];
};
export function comparableSeries(
  records: Assessment[],
  versions: MethodVersion[],
): Series[] {
  const current = [
    ...new Map(records.map((record) => [record.id, record])).values(),
  ].filter((a) => a.status === "published" && a.is_current);
  const groups = new Map<string, Series>();
  for (const a of current)
    for (const m of a.metrics) {
      const key = `${a.version}:${m.protocol}:${m.unit}`;
      if (groups.has(key)) continue;
      const version = versions.find((v) => v.id === a.version);
      const protocol = version?.protocols.find((p) => p.id === m.protocol);
      groups.set(key, {
        key,
        version,
        protocol,
        category: protocol
          ? categoryKey(protocol.category)
          : "Неизвестный протокол",
        unit: m.unit,
        comparable: !!version && !!protocol && protocol.unit === m.unit,
        points: current
          .filter((r) => r.version === a.version)
          .sort(
            (a, b) =>
              a.tested_on.localeCompare(b.tested_on) ||
              a.created_at.localeCompare(b.created_at),
          )
          .map((r) => {
            const metric = r.metrics.find(
              (x) => x.protocol === m.protocol && x.unit === m.unit,
            );
            return {
              id: r.id,
              date: r.tested_on,
              author: r.author_name,
              version: r.version_label,
              value:
                metric?.status === "measured" ? finite(metric.result) : null,
            };
          }),
      });
    }
  return [...groups.values()];
}
