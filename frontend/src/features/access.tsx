import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, type Role, type User } from "../shared/api";
import { usePrivateData } from "../shared/queries";
import {
  Alert,
  Badge,
  Button,
  DataList,
  Dialog,
  ErrorState,
  Field,
  Input,
  Select,
  Skeleton,
} from "../shared/ui";
import { ApiForm } from "./auth";
import { PrivatePhoto } from "./players";
import { age } from "../shared/dates";
import { qrcodegen } from "../vendor/qrcodegen";
export type Grant = {
  id: string;
  team_id: string;
  player_id: string;
  scope: string[];
  effective_scope: string[];
  parent_name: string;
  child_name: string;
  status: string;
  reason: string;
  granted_at: string;
  revoked_at: string | null;
};
type Evidence = {
  id: string;
  team_id: string;
  player_id: string;
  parent_name: string;
  contact: string;
  child_name: string;
  team_name: string;
  scope: string[];
  expires_at: string;
};
type Request = {
  id: string;
  parent: string;
  target_coach: string;
  parent_name: string;
  coach_name: string;
  message: string;
  status: string;
  decision_reason: string;
  retry_at: string | null;
  expires_at: string;
};
type Invitation = {
  id: string;
  target_email: string;
  team_id: string;
  player_id: string;
  status: string;
  expires_at: string;
};
const statuses: Record<string, string> = {
  pending: "Ожидает решения",
  approved: "Одобрено",
  rejected: "Отклонено",
  cancelled: "Отменено",
  expired: "Срок истёк",
  active: "Активен",
  revoked: "Отозван",
  inactive: "Недоступен",
};
const purposes: Record<string, string> = {
  profile: "Личные и спортивные данные",
  assessments: "Опубликованные оценки",
  media: "Приватное фото",
};
const reasons: Record<string, string> = {
  authority_unconfirmed: "Полномочия не подтверждены",
  context_unavailable: "Контекст команды недоступен",
  contact_operator: "Обратитесь к ответственному за проверку",
};
export const date = (value: string) =>
  new Date(value).toLocaleString("ru-RU", { timeZone: "Europe/Minsk" });
