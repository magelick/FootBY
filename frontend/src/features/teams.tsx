import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ApiForm, type FormField } from "./auth";
import { useContext } from "../app/context";
import {
  Alert,
  Badge,
  Button,
  DataList,
  Dialog,
  Empty,
  ErrorState,
  Field,
  Input,
  Select,
  Skeleton,
} from "../shared/ui";
import { usePrivateData, type PageData } from "../shared/queries";
type Team = {
  id: string;
  name: string;
  birth_year: number | null;
  age_category: string;
  city: string;
  description: string;
  logo: string;
  status: string;
  role: string;
  player_count: number;
};
type Member = {
  id: string;
  coach_id: string;
  first_name: string;
  last_name: string;
  role: string;
};
type Roster = {
  id: string;
  player_id: string;
  first_name: string;
  last_name: string;
  birth_date: string | null;
  shirt_number: number | null;
};
type History = {
  id: string;
  participant: string;
  action: string;
  reason: string;
  created_at: string;
};
const roleLabel = (role: string) =>
  role === "primary"
    ? "Главный тренер"
    : role === "assistant"
      ? "Второй тренер"
      : "Роль недоступна";
const statusLabel = (status: string) =>
  ({ active: "Активна", restricted: "Ограничена", archived: "Архивная" })[
    status
  ] ?? "Статус недоступен";
