import { useEffect, useRef, useState } from "react";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, ApiError, type Role } from "../shared/api";
import { usePrivateData } from "../shared/queries";
import {
  Alert,
  Badge,
  Button,
  Confirm,
  DataList,
  Empty,
  ErrorState,
  Field,
  Input,
  Select,
  Skeleton,
} from "../shared/ui";
import type { PlayerCardData } from "./players";
import { age, today } from "../shared/dates";
import {
  categoryName,
  categoryKey,
  comparableSeries,
  finite,
  type Assessment,
  type MethodVersion,
  type Protocol,
  type Series,
} from "./assessments-model";
const schema = z.object({
  version: z.string().uuid("Выберите утверждённую методику"),
  tested_on: z
    .string()
    .regex(/^\d{4}-\d{2}-\d{2}$/, "Выберите дату")
    .refine((v) => v <= today(), "Дата не может быть в будущем"),
  comment: z.string().max(2000),
  correction_reason: z.string(),
  metrics: z.array(
    z.object({
      protocol: z.number(),
      status: z.enum(["measured", "not_measured"]),
      attempts: z.string(),
      successful: z.string(),
      value: z.string(),
      conditions: z.string().min(1).max(4000),
    }),
  ),
});
type Values = z.infer<typeof schema>;
const summaryError = (error: Error) =>
  error instanceof ApiError
    ? Object.values(error.fields).flat().join(" ") || error.message
    : error.message;