function scopes(values: string[]) {
  return values.map((x) => purposes[x] ?? x).join(" · ");
}
function EvidenceSelect({
  rows,
  value,
  onChange,
}: {
  rows: Evidence[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <>
      <Alert>
        Это записи проверки оператора. Выбор не создаёт полномочий, согласия или
        основания обработки.
      </Alert>
      <Field label="Проверенный представитель и ребёнок">
        <Select value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">Выберите проверенную запись</option>
          {rows.map((e) => (
            <option key={e.id} value={e.id}>
              {e.child_name} · {e.team_name} · {e.parent_name} · {e.contact}
            </option>
          ))}
        </Select>
      </Field>
      {rows
        .filter((e) => e.id === value)
        .map((e) => (
          <p key={e.id}>
            {scopes(e.scope)}. Проверка действует до {date(e.expires_at)}.
          </p>
        ))}
      {!rows.length && (
        <p>
          Действующих подтверждённых записей нет. Обратитесь к ответственному за
          проверку. Одобрение и приглашение недоступны.
        </p>
      )}
    </>
  );
}
function RequestDecision({
  item,
  refresh,
}: {
  item: Request;
  refresh: () => void;
}) {
  const [evidence, setEvidence] = useState("");
  const query = usePrivateData<Evidence[]>(
    "coach",
    `access-evidence?request_id=${item.id}`,
    item.status === "pending",
    true,
  );
  return (
    <section className="card">
      <h2>Запрос: {item.parent_name}</h2>
      <Badge>{statuses[item.status]}</Badge>
      <p>{item.message || "Без сообщения"}</p>
      <p>До {date(item.expires_at)}</p>
      {item.decision_reason && (
        <p>{reasons[item.decision_reason] ?? "Решение принято"}</p>
      )}
      {item.status === "pending" && (
        <>
          {query.error ? (
            <ErrorState
              error={query.error}
              retry={() => void query.refetch()}
            />
          ) : query.isPending ? (
            <Skeleton />
          ) : (
            <EvidenceSelect
              rows={query.data ?? []}
              value={evidence}
              onChange={setEvidence}
            />
          )}
          {query.data?.some((e) => e.id === evidence) && (
            <ApiForm
              fields={[]}
              path={`access-requests/${item.id}/approve`}
              extra={{ evidence_id: evidence }}
              confirmation="Предоставить доступ к выбранному ребёнку в пределах проверенной записи?"
              submit="Одобрить доступ"
              onSuccess={refresh}
            />
          )}
          <ApiForm
            path={`access-requests/${item.id}/reject`}
            fields={[
              {
                name: "reason",
                label: "Причина отказа",
                options: Object.entries(reasons).map(([value, label]) => ({
                  value,
                  label,
                })),
              },
            ]}
            submit="Отклонить запрос"
            confirmation="Отправить заявителю выбранную причину без сведений о других детях?"
            onSuccess={refresh}
          />
        </>
      )}
    </section>
  );
}
export function AccessRequests({ role, user }: { role: Role; user: User }) {
  const qc = useQueryClient();
  const query = usePrivateData<Request[]>(role, "access-requests", true, true);
  const [search, setSearch] = useState("");
  const [term, setTerm] = useState("");
  const [selected, setSelected] = useState("");
  const coaches = usePrivateData<
    { id: string; first_name: string; last_name: string }[]
  >(
    role,
    `coach-search?q=${encodeURIComponent(term)}`,
    role === "parent",
    true,
  );
  const refresh = () => void qc.invalidateQueries({ queryKey: [role] });
  const own = (query.data ?? []).filter((r) =>
    role === "coach" ? r.target_coach === user.id : r.parent === user.id,
  );
  const blocked = (id: string) =>
    own.some(
      (r) =>
        r.target_coach === id &&
        (r.status === "pending" ||
          (r.retry_at && Date.parse(r.retry_at) > Date.now())),
    );
  return (
    <>
      <h1>{role === "coach" ? "Запросы родителей" : "Доступ к ребёнку"}</h1>
      {role === "parent" && (
        <section className="card">
          <h2>Найти тренера</h2>
          <p>
            Поиск только среди взрослых тренеров. Дети по имени или ID не
            ищутся.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setTerm(search);
              setSelected("");
            }}
          >
            <Field label="Имя или фамилия тренера">
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                maxLength={150}
              />
            </Field>
            <Button>Найти тренера</Button>
          </form>
          {coaches.error ? (
            <ErrorState
              error={coaches.error}
              retry={() => void coaches.refetch()}
            />
          ) : coaches.isPending ? (
            <Skeleton />
          ) : (
            <DataList
              items={(coaches.data ?? []).map((c) => ({
                id: c.id,
                label: `${c.first_name} ${c.last_name}`,
                action: (
                  <Button
                    variant="outline"
                    disabled={blocked(c.id)}
                    onClick={() => setSelected(c.id)}
                  >
                    Выбрать тренера
                  </Button>
                ),
              }))}
            />
          )}
          {selected && !blocked(selected) && (
            <>
              <p>
                В сообщении укажите только сведения, необходимые для связи.
                Документы и данные ребёнка передавайте по согласованному
                защищённому каналу проверки.
              </p>
              <ApiForm
                key={selected}
                path="access-requests"
                fields={[
                  {
                    name: "message",
                    label: "Сообщение тренеру",
                    required: false,
                    multiline: true,
                  },
                ]}
                extra={{ target_coach: selected }}
                submit="Отправить запрос"
                onSuccess={() => {
                  setSelected("");
                  refresh();
                }}
              />
            </>
          )}
        </section>
      )}
      {query.error ? (
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      ) : query.isPending ? (
        <Skeleton />
      ) : !own.length ? (
        <p className="empty">Запросов пока нет.</p>
      ) : (
        own.map((r) =>
          role === "coach" ? (
            <RequestDecision key={r.id} item={r} refresh={refresh} />
          ) : (
            <section className="card" key={r.id}>
              <h2>{r.coach_name}</h2>
              <Badge>{statuses[r.status]}</Badge>
              <p>{r.message || "Без сообщения"}</p>
              <p>До {date(r.expires_at)}</p>
              {r.decision_reason && (
                <p>{reasons[r.decision_reason] ?? "Решение принято"}</p>
              )}
              {r.retry_at && <p>Повторный запрос после {date(r.retry_at)}</p>}
              {r.status === "pending" && (
                <ApiForm
                  path={`access-requests/${r.id}/cancel`}
                  fields={[]}
                  submit="Отменить запрос"
                  confirmation="Отменить ожидающий запрос?"
                  onSuccess={refresh}
                />
              )}
            </section>
          ),
        )
      )}
      {role === "parent" && (
        <>
          <Link to="/parent/children">Разрешённые дети</Link>
          <GrantHistory role="parent" path="me/parent-grants" />
        </>
      )}
    </>
  );
}
function Revoke({
  grant,
  role,
  onDone,
}: {
  grant: Grant;
  role: Role;
  onDone: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        {role === "parent" ? "Отказаться от просмотра" : "Отозвать доступ"}
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Прекратить доступ к карточке"
      >
        <Alert>
          Закроется просмотр по этой связи. Это отдельное действие: согласия и
          законно хранимая история не удаляются и не отзываются автоматически.
        </Alert>
        <ApiForm
          path={`parent-access/${grant.id}/revoke`}
          fields={[
            {
              name: "reason",
              label: "Причина прекращения доступа",
              multiline: true,
            },
          ]}
          submit="Подтвердить прекращение доступа"
          confirmation="Подтвердить прекращение доступа выбранного представителя?"
          onSuccess={() => {
            setOpen(false);
            onDone();
          }}
        />
      </Dialog>
    </>
  );
}
export function GrantHistory({ role, path }: { role: Role; path: string }) {
  const query = usePrivateData<Grant[]>(role, path, true, true);
  const qc = useQueryClient();
  return (
    <section className="card">
      <h2>Связи и история доступа</h2>
      {query.error ? (
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      ) : query.isPending ? (
        <Skeleton />
      ) : (
        <DataList
          items={(query.data ?? []).map((g) => ({
            id: g.id,
            label: (
              <>
                <strong>{g.parent_name}</strong>
                <p>{g.child_name}</p>
                <p>
                  {statuses[g.status]} · Выдан {date(g.granted_at)}
                </p>
                <p>Проверенный объём: {scopes(g.scope)}</p>
                {g.effective_scope.length > 0 && (
                  <p>Доступно сейчас: {scopes(g.effective_scope)}</p>
                )}
                {g.revoked_at && (
                  <p>
                    Отозван {date(g.revoked_at)}. Причина: {g.reason}
                  </p>
                )}
              </>
            ),
            action: !g.revoked_at ? (
              <Revoke
                grant={g}
                role={role}
                onDone={() => {
                  void qc.resetQueries({
                    predicate: (q) => q.queryKey[0] !== "session",
                  });
                }}
              />
            ) : undefined,
          }))}
        />
      )}
    </section>
  );
}
export function InvitationQr({ url }: { url: string }) {
  const qr = qrcodegen.QrCode.encodeSegments(
    qrcodegen.QrSegment.makeSegments(url),
    qrcodegen.QrCode.Ecc.MEDIUM,
    1,
    20,
    -1,
    false,
  );
  let path = "";
  for (let y = 0; y < qr.size; y++)
    for (let x = 0; x < qr.size; x++)
      if (qr.getModule(x, y)) path += `M${x + 4},${y + 4}h1v1h-1z`;
  return (
    <svg
      className="invitation-qr"
      data-size={qr.size}
      role="img"
      aria-label="QR одноразового приглашения"
      viewBox={`0 0 ${qr.size + 8} ${qr.size + 8}`}
      shapeRendering="crispEdges"
    >
      <rect width="100%" height="100%" fill="white" />
      <path d={path} fill="black" />
    </svg>
  );
}
function IssueInvitation({
  rows,
  refresh,
}: {
  rows: Evidence[];
  refresh: () => void;
}) {
  const [chosen, setChosen] = useState("");
  const [secret, setSecret] = useState<{
    id: string;
    url: string;
    expires: string;
  } | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const lock = useRef(false);
  const alive = useRef(true);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => {
    alive.current = true;
    const clear = () => {
      setSecret(null);
      controller.current?.abort();
    };
    window.addEventListener("offline", clear);
    return () => {
      alive.current = false;
      controller.current?.abort();
      window.removeEventListener("offline", clear);
    };
  }, []);
  useEffect(() => {
    if (!secret) return;
    const expired = window.setTimeout(
      () => setSecret(null),
      Math.max(0, Date.parse(secret.expires) - Date.now()),
    );
    const abort = new AbortController();
    const check = () => {
      void api<Invitation>(`player-invitations/${secret.id}`, {
        signal: abort.signal,
      })
        .then((row) => {
          if (row.status !== "pending") setSecret(null);
        })
        .catch(() => {
          if (!abort.signal.aborted) setSecret(null);
        });
    };
    const timer = window.setInterval(check, 15000);
    return () => {
      window.clearTimeout(expired);
      window.clearInterval(timer);
      abort.abort();
    };
  }, [secret]);
  async function issue() {
    if (lock.current || !rows.some((r) => r.id === chosen)) return;
    lock.current = true;
    setPending(true);
    setError("");
    controller.current = new AbortController();
    try {
      const result = await api<{ id: string; token: string }>(
        "player-invitations",
        {
          method: "POST",
          body: JSON.stringify({ evidence_id: chosen }),
          signal: controller.current.signal,
        },
      );
      if (!alive.current || !navigator.onLine) return;
      const detail = await api<Invitation>(`player-invitations/${result.id}`, {
        signal: controller.current.signal,
      });
      if (alive.current && navigator.onLine) {
        setSecret({
          id: result.id,
          url:
            location.origin +
            "/parent-invitations#token=" +
            encodeURIComponent(result.token),
          expires: detail.expires_at,
        });
        refresh();
      }
    } catch (e) {
      if (alive.current && e instanceof Error && e.name !== "AbortError")
        setError(e.message);
    } finally {
      lock.current = false;
      if (alive.current) setPending(false);
    }
  }
  return (
    <section className="card">
      <h2>Пригласить проверенного представителя</h2>
      <EvidenceSelect rows={rows} value={chosen} onChange={setChosen} />
      <Button
        disabled={pending || !rows.some((r) => r.id === chosen)}
        onClick={() => void issue()}
      >
        {pending ? "Создание…" : "Создать одноразовое приглашение"}
      </Button>
      {error && <Alert>{error}</Alert>}
      <Dialog
        open={!!secret}
        onClose={() => setSecret(null)}
        title="Одноразовое приглашение"
      >
        {secret && (
          <>
            <Alert>
              Передайте ссылку только проверенному получателю. Она не доказывает
              родство и принимается только назначенным аккаунтом после входа.
              Повторно показать секрет после закрытия нельзя.
            </Alert>
            <InvitationQr url={secret.url} />
            <Field label="Одноразовая ссылка">
              <Input
                readOnly
                value={secret.url}
                onFocus={(e) => e.target.select()}
              />
            </Field>
            <p>Действует до {date(secret.expires)}</p>
          </>
        )}
      </Dialog>
    </section>
  );
}
export function PlayerAccess() {
  const { teamId, playerId } = useParams();
  const qc = useQueryClient();
  const query = usePrivateData<Evidence[]>(
    "coach",
    `access-evidence?team_id=${teamId}&player_id=${playerId}`,
    true,
    true,
  );
  const invitations = usePrivateData<Invitation[]>(
    "coach",
    "player-invitations",
    !!query.data,
    true,
  );
  const refresh = () => void qc.invalidateQueries({ queryKey: ["coach"] });
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (query.isPending) return <Skeleton />;
  return (
    <>
      <Link to={`/coach/teams/${teamId}/players/${playerId}`}>
        ← Карточка футболиста
      </Link>
      <h1>Доступ представителей</h1>
      <IssueInvitation rows={query.data ?? []} refresh={refresh} />
      <section className="card">
        <h2>Приглашения и сроки</h2>
        {invitations.error ? (
          <ErrorState
            error={invitations.error}
            retry={() => void invitations.refetch()}
          />
        ) : invitations.isPending ? (
          <Skeleton />
        ) : (
          <DataList
            items={(invitations.data ?? [])
              .filter((i) => i.team_id === teamId && i.player_id === playerId)
              .map((i) => ({
                id: i.id,
                label: (
                  <>
                    {i.target_email}
                    <p>
                      {statuses[i.status]} · до {date(i.expires_at)}
                    </p>
                  </>
                ),
                action:
                  i.status === "pending" ? (
                    <ApiForm
                      fields={[]}
                      path={`player-invitations/${i.id}/cancel`}
                      submit="Отменить приглашение"
                      confirmation="Отменить эту одноразовую ссылку?"
                      onSuccess={refresh}
                    />
                  ) : undefined,
              }))}
          />
        )}
      </section>
      <GrantHistory
        role="coach"
        path={`players/${playerId}/parent-access?team_id=${teamId}`}
      />
    </>
  );
}
export function ParentChildren() {
  const query = usePrivateData<Grant[]>("parent", "me/children", true, true);
  return (
    <section className="card">
      <h1>Доступные дети</h1>
      {query.error ? (
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      ) : query.isPending ? (
        <Skeleton />
      ) : query.data?.length ? (
        <DataList
          items={query.data.map((g) => ({
            id: g.id,
            label: (
              <>
                {g.child_name}
                <p>{scopes(g.effective_scope)}</p>
              </>
            ),
            action: g.effective_scope.includes("profile") ? (
              <Link to={`/parent/children/${g.player_id}?team_id=${g.team_id}`}>
                Открыть карточку
              </Link>
            ) : g.effective_scope.includes("assessments") ? (
              <Link
                to={`/parent/children/${g.player_id}/assessments?team_id=${g.team_id}`}
              >
                Опубликованные оценки
              </Link>
            ) : undefined,
          }))}
        />
      ) : (
        <>
          <p>После проверки полномочий здесь появятся разрешённые карточки.</p>
          <Link to="/parent/access">Отправить запрос тренеру</Link>
        </>
      )}
    </section>
  );
}
export function ParentCardPage() {
  const { playerId } = useParams();
  const teamId = new URLSearchParams(location.search).get("team_id");
  const qc = useQueryClient();
  const [denied, setDenied] = useState(false);
  const invalidate = useRef(() => {});
  invalidate.current = () => {
    setDenied(true);
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
  };
  const stable = useRef(() => invalidate.current()).current;
  const query = usePrivateData<{
    first_name: string;
    last_name: string;
    birth_date: string | null;
    positions: string[];
    preferred_foot: string;
    hobbies: string;
    team_name: string;
    photo_id: string | null;
    effective_scope: string[];
  }>("parent", `parent/players/${playerId}?team_id=${teamId}`);
  useEffect(() => setDenied(false), [playerId, teamId]);
  if (denied)
    return (
      <Alert>Доступ недоступен или отозван. Загруженные данные очищены.</Alert>
    );
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (query.isPending) return <Skeleton />;
  if (!query.data) return null;
  const p = query.data;
  return (
    <>
      <Link to="/parent/children">← Все разрешённые дети</Link>
      <Link to="/parent/privacy">Согласия и приватность ребёнка</Link>
      <Button variant="outline" onClick={() => void query.refetch()}>
        Проверить актуальный доступ
      </Button>
      <h1>
        {p.first_name} {p.last_name}
      </h1>
      <section className="card">
        <h2>Личные и спортивные данные</h2>
        <PrivatePhoto id={p.photo_id} onDenied={stable} parent />
        <dl>
          <dt>Команда</dt>
          <dd>{p.team_name}</dd>
          <dt>Возраст</dt>
          <dd>{age(p.birth_date) ?? "Не указан"}</dd>
          <dt>Дата рождения</dt>
          <dd>{p.birth_date ?? "Не указана"}</dd>
          <dt>Позиции</dt>
          <dd>{p.positions.join(", ") || "Не выбраны"}</dd>
          <dt>Ведущая нога</dt>
          <dd>
            {
              (
                {
                  left: "Левая",
                  right: "Правая",
                  both: "Обе",
                  unknown: "Не определена",
                } as Record<string, string>
              )[p.preferred_foot]
            }
          </dd>
          <dt>Увлечения</dt>
          <dd>{p.hobbies || "Не указаны"}</dd>
        </dl>
        {p.effective_scope.includes("assessments") && (
          <Link
            to={`/parent/children/${playerId}/assessments?team_id=${teamId}`}
          >
            История опубликованных оценок
          </Link>
        )}
      </section>
    </>
  );
}
export function AcceptParentInvitation({
  token,
  clear,
  user,
}: {
  token: string;
  clear: () => void;
  user: User;
}) {
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const lock = useRef(false);
  const alive = useRef(true);
  const abort = useRef<AbortController | null>(null);
  const navigate = useNavigate();
  const qc = useQueryClient();
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      abort.current?.abort();
    };
  }, []);
  async function accept() {
    if (lock.current || !token) return;
    lock.current = true;
    setPending(true);
    abort.current = new AbortController();
    try {
      const grant = await api<Grant>("player-invitations/accept", {
        method: "POST",
        body: JSON.stringify({ token }),
        signal: abort.current.signal,
      });
      clear();
      if (!alive.current) return;
      if (user.role_context !== "parent")
        await api("me/role-context", {
          method: "POST",
          body: JSON.stringify({ role: "parent" }),
          signal: abort.current.signal,
        });
      qc.getMutationCache().clear();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      await qc.invalidateQueries({ queryKey: ["session"] });
      if (alive.current) {
        const current = grant.effective_scope;
        const destination = current.includes("profile")
          ? `/parent/children/${grant.player_id}?team_id=${grant.team_id}`
          : current.includes("assessments")
            ? `/parent/children/${grant.player_id}/assessments?team_id=${grant.team_id}`
            : "/parent/children";
        navigate(destination, { replace: true });
      }
    } catch (e) {
      clear();
      if (alive.current && e instanceof Error) setError(e.message);
    } finally {
      lock.current = false;
      if (alive.current) setPending(false);
    }
  }
  return (
    <main className="card auth">
      <h1>Приглашение к карточке</h1>
      <p>
        Вы вошли как {user.email}. Ссылка принимается только проверенным
        получателем и сама по себе не подтверждает полномочия.
      </p>
      {error && <Alert>{error}</Alert>}
      {!user.roles.includes("parent") ? (
        <Alert>Нужен подтверждённый аккаунт получателя с ролью родителя.</Alert>
      ) : token ? (
        <Button disabled={pending} onClick={() => void accept()}>
          {pending ? "Проверка…" : "Принять приглашение"}
        </Button>
      ) : (
        <Alert>
          Секрет очищен. Откройте действующее приглашение заново. Использованные
          и отменённые ссылки недействительны.
        </Alert>
      )}
      <Button
        variant="outline"
        onClick={() => {
          clear();
          navigate("/", { replace: true });
        }}
      >
        Закрыть приглашение
      </Button>
    </main>
  );
}