const fields: FormField[] = [
  { name: "name", label: "Название команды" },
  {
    name: "birth_year",
    label: "Основной год рождения",
    type: "number",
    required: false,
    minNumber: 1900,
    maxNumber: new Date().getFullYear(),
  },
  { name: "age_category", label: "Возрастная категория", required: false },
  { name: "city", label: "Город", required: false },
  { name: "logo", label: "Ссылка на логотип (HTTPS)", required: false },
  { name: "description", label: "Описание", required: false, multiline: true },
];
function defaults(team: Team) {
  return {
    name: team.name,
    birth_year: team.birth_year?.toString() ?? "",
    age_category: team.age_category,
    city: team.city,
    description: team.description,
    logo: team.logo,
  };
}
function TeamCard({ team }: { team: Team }) {
  return (
    <article className="card">
      <div className="section-title">
        <h2>{team.name}</h2>
        <Badge>{statusLabel(team.status)}</Badge>
      </div>
      <p>
        {team.birth_year ?? (team.age_category || "Возраст не указан")} ·{" "}
        {roleLabel(team.role)}
      </p>
      <p>Доступных футболистов: {team.player_count ?? "Нет данных"}</p>
      <Link className="button primary" to={"/coach/teams/" + team.id}>
        Открыть состав
      </Link>
      {team.logo && (
        <p>
          <a
            href={team.logo.startsWith("https://") ? team.logo : undefined}
            target="_blank"
            rel="noreferrer"
          >
            Открыть логотип
          </a>
        </p>
      )}
    </article>
  );
}
export function TeamsList() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [create, setCreate] = useState(false);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const params = new URLSearchParams();
  if (search) params.set("q", search);
  if (status) params.set("status", status);
  if (page > 1) params.set("page", String(page));
  const path = "teams" + (params.size ? "?" + params : "");
  const query = usePrivateData<PageData<Team> | Team[]>("coach", path);
  const rows = Array.isArray(query.data)
    ? query.data
    : (query.data?.results ?? []);
  const count = Array.isArray(query.data)
    ? query.data.length
    : query.data?.count;
  return (
    <>
      <header className="section-title">
        <h1>Мои команды</h1>
        <Button onClick={() => setCreate(true)}>Создать команду</Button>
      </header>
      <section className="card filters">
        <Field label="Поиск команд">
          <Input
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
          />
        </Field>
        <Field label="Статус команды">
          <Select
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
          >
            <option value="">Все</option>
            <option value="active">Активные</option>
            <option value="restricted">Ограниченные</option>
            <option value="archived">Архивные</option>
          </Select>
        </Field>
      </section>
      {query.isPending ? (
        <Skeleton />
      ) : query.error ? (
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      ) : (
        <>
          <p>Найдено команд: {count}</p>
          {rows.length ? (
            <div className="grid-two">
              {rows.map((team) => (
                <TeamCard key={team.id} team={team} />
              ))}
            </div>
          ) : (
            <section className="card">
              <Empty>Здесь пока нет данных.</Empty>
            </section>
          )}
          {!Array.isArray(query.data) && query.data && (
            <div className="actions">
              <Button
                variant="outline"
                disabled={!query.data.previous}
                onClick={() => setPage((value) => Math.max(1, value - 1))}
              >
                Назад
              </Button>
              <span>Страница {page}</span>
              <Button
                variant="outline"
                disabled={!query.data.next}
                onClick={() => setPage((value) => value + 1)}
              >
                Далее
              </Button>
            </div>
          )}
        </>
      )}
      <Dialog
        open={create}
        onClose={() => setCreate(false)}
        title="Новая команда"
      >
        <ApiForm
          path="teams"
          fields={fields}
          submit="Создать"
          onSuccess={async (value) => {
            await qc.invalidateQueries({ queryKey: ["coach"] });
            setCreate(false);
            navigate("/coach/teams/" + (value as Team).id);
          }}
        />
      </Dialog>
    </>
  );
}
export function CoachDashboard() {
  const qc = useQueryClient();
  const context = useContext();
  const teams = usePrivateData<Team[]>("coach", "teams", true, true);
  const selected = teams.data?.some((team) => team.id === context.teamId)
    ? context.teamId
    : (teams.data?.find((team) => team.status === "active")?.id ??
      teams.data?.[0]?.id);
  useEffect(() => {
    if (
      teams.data &&
      context.teamId &&
      !teams.data.some((team) => team.id === context.teamId)
    )
      context.selectTeam(
        teams.data.find((team) => team.status === "active")?.id ?? null,
      );
  }, [teams.data, context.teamId, context.selectTeam]);
  const selectedTeam = teams.data?.find((team) => team.id === selected);
  const active = selectedTeam?.status === "active";
  const dashboard = usePrivateData<{
    teams: number;
    players: number;
    pending_requests: number;
    latest: {
      id: string;
      player_id: string;
      player_name: string;
      status: string;
      tested_on: string;
      author: string;
      version: string;
    }[];
  }>("coach", "teams/" + selected + "/dashboard", Boolean(selected));
  if (teams.isPending) return <Skeleton />;
  if (teams.error)
    return (
      <ErrorState error={teams.error} retry={() => void teams.refetch()} />
    );
  if (!teams.data?.length)
    return (
      <section className="card">
        <h2>Начните с команды</h2>
        <p>
          Создайте первую команду и подготовьте основания для карточек
          футболистов.
        </p>
        <Link className="button primary" to="/coach/teams">
          Мои команды
        </Link>
      </section>
    );
  return (
    <>
      <section className="card">
        <Field label="Выбранная команда">
          <Select
            value={selected ?? ""}
            onChange={async (event) => {
              const id = event.target.value;
              await qc.cancelQueries();
              qc.removeQueries({
                predicate: (q) => q.queryKey[0] !== "session",
              });
              qc.getMutationCache().clear();
              context.selectTeam(id);
            }}
          >
            {teams.data.map((team) => (
              <option key={team.id} value={team.id}>
                {team.name}
              </option>
            ))}
          </Select>
        </Field>
        <Link to={"/coach/teams/" + selected}>Открыть состав</Link>
      </section>
      {!active ? (
        <section className="card">
          <Alert>
            Команда архивная или ограничена. Оценивание недоступно; состав и
            история открываются отдельно.
          </Alert>
        </section>
      ) : dashboard.isPending ? (
        <Skeleton />
      ) : dashboard.error ? (
        <ErrorState
          error={dashboard.error}
          retry={() => void dashboard.refetch()}
        />
      ) : dashboard.data ? (
        <>
          <div className="metrics">
            <section className="card">
              <p>Команды</p>
              <strong>{dashboard.data.teams}</strong>
            </section>
            <section className="card">
              <p>Доступные футболисты выбранной команды</p>
              <strong>{dashboard.data.players}</strong>
            </section>
            <section className="card">
              <p>Входящие запросы к вам</p>
              <strong>{dashboard.data.pending_requests}</strong>
            </section>
          </div>
          <section className="card">
            <h2>Последние оценки</h2>
            <DataList
              items={dashboard.data.latest.map((item) => ({
                id: item.id,
                label: (
                  <>
                    <strong>{item.player_name}</strong> ·{" "}
                    {item.status === "published" ? "Опубликована" : "Черновик"}
                    <p>
                      {item.tested_on} · {item.author} · Версия {item.version}
                    </p>
                  </>
                ),
                action: (
                  <Link
                    to={
                      "/coach/teams/" + selected + "/players/" + item.player_id
                    }
                  >
                    Открыть карточку
                  </Link>
                ),
              }))}
            />
          </section>
        </>
      ) : null}
    </>
  );
}
const actions: Record<string, string> = {
  coach_joined: "Тренер вступил в команду",
  coach_left: "Тренер завершил членство",
  player_joined: "Футболист вступил в команду",
  player_left: "Футболист завершил членство",
  ownership_transferred: "Управление передано",
  retention_review_required: "Назначена проверка хранения",
  team_archived: "Команда архивирована",
};
export function TeamDetail() {
  const navigate = useNavigate();
  const { teamId } = useParams();
  const qc = useQueryClient();
  const context = useContext();
  const [search, setSearch] = useState("");
  const [edit, setEdit] = useState(false);
  const [administration, setAdministration] = useState<
    "invite" | "transfer" | "archive" | Member | null
  >(null);
  const team = usePrivateData<Team>("coach", "teams/" + teamId);
  const roster = usePrivateData<Roster[]>(
    "coach",
    "teams/" + teamId + "/players",
    true,
    true,
  );
  const members = usePrivateData<Member[]>(
    "coach",
    "teams/" + teamId + "/memberships",
    true,
    true,
  );
  const history = usePrivateData<History[]>(
    "coach",
    "teams/" + teamId + "/history",
    true,
    true,
  );
  useEffect(() => {
    if (team.data && context.teamId !== team.data.id)
      context.selectTeam(team.data.id);
  }, [team.data, context.teamId, context.selectTeam]);
  const refresh = async () => {
    setAdministration(null);
    await qc.invalidateQueries({ queryKey: ["coach"] });
  };
  if (team.isPending) return <Skeleton />;
  if (team.error)
    return <ErrorState error={team.error} retry={() => void team.refetch()} />;
  if (!team.data) return null;
  const item = team.data;
  const writable = item.status === "active";
  const primary = writable && item.role === "primary";
  const filtered =
    roster.data?.filter((player) =>
      (
        player.first_name +
        " " +
        player.last_name +
        " " +
        (player.shirt_number ?? "")
      )
        .toLocaleLowerCase()
        .includes(search.toLocaleLowerCase()),
    ) ?? [];
  return (
    <>
      <Link to="/coach/teams">← Все команды</Link>
      <header className="section-title">
        <h1>{item.name}</h1>
        <Badge>{statusLabel(item.status)}</Badge>
      </header>
      <p>
        {roleLabel(item.role)} · {item.birth_year ?? item.age_category}
      </p>
      {writable && (
        <Button variant="outline" onClick={() => setEdit(true)}>
          Редактировать команду
        </Button>
      )}
      {!writable && (
        <Alert>
          Команда ограничена. Рабочие и административные изменения недоступны.
        </Alert>
      )}
      <div className="grid-two">
        <section className="card">
          <h2>Добавление футболиста</h2>
          <p>
            Новая карточка создаётся отдельно от поиска в составе и только при
            установленном основании обработки.
          </p>
          {writable ? (
            <Link
              className="button outline"
              to={"/coach/teams/" + teamId + "/players/new"}
            >
              Новый футболист
            </Link>
          ) : (
            <p>Добавление недоступно.</p>
          )}
        </section>
        <section className="card">
          <h2>Футболисты</h2>
          <Field label="Поиск в составе">
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </Field>
          {roster.isPending ? (
            <Skeleton />
          ) : roster.error ? (
            <ErrorState
              error={roster.error}
              retry={() => void roster.refetch()}
            />
          ) : (
            <>
              <p>
                Показано {filtered.length} из {roster.data?.length ?? 0}
              </p>
              <div
                className="roster-scroll"
                tabIndex={0}
                role="region"
                aria-label="Список футболистов"
              >
                <DataList
                  items={filtered.map((player) => ({
                    id: player.id,
                    label: (
                      <>
                        <strong>
                          {player.first_name} {player.last_name}
                        </strong>
                        <p>
                          {player.birth_date ?? "Дата рождения не указана"}
                          {player.shirt_number != null
                            ? " · № " + player.shirt_number
                            : ""}
                        </p>
                      </>
                    ),
                    action: (
                      <Link
                        to={
                          "/coach/teams/" +
                          teamId +
                          "/players/" +
                          player.player_id
                        }
                      >
                        Открыть
                      </Link>
                    ),
                  }))}
                />
              </div>
            </>
          )}
        </section>
        <section className="card">
          <h2>Тренерский состав</h2>
          {members.isPending ? (
            <Skeleton />
          ) : members.error ? (
            <ErrorState
              error={members.error}
              retry={() => void members.refetch()}
            />
          ) : (
            <DataList
              items={(members.data ?? []).map((member) => ({
                id: member.id,
                label: (
                  <>
                    {member.first_name} {member.last_name}
                    <p>{roleLabel(member.role)}</p>
                  </>
                ),
                action:
                  primary && member.role === "assistant" ? (
                    <Button
                      variant="outline"
                      onClick={() => setAdministration(member)}
                    >
                      Прекратить членство
                    </Button>
                  ) : undefined,
              }))}
            />
          )}
          <div className="actions">
            {primary && (
              <>
                <Button
                  variant="outline"
                  onClick={() => navigate(`/coach/teams/${teamId}/coaches`)}
                >
                  Пригласить тренера
                </Button>
                {members.data?.some(
                  (member) => member.role === "assistant",
                ) && (
                  <Button
                    variant="outline"
                    onClick={() => navigate(`/coach/teams/${teamId}/coaches`)}
                  >
                    Передать управление
                  </Button>
                )}
                <Button
                  variant="destructive"
                  onClick={() => setAdministration("archive")}
                >
                  Архивировать команду
                </Button>
              </>
            )}
          </div>
        </section>
        <section className="card">
          <h2>История состава</h2>
          {history.isPending ? (
            <Skeleton />
          ) : history.error ? (
            <ErrorState
              error={history.error}
              retry={() => void history.refetch()}
            />
          ) : (
            <div
              className="history-scroll"
              role="region"
              aria-label="События состава"
              tabIndex={0}
            >
              <DataList
                items={(history.data ?? []).map((event) => ({
                  id: event.id,
                  label: (
                    <>
                      <time dateTime={event.created_at}>
                        {new Date(event.created_at).toLocaleString("ru-RU", {
                          timeZone: "Europe/Minsk",
                        })}
                      </time>
                      <p>
                        {event.participant} ·{" "}
                        {actions[event.action] ?? "Изменение состава"}
                      </p>
                      {event.reason && <p>{event.reason}</p>}
                    </>
                  ),
                }))}
              />
            </div>
          )}
        </section>
      </div>
      <Dialog
        open={edit}
        onClose={() => setEdit(false)}
        title="Редактировать команду"
      >
        <ApiForm
          fields={fields}
          path={"teams/" + teamId}
          method="PATCH"
          defaults={defaults(item)}
          onSuccess={async () => {
            setEdit(false);
            await refresh();
          }}
        />
      </Dialog>
      <Dialog
        open={administration !== null}
        onClose={() => setAdministration(null)}
        title={
          administration === "invite"
            ? "Пригласить второго тренера"
            : administration === "transfer"
              ? "Передать управление"
              : administration === "archive"
                ? "Архивировать команду"
                : "Прекратить членство тренера"
        }
      >
        {administration === "invite" ? (
          <>
            <p>
              Приглашение не выдаёт доступ до принятия. Второй тренер получает
              рабочие права без управления составом тренеров.
            </p>
            <ApiForm
              path={"teams/" + teamId + "/coach-invitations"}
              fields={[
                { name: "email", label: "Email тренера", type: "email" },
              ]}
              submit="Отправить приглашение"
              onSuccess={refresh}
            />
          </>
        ) : administration === "transfer" ? (
          <>
            <p>Управление изменится только после принятия получателем.</p>
            <ApiForm
              path={"teams/" + teamId + "/transfer-ownership"}
              fields={[
                {
                  name: "recipient_id",
                  label: "Получатель",
                  options: (members.data ?? [])
                    .filter((member) => member.role === "assistant")
                    .map((member) => ({
                      value: member.coach_id,
                      label: member.first_name + " " + member.last_name,
                    })),
                },
                { name: "reason", label: "Причина", multiline: true },
              ]}
              submit="Предложить передачу"
              onSuccess={refresh}
            />
          </>
        ) : administration === "archive" ? (
          <>
            <Alert>
              Команда станет архивной. Детские карточки и законно хранимая
              история не удаляются автоматически.
            </Alert>
            <ApiForm
              path={"teams/" + teamId + "/archive"}
              fields={[
                {
                  name: "reason",
                  label: "Причина архивирования",
                  multiline: true,
                },
              ]}
              submit="Подтвердить архивирование"
              onSuccess={refresh}
            />
          </>
        ) : administration && typeof administration === "object" ? (
          <>
            <Alert>
              Завершится доступ второго тренера. Карточки футболистов и история
              сохранятся.
            </Alert>
            <ApiForm
              path={
                "teams/" + teamId + "/coaches/" + administration.id + "/remove"
              }
              fields={[
                {
                  name: "reason",
                  label: "Причина прекращения членства",
                  multiline: true,
                },
              ]}
              submit="Подтвердить прекращение"
              onSuccess={refresh}
            />
          </>
        ) : null}
      </Dialog>
    </>
  );
}
export function PlayerPreview() {
  const { teamId, playerId } = useParams();
  const query = usePrivateData<{
    id: string;
    first_name: string;
    last_name: string;
    birth_date: string | null;
    preferred_foot: string;
    positions: string[];
    hobbies: string;
    team_name: string;
  }>("coach", "teams/" + teamId + "/players/" + playerId);
  if (query.isPending) return <Skeleton />;
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  const player = query.data;
  if (!player) return null;
  return (
    <section className="card">
      <Link to={"/coach/teams/" + teamId}>← Состав команды</Link>
      <h1>
        {player.first_name} {player.last_name}
      </h1>
      <p>Команда: {player.team_name}</p>
      <dl>
        <dt>Дата рождения</dt>
        <dd>{player.birth_date ?? "Не указана"}</dd>
        <dt>Ведущая нога</dt>
        <dd>
          {{
            left: "Левая",
            right: "Правая",
            both: "Обе",
            unknown: "Не определена",
          }[player.preferred_foot] ?? "Не определена"}
        </dd>
        <dt>Позиции</dt>
        <dd>{player.positions?.join(", ") || "Не указаны"}</dd>
        <dt>Увлечения</dt>
        <dd>{player.hobbies || "Не указаны"}</dd>
      </dl>
    </section>
  );
}
export function PlayerEntry() {
  const { teamId } = useParams();
  const [saved, setSaved] = useState(false);
  const team = usePrivateData<Team>("coach", "teams/" + teamId);
  if (team.isPending) return <Skeleton />;
  if (team.error)
    return <ErrorState error={team.error} retry={() => void team.refetch()} />;
  return (
    <section className="card">
      <Link to={"/coach/teams/" + teamId}>← Состав команды</Link>
      <h1>Новый футболист</h1>
      <p>Команда: {team.data?.name}</p>
      <Alert>
        Персональные данные можно вводить только при наличии утверждённого
        основания обработки. До этого доступен обезличенный черновик без имени,
        точной даты рождения и фото.
      </Alert>
      {team.data?.status !== "active" ? (
        <p>Изменения в команде недоступны.</p>
      ) : saved ? (
        <p role="status">Обезличенный черновик сохранён.</p>
      ) : (
        <ApiForm
          path="player-drafts"
          extra={{ team: teamId }}
          fields={[
            {
              name: "age_group",
              label: "Возрастная группа",
              required: false,
              options: ["U8", "U10", "U12", "U14", "U16", "U18"].map(
                (value) => ({ value, label: value }),
              ),
            },
            {
              name: "position_group",
              label: "Группа позиций",
              required: false,
              options: [
                { value: "goalkeeper", label: "Вратарь" },
                { value: "defender", label: "Защитник" },
                { value: "midfielder", label: "Полузащитник" },
                { value: "forward", label: "Нападающий" },
              ],
            },
          ]}
          submit="Сохранить обезличенный черновик"
          onSuccess={() => setSaved(true)}
        />
      )}
    </section>
  );
}