function metricDefault(p: Protocol, existing?: Assessment) {
  const m = existing?.metrics.find((x) => x.protocol === p.id);
  return {
    protocol: p.id,
    status: m?.status ?? ("not_measured" as const),
    attempts: m?.raw_values.attempts?.toString() ?? "",
    successful: m?.raw_values.successful?.toString() ?? "",
    value: m?.raw_values.value?.toString() ?? "",
    conditions: m?.conditions ?? p.conditions,
  };
}
function EntryForm({
  player,
  versions,
  existing,
  correction = false,
  onDenied,
  onDirty,
}: {
  player: PlayerCardData;
  versions: MethodVersion[];
  existing?: Assessment;
  correction?: boolean;
  onDenied: () => void;
  onDirty?: (value: boolean) => void;
}) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const lock = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const [category, setCategory] = useState("all");
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      version: existing?.version ?? "",
      tested_on: existing?.tested_on ?? today(),
      comment: existing?.comment ?? "",
      correction_reason: "",
      metrics: [],
    },
  });
  const isDirty = form.formState.isDirty;
  useEffect(() => onDirty?.(isDirty), [isDirty, onDirty]);
  const selected = form.watch("version");
  const tested = form.watch("tested_on");
  const measured = form.watch("metrics");
  const version = versions.find((v) => v.id === selected);
  const testAge = age(player.birth_date, tested);
  const protocols =
    version?.protocols.filter(
      (p) => testAge !== null && p.min_age <= testAge && p.max_age >= testAge,
    ) ?? [];
  const identity =
    selected + ":" + tested + ":" + protocols.map((p) => p.id).join(",");
  const last = useRef("");
  useEffect(() => {
    if (last.current === identity) return;
    last.current = identity;
    form.setValue(
      "metrics",
      protocols.map((p) =>
        metricDefault(p, existing?.version === selected ? existing : undefined),
      ),
    );
    setCategory("all");
  }, [identity, form, protocols, existing, selected]);
  const mutation = useMutation({
    mutationFn: (data: Values) => {
      const metrics = data.metrics.map((m) => {
        const p = protocols.find((p) => p.id === m.protocol)!;
        const raw_values: Record<string, number> = {};
        if (m.status === "measured") {
          const keys =
            p.formula === "percent"
              ? (["successful", "attempts"] as const)
              : (["value"] as const);
          for (const key of keys) {
            const value = finite(m[key]);
            if (m[key].trim() === "" || value === null)
              throw new Error(`Введите исходные значения: ${p.criterion_name}`);
            raw_values[key] = value;
          }
        }
        return {
          protocol: m.protocol,
          status: m.status,
          raw_values,
          conditions: m.conditions,
        };
      });
      const base = {
        team_id: player.team_id,
        version: data.version,
        tested_on: data.tested_on,
        metrics,
        comment: data.comment,
      };
      const path = existing
        ? `assessments/${existing.id}${correction ? "/correct" : ""}`
        : `players/${player.id}/assessments`;
      return api<Assessment>(path, {
        method: existing && !correction ? "PATCH" : "POST",
        body: JSON.stringify(
          existing && !correction
            ? { metrics, comment: data.comment }
            : correction
              ? { ...base, correction_reason: data.correction_reason }
              : base,
        ),
      });
    },
    onError: (error) => {
      if (error instanceof ApiError && [401, 403, 404].includes(error.status))
        onDenied();
    },
    onSettled: () => {
      lock.current = false;
    },
    onSuccess: (a) => {
      form.reset({
        version: a.version,
        tested_on: a.tested_on,
        comment: a.comment,
        correction_reason: a.correction_reason ?? "",
        metrics: protocols.map((p) => metricDefault(p, a)),
      });
      if (mounted.current)
        navigate(
          `/coach/teams/${player.team_id}/players/${player.id}/assessments/${a.id}`,
        );
      void qc.invalidateQueries({ queryKey: ["coach"] });
    },
  });
  const categories = [...new Set(protocols.map((p) => p.category))];
  const fixed = !!existing && !correction;
  return (
    <form
      className="card"
      noValidate
      onSubmit={form.handleSubmit((values) => {
        if (lock.current) return;
        if (correction && !values.correction_reason.trim()) {
          form.setError("correction_reason", {
            message: "Укажите причину исправления",
          });
          return;
        }
        lock.current = true;
        mutation.mutate(values);
      })}
    >
      <fieldset disabled={mutation.isPending}>
        <h2>
          {correction ? "Новая запись исправления" : "Ручной ввод результатов"}
        </h2>
        <Badge>Черновик</Badge>
        <div className="grid-two">
          <Field
            label="Методика и версия"
            error={form.formState.errors.version?.message}
          >
            <Select {...form.register("version")} disabled={fixed}>
              <option value="">Выберите методику</option>
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.methodology_name} · {v.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field
            label="Дата оценки"
            error={form.formState.errors.tested_on?.message}
          >
            <Input
              type="date"
              min={player.birth_date ?? undefined}
              max={today()}
              {...form.register("tested_on")}
              disabled={fixed}
            />
          </Field>
        </div>
        <p>
          {testAge === null
            ? "Нужна корректная дата рождения и тестирования"
            : `Возраст на дату теста: ${testAge}`}
          . Версия и дата сохранённого черновика фиксированы.
        </p>
        {!protocols.length && (
          <Alert>
            Для выбранной версии и возраста нет утверждённых протоколов. Ввод и
            сохранение недоступны.
          </Alert>
        )}
        <Field label="Категория критериев">
          <Select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="all">Все категории</option>
            {categories.map((c) => (
              <option key={c} value={c}>
                {categoryName(c)}
              </option>
            ))}
          </Select>
        </Field>
        {protocols.map((p, index) =>
          category !== "all" && category !== p.category ? null : (
            <fieldset className="protocol" key={p.id}>
              <legend>
                {p.criterion_name} · {categoryName(p.category)}
              </legend>
              <p>
                {p.min_age}–{p.max_age} лет · {p.unit} · периодичность{" "}
                {p.frequency_days} дн.
              </p>
              <Field label={`Измерение: ${p.criterion_name}`}>
                <Select {...form.register(`metrics.${index}.status`)}>
                  <option value="not_measured">Не измерено — Нет данных</option>
                  <option value="measured">Измерено</option>
                </Select>
              </Field>
              {measured[index]?.status === "measured" && (
                <div className="grid-two">
                  {p.formula === "percent" ? (
                    <>
                      <Field label={`Количество попыток: ${p.criterion_name}`}>
                        <Input
                          type="number"
                          step="1"
                          {...form.register(`metrics.${index}.attempts`)}
                        />
                      </Field>
                      <Field label={`Успешные попытки: ${p.criterion_name}`}>
                        <Input
                          type="number"
                          step="1"
                          {...form.register(`metrics.${index}.successful`)}
                        />
                      </Field>
                    </>
                  ) : p.formula === "observation" ? (
                    <Field label={`Наблюдение 1–5: ${p.criterion_name}`}>
                      <Select {...form.register(`metrics.${index}.value`)}>
                        <option value="">Выберите описание</option>
                        {Object.entries(p.anchors).map(([v, label]) => (
                          <option key={v} value={v}>
                            {v} · {label}
                          </option>
                        ))}
                      </Select>
                    </Field>
                  ) : (
                    <Field label={`Значение (${p.unit}): ${p.criterion_name}`}>
                      <Input
                        type="number"
                        step="any"
                        {...form.register(`metrics.${index}.value`)}
                      />
                    </Field>
                  )}
                </div>
              )}
              <Field
                label={`Условия: ${p.criterion_name}`}
                error={
                  form.formState.errors.metrics?.[index]?.conditions?.message
                }
              >
                <textarea
                  className="input"
                  {...form.register(`metrics.${index}.conditions`)}
                />
              </Field>
              {p.formula === "percent" &&
                measured[index]?.status === "measured" &&
                measured[index]?.successful.trim() !== "" &&
                finite(measured[index]?.successful) !== null &&
                Number.isInteger(Number(measured[index]?.successful)) &&
                Number.isInteger(Number(measured[index]?.attempts)) &&
                Number(measured[index]?.successful) >= 0 &&
                Number(measured[index]?.successful) <=
                  Number(measured[index]?.attempts) &&
                finite(measured[index]?.attempts)! > 0 && (
                  <p>
                    Предварительно:{" "}
                    {(
                      ((finite(measured[index]?.successful) ?? 0) /
                        Number(measured[index]?.attempts)) *
                      100
                    ).toFixed(2)}
                    %. Итог рассчитывает сервер.
                  </p>
                )}
            </fieldset>
          ),
        )}
        <Field
          label="Комментарий тренера"
          error={form.formState.errors.comment?.message}
        >
          <textarea className="input" {...form.register("comment")} />
        </Field>
        {correction && (
          <Field
            label="Причина исправления"
            error={form.formState.errors.correction_reason?.message}
          >
            <textarea
              className="input"
              {...form.register("correction_reason")}
            />
          </Field>
        )}
        <p>
          Неизмеренные показатели сохраняются как «Нет данных». Родитель видит
          только опубликованные оценки. Публикация доступна после проверки
          сохранённого сервером результата.
        </p>
        {mutation.error && <Alert>{summaryError(mutation.error)}</Alert>}
        <Button
          type="submit"
          disabled={mutation.isPending || !protocols.length}
        >
          {mutation.isPending
            ? "Сохранение…"
            : correction
              ? "Создать черновик исправления"
              : "Сохранить черновик"}
        </Button>
      </fieldset>
    </form>
  );
}
function Results({
  record,
  versions,
}: {
  record: Assessment;
  versions: MethodVersion[];
}) {
  const version = versions.find((v) => v.id === record.version);
  return (
    <>
      <p>
        {record.tested_on} · {record.author_name} · {record.methodology_name}{" "}
        {record.version_label}
      </p>
      <p>{record.comment || "Без комментария"}</p>
      <div className="grid-two">
        {[
          ...new Set([
            "technical",
            "physical",
            "tactical",
            "teamwork",
            ...record.metrics.map((m) => {
              const p = version?.protocols.find((p) => p.id === m.protocol);
              return p ? categoryKey(p.category) : "Неизвестный протокол";
            }),
          ]),
        ].map((category) => {
          const metrics = record.metrics.filter((m) => {
            const p = version?.protocols.find((p) => p.id === m.protocol);
            return (
              (p ? categoryKey(p.category) : "Неизвестный протокол") ===
              category
            );
          });
          return (
            <section className="card" key={category}>
              <h3>{categoryName(category)}</h3>
              {metrics.length ? (
                <DataList
                  items={metrics.map((m) => ({
                    id: String(m.protocol),
                    label: (
                      <>
                        {version?.protocols.find((p) => p.id === m.protocol)
                          ?.criterion_name ?? "Неизвестный критерий"}
                        :{" "}
                        <strong>
                          {m.status === "measured"
                            ? (finite(m.result) ?? "Нет данных")
                            : "Нет данных"}
                        </strong>{" "}
                        {m.status === "measured" ? m.unit : ""}
                        <p>{m.conditions}</p>
                      </>
                    ),
                  }))}
                />
              ) : (
                <p>Нет данных</p>
              )}
            </section>
          );
        })}
      </div>
      {!version && (
        <Alert>
          Описание версии недоступно. Неизвестные протоколы не объединяются в
          график.
        </Alert>
      )}
    </>
  );
}
function ProgressChart({ series }: { series: Series }) {
  const hasValues = series.points.some((p) => p.value !== null);
  return (
    <section className="card">
      <h3>
        {series.protocol?.criterion_name ?? "Неизвестный протокол"} ·{" "}
        {series.version?.label ?? "Неизвестная версия"}
      </h3>
      <p>
        {categoryName(series.category)} · {series.unit} ·{" "}
        {series.protocol
          ? `${series.protocol.min_age}–${series.protocol.max_age} лет`
          : ""}
      </p>
      {!series.comparable ? (
        <Alert>
          Сопоставимость версии, протокола или единиц не подтверждена. Линия не
          строится.
        </Alert>
      ) : hasValues ? (
        <figure
          aria-label={`График: ${series.protocol?.criterion_name} · ${series.version?.label}`}
        >
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={series.points}>
              <XAxis dataKey="date" />
              <YAxis
                domain={[
                  finite(series.protocol?.minimum) ?? "auto",
                  finite(series.protocol?.maximum) ?? "auto",
                ]}
                allowDecimals={series.protocol?.formula !== "observation"}
              />
              <Tooltip
                formatter={(v) => [
                  `${v ?? "Нет данных"} ${series.unit}`,
                  "Результат",
                ]}
              />
              <Line
                dataKey="value"
                connectNulls={false}
                stroke="#535bc0"
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </figure>
      ) : (
        <Empty>Нет измеренных результатов</Empty>
      )}
      <div
        className="table-scroll"
        role="region"
        aria-label="Таблица результатов"
        tabIndex={0}
      >
        <table>
          <caption>
            Сопоставимая серия: {series.protocol?.criterion_name ?? "Протокол"}{" "}
            · {series.version?.label}
          </caption>
          <thead>
            <tr>
              <th>Дата</th>
              <th>Автор</th>
              <th>Версия</th>
              <th>Результат</th>
            </tr>
          </thead>
          <tbody>
            {series.points.map((point) => (
              <tr key={point.id}>
                <td>{point.date}</td>
                <td>{point.author}</td>
                <td>{point.version}</td>
                <td>
                  {point.value === null
                    ? "Нет данных"
                    : `${point.value} ${series.unit}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
export function AssessmentHistory({
  role,
  teamId,
  playerId,
}: {
  role: Role;
  teamId: string;
  playerId: string;
}) {
  const [period, setPeriod] = useState({ from: "", to: "", version: "" });
  const [draft, setDraft] = useState(period);
  const versions = usePrivateData<MethodVersion[]>(
    role,
    "methodologies",
    true,
    true,
  );
  const suffix = new URLSearchParams(
    Object.fromEntries(
      Object.entries({ team_id: teamId, ...period }).filter(([, v]) => v),
    ),
  ).toString();
  const prefix = role === "parent" ? "parent/players" : "players";
  const history = usePrivateData<Assessment[]>(
    role,
    `${prefix}/${playerId}/assessments?${suffix}`,
    true,
    true,
  );
  const progress = usePrivateData<Assessment[]>(
    role,
    `${prefix}/${playerId}/progress?${suffix}`,
    true,
    true,
  );
  const base =
    role === "coach"
      ? `/coach/teams/${teamId}/players/${playerId}`
      : `/parent/children/${playerId}`;
  return (
    <>
      <section className="card">
        <h2>История оценивания</h2>
        {role === "coach" && (
          <Link className="button primary" to={`${base}/assessments/new`}>
            Новое оценивание
          </Link>
        )}
        <form
          className="filters"
          onSubmit={(e) => {
            e.preventDefault();
            if (!draft.from || !draft.to || draft.from <= draft.to)
              setPeriod(draft);
          }}
        >
          <Field label="Период с">
            <Input
              type="date"
              value={draft.from}
              onChange={(e) => setDraft({ ...draft, from: e.target.value })}
            />
          </Field>
          <Field label="Период по">
            <Input
              type="date"
              value={draft.to}
              onChange={(e) => setDraft({ ...draft, to: e.target.value })}
            />
          </Field>
          <Field label="Версия для истории">
            <Select
              value={draft.version}
              onChange={(e) => setDraft({ ...draft, version: e.target.value })}
            >
              <option value="">Все версии раздельно</option>
              {versions.data?.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.methodology_name} · {v.label}
                </option>
              ))}
            </Select>
          </Field>
          <Button type="submit">Применить период</Button>
        </form>
        {draft.from && draft.to && draft.from > draft.to && (
          <Alert>Начало периода должно быть раньше окончания.</Alert>
        )}
        {history.isPending ? (
          <Skeleton />
        ) : history.error ? (
          <ErrorState
            error={history.error}
            retry={() => void history.refetch()}
          />
        ) : (
          <DataList
            items={(history.data ?? [])
              .filter((a) => role === "coach" || a.status === "published")
              .map((a) => ({
                id: a.id,
                label: (
                  <>
                    {a.tested_on} · {a.author_name} · {a.methodology_name}{" "}
                    {a.version_label}
                    <p>
                      {a.status === "draft"
                        ? "Черновик"
                        : a.is_current
                          ? "Опубликована, действующая"
                          : "Опубликована, заменена исправлением"}
                    </p>
                  </>
                ),
                action: (
                  <Link
                    to={
                      role === "coach"
                        ? `${base}/assessments/${a.id}`
                        : `${base}/assessments/${a.id}?team_id=${teamId}`
                    }
                  >
                    Открыть оценку
                  </Link>
                ),
              }))}
          />
        )}
      </section>
      <h2>Динамика результатов</h2>
      <p>
        Разные версии, возрастные протоколы и единицы отображаются отдельно.
        Пропуски не заменяются нулём и не соединяются линией.
      </p>
      {versions.error || progress.error ? (
        <ErrorState
          error={versions.error ?? progress.error!}
          retry={() => {
            void versions.refetch();
            void progress.refetch();
          }}
        />
      ) : versions.isPending || progress.isPending ? (
        <Skeleton />
      ) : comparableSeries(progress.data ?? [], versions.data ?? []).length ? (
        <div className="grid-two">
          {comparableSeries(progress.data ?? [], versions.data ?? []).map(
            (s) => (
              <ProgressChart key={s.key} series={s} />
            ),
          )}
        </div>
      ) : (
        <Empty>Нет опубликованных измерений за период</Empty>
      )}
    </>
  );
}
export function AssessmentPage({
  mode = "detail",
  role = "coach",
}: {
  mode?: "new" | "detail" | "correct";
  role?: Role;
}) {
  const { teamId: routeTeam, playerId, assessmentId } = useParams();
  const [search] = useSearchParams();
  const teamId = routeTeam ?? search.get("team_id") ?? "";
  const qc = useQueryClient();
  const [denied, setDenied] = useState(false);
  const [publish, setPublish] = useState(false);
  const [dirty, setDirty] = useState(false);
  const lock = useRef(false);
  const isCoach = role === "coach";
  const player = usePrivateData<PlayerCardData>(
    role,
    `teams/${teamId}/players/${playerId}`,
    isCoach,
  );
  const versions = usePrivateData<MethodVersion[]>(
    role,
    "methodologies",
    true,
    true,
  );
  const record = usePrivateData<Assessment>(
    role,
    `${isCoach ? "assessments" : "parent/assessments"}/${assessmentId}`,
    mode !== "new",
  );
  const deny = () => {
    setDenied(true);
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
    void qc.invalidateQueries({ queryKey: ["session"] });
  };
  const publishing = useMutation({
    mutationFn: () =>
      api<Assessment>(`assessments/${assessmentId}/publish`, {
        method: "POST",
      }),
    onSuccess: async () => {
      setPublish(false);
      await qc.invalidateQueries({ queryKey: [role] });
    },
    onError: (e) => {
      if (e instanceof ApiError && [401, 403, 404].includes(e.status)) deny();
    },
    onSettled: () => {
      lock.current = false;
    },
  });
  if (denied)
    return (
      <Alert>
        Доступ недоступен или отозван. Введённые результаты очищены.
      </Alert>
    );
  const error =
    versions.error ??
    (isCoach ? player.error : null) ??
    (mode !== "new" ? record.error : null);
  if (error)
    return (
      <ErrorState
        error={error}
        retry={() => {
          void versions.refetch();
          if (isCoach) void player.refetch();
          if (mode !== "new") void record.refetch();
        }}
      />
    );
  if (
    versions.isPending ||
    (isCoach && player.isPending) ||
    (mode !== "new" && record.isPending)
  )
    return <Skeleton />;
  if (
    mode !== "new" &&
    record.data &&
    (record.data.player_id !== playerId || record.data.team_id !== teamId)
  )
    return <Alert>Оценка относится к другому контексту.</Alert>;
  if (isCoach && (!player.data || !player.data.can_assess))
    return (
      <Alert>
        Для оценивания требуется действующее основание и право в выбранной
        команде.
      </Alert>
    );
  const a = record.data;
  if (mode === "correct" && a && (a.status !== "published" || !a.is_current))
    return (
      <Alert>
        Исправление доступно только для действующей опубликованной оценки.
      </Alert>
    );
  const base = `/coach/teams/${teamId}/players/${playerId}`;
  return (
    <>
      <Link
        to={
          isCoach
            ? base
            : `/parent/children/${playerId}/assessments?team_id=${teamId}`
        }
      >
        ← {isCoach ? "Карточка футболиста" : "История оценивания"}
      </Link>
      <h1>
        {mode === "new"
          ? "Новое оценивание"
          : mode === "correct"
            ? "Исправление оценки"
            : "Оценивание"}
      </h1>
      {isCoach && (
        <p>
          {player.data?.first_name} {player.data?.last_name} ·{" "}
          {player.data?.team_name}
        </p>
      )}
      {isCoach &&
      (mode === "new" || mode === "correct" || a?.status === "draft") ? (
        !versions.data?.length ? (
          <Alert>
            Нет утверждённых методик. Оценивание недоступно до утверждения
            ответственным специалистом.
          </Alert>
        ) : (
          <>
            {a && <Results record={a} versions={versions.data ?? []} />}
            <EntryForm
              key={`${mode}:${assessmentId ?? "new"}`}
              player={player.data!}
              versions={versions.data ?? []}
              existing={a}
              correction={mode === "correct"}
              onDenied={deny}
              onDirty={setDirty}
            />
            {a?.status === "draft" && mode === "detail" && (
              <section className="card">
                <h2>Проверка и публикация</h2>
                <p>
                  Выше показаны сохранённые сервером результаты. После
                  публикации запись неизменяема; исправление создаёт новую
                  запись.
                </p>
                {dirty && (
                  <Alert>
                    Сохраните изменения черновика перед публикацией.
                  </Alert>
                )}
                <Button disabled={dirty} onClick={() => setPublish(true)}>
                  Опубликовать
                </Button>
                {publishing.error && (
                  <Alert>{summaryError(publishing.error)}</Alert>
                )}
              </section>
            )}
          </>
        )
      ) : a ? (
        <>
          <Badge>
            {a.status === "published" ? "Опубликована" : "Черновик"}
          </Badge>
          <Results record={a} versions={versions.data ?? []} />
          {a.correction_reason && (
            <p>Причина исправления: {a.correction_reason}</p>
          )}
          {isCoach && a.status === "published" && a.is_current && (
            <Link
              className="button outline"
              to={`${base}/assessments/${a.id}/correct`}
            >
              Исправить
            </Link>
          )}
        </>
      ) : null}
      <Confirm
        open={publish}
        onClose={() => {
          if (!publishing.isPending) setPublish(false);
        }}
        title="Опубликовать оценку"
        pending={publishing.isPending}
        onConfirm={() => {
          if (!lock.current && !dirty) {
            lock.current = true;
            publishing.mutate();
          }
        }}
      >
        <p>
          Опубликовать сохранённые результаты? Их увидят представители с
          действующим доступом. Неизмеренные показатели останутся без данных.
        </p>
        {publishing.error && (
          <>
            <Alert>{summaryError(publishing.error)}</Alert>
            <Button
              variant="outline"
              disabled={publishing.isPending}
              onClick={() => {
                setPublish(false);
                void qc.invalidateQueries({ queryKey: [role] });
              }}
            >
              Обновить сохранённую оценку
            </Button>
          </>
        )}
      </Confirm>
    </>
  );
}
export function ParentAssessmentHistory() {
  const { playerId } = useParams();
  const [search] = useSearchParams();
  const teamId = search.get("team_id");
  return teamId && playerId ? (
    <>
      <h1>Опубликованные оценки</h1>
      <AssessmentHistory role="parent" teamId={teamId} playerId={playerId} />
    </>
  ) : (
    <Alert>Откройте историю из разрешённой карточки ребёнка.</Alert>
  );
}

export function CoachAssessmentHistory() {
  const { teamId, playerId } = useParams();
  const player = usePrivateData<PlayerCardData>(
    "coach",
    `teams/${teamId}/players/${playerId}`,
  );
  if (player.isPending) return <Skeleton />;
  if (player.error)
    return (
      <ErrorState error={player.error} retry={() => void player.refetch()} />
    );
  if (!player.data?.can_assess)
    return <Alert>Нет действующего основания для оценивания.</Alert>;
  return (
    <>
      <Link to={`/coach/teams/${teamId}/players/${playerId}`}>
        ← Карточка футболиста
      </Link>
      <h1>
        История оценивания · {player.data.first_name} {player.data.last_name}
      </h1>
      <AssessmentHistory role="coach" teamId={teamId!} playerId={playerId!} />
    </>
  );
}

export function AssessmentOverview({
  player,
  role = "coach",
}: {
  player: { id: string; team_id: string; can_assess: boolean };
  role?: Role;
}) {
  const prefix = role === "coach" ? "players" : "parent/players";
  const records = usePrivateData<Assessment[]>(
    role,
    `${prefix}/${player.id}/progress?team_id=${player.team_id}`,
    player.can_assess,
    true,
  );
  const versions = usePrivateData<MethodVersion[]>(
    role,
    "methodologies",
    player.can_assess,
    true,
  );
  const base =
    role === "coach"
      ? `/coach/teams/${player.team_id}/players/${player.id}`
      : `/parent/children/${player.id}`;
  return (
    <section className="card">
      <h2>Оценивание</h2>
      {!player.can_assess ? (
        <p>Нет действующего основания или разрешения для оценивания.</p>
      ) : records.error || versions.error ? (
        <ErrorState
          error={records.error ?? versions.error!}
          retry={() => {
            void records.refetch();
            void versions.refetch();
          }}
        />
      ) : records.isPending || versions.isPending ? (
        <Skeleton />
      ) : records.data?.[0] ? (
        <Results record={records.data[0]} versions={versions.data ?? []} />
      ) : (
        <Empty>Нет опубликованных оценок</Empty>
      )}
      {player.can_assess && (
        <div className="actions">
          <Link
            to={`${base}/assessments${role === "parent" ? `?team_id=${player.team_id}` : ""}`}
          >
            История и графики
          </Link>
          {role === "coach" && (
            <Link className="button primary" to={`${base}/assessments/new`}>
              Новое оценивание
            </Link>
          )}
        </div>
      )}
      <p>Профиль и история оценок изменяются отдельно.</p>
    </section>
  );
}
