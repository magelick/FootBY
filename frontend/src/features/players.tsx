import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api, ApiError, forgetCsrf } from "../shared/api";
import { usePrivateData } from "../shared/queries";
import {
  Alert,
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
import { ApiForm } from "./auth";
export type PlayerCardData = {
  id: string;
  first_name: string;
  last_name: string;
  birth_date: string | null;
  preferred_foot: string;
  positions: string[];
  hobbies: string;
  team_id: string;
  team_name: string;
  can_edit: boolean;
  can_photo: boolean;
  can_assess: boolean;
  can_manage_access: boolean;
  photo_id: string | null;
};
type Basis = {
  id: string;
  purpose: string;
  basis_type: string;
  document_version: string;
  expires_at: string | null;
};
const foot: Record<string, string> = {
  left: "Левая",
  right: "Правая",
  both: "Обе",
  unknown: "Не определена",
};
export const today = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Minsk" }).format(
    new Date(),
  );
export function age(birth: string | null, on = today()) {
  if (!birth || Number.isNaN(Date.parse(birth)) || birth > on) return null;
  const b = birth.split("-").map(Number),
    d = on.split("-").map(Number);
  return d[0] - b[0] - (d[1] < b[1] || (d[1] === b[1] && d[2] < b[2]) ? 1 : 0);
}
function failure(error: Error, onDenied: () => void) {
  if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
    forgetCsrf();
    onDenied();
  }
}
function PrivatePhoto({
  id,
  onDenied,
}: {
  id: string | null;
  onDenied: () => void;
}) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState<Error | null>(null);
  useEffect(() => {
    setUrl("");
    setError(null);
    if (!id) return;
    let disposed = false;
    let objectUrl = "";
    const controller = new AbortController();
    void fetch(`/api/v1/media/${id}`, {
      credentials: "same-origin",
      cache: "no-store",
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) throw new ApiError(response.status);
        if (!response.headers.get("Content-Type")?.startsWith("image/"))
          throw new ApiError(500);
        return response.blob();
      })
      .then((blob) => {
        if (!disposed) {
          objectUrl = URL.createObjectURL(blob);
          setUrl(objectUrl);
        }
      })
      .catch((error) => {
        if (!disposed) {
          setError(error);
          failure(error, onDenied);
        }
      });
    return () => {
      disposed = true;
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [id, onDenied]);
  return error ? (
    <Alert>{error.message}</Alert>
  ) : url ? (
    <img className="player-photo" src={url} alt="Фото футболиста" />
  ) : (
    <p>{id ? "Загрузка фото…" : "Фото не добавлено"}</p>
  );
}
export function PhotoUpload({
  player,
  onDone,
  onDenied,
}: {
  player: PlayerCardData;
  onDone: () => void;
  onDenied: () => void;
}) {
  const alive = useRef(true);
  const xhr = useRef<XMLHttpRequest | null>(null);
  const lock = useRef(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      xhr.current?.abort();
      lock.current = false;
    };
  }, []);
  async function upload(file: File) {
    if (lock.current) return;
    setDone(false);
    setError("");
    if (!navigator.onLine) {
      setError("Для загрузки подключитесь к интернету.");
      return;
    }
    if (
      !["image/png", "image/jpeg"].includes(file.type) ||
      file.size > 5 * 1024 * 1024 ||
      file.size === 0
    ) {
      setError("Выберите JPEG или PNG размером не более 5 МБ.");
      return;
    }
    lock.current = true;
    setProgress(0);
    try {
      const csrf = await api<{ csrfToken: string }>("auth/csrf");
      if (!alive.current) return;
      await new Promise<void>((resolve, reject) => {
        const request = new XMLHttpRequest();
        xhr.current = request;
        request.open(
          "POST",
          `/api/v1/teams/${player.team_id}/players/${player.id}/photo`,
        );
        request.withCredentials = true;
        request.responseType = "json";
        request.setRequestHeader("X-CSRFToken", csrf.csrfToken);
        request.upload.onprogress = (e) => {
          if (e.lengthComputable)
            setProgress(Math.floor((e.loaded / e.total) * 100));
        };
        request.onerror = () => reject(new ApiError(0));
        request.onabort = () =>
          reject(new DOMException("Aborted", "AbortError"));
        request.onload = () =>
          request.status >= 200 && request.status < 300
            ? resolve()
            : reject(
                new ApiError(
                  request.status,
                  request.response?.field_errors ?? {},
                ),
              );
        const body = new FormData();
        body.append("file", file);
        request.send(body);
      });
      setDone(true);
      onDone();
    } catch (error) {
      if (error instanceof Error && error.name !== "AbortError") {
        setError(
          error instanceof ApiError && error.fields.file
            ? error.fields.file.join(" ")
            : error.message,
        );
        failure(error, onDenied);
      }
    } finally {
      lock.current = false;
      setProgress(null);
    }
  }
  return (
    <section className="card">
      <h2>Приватное фото</h2>
      <p>
        Фото необязательно. JPEG/PNG до 5 МБ и 16 млн пикселей. Метаданные
        изображения удаляются сервером.
      </p>
      {player.can_photo ? (
        <Field label="Фото футболиста">
          <Input
            type="file"
            accept="image/jpeg,image/png"
            disabled={progress !== null}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void upload(file);
            }}
          />
        </Field>
      ) : (
        <Alert>
          Отдельное действующее основание для фото отсутствует. Основная
          карточка доступна независимо от фотографии.
        </Alert>
      )}
      {progress !== null && (
        <div role="status">
          Загрузка фото: {progress}%
          <progress
            aria-label="Прогресс загрузки фото"
            value={progress}
            max={100}
          />
        </div>
      )}
      {error && <Alert>{error}</Alert>}
      {done && <p role="status">Фото сохранено</p>}
    </section>
  );
}
const schema = z.object({
  first_name: z.string().trim().min(1, "Введите имя").max(150),
  last_name: z.string().trim().min(1, "Введите фамилию").max(150),
  birth_date: z
    .string()
    .regex(/^\d{4}-\d{2}-\d{2}$/, "Введите дату рождения")
    .refine(
      (v) => !Number.isNaN(Date.parse(v)) && v <= today(),
      "Дата рождения не может быть в будущем",
    ),
  preferred_foot: z.enum(["left", "right", "both", "unknown"]),
  positions: z.array(z.string().max(30)).max(5),
  hobbies: z.string(),
});
type Values = z.infer<typeof schema>;
function ProfileForm({
  teamId,
  basisId,
  player,
  onDenied,
}: {
  teamId: string;
  basisId?: string;
  player?: PlayerCardData;
  onDenied: () => void;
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
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      first_name: player?.first_name ?? "",
      last_name: player?.last_name ?? "",
      birth_date: player?.birth_date ?? "",
      preferred_foot: (player?.preferred_foot ??
        "unknown") as Values["preferred_foot"],
      positions: player?.positions ?? [],
      hobbies: player?.hobbies ?? "",
    },
  });
  const mutation = useMutation({
    mutationFn: (data: Values) =>
      api<{ id: string }>(
        player ? `teams/${teamId}/players/${player.id}` : "players",
        {
          method: player ? "PATCH" : "POST",
          body: JSON.stringify(
            player ? data : { ...data, team_id: teamId, basis_id: basisId },
          ),
        },
      ),
    onError: (error) => {
      if (error instanceof ApiError) {
        for (const [field, msg] of Object.entries(error.fields))
          if (field in form.getValues())
            form.setError(field as keyof Values, { message: String(msg) });
        if ("basis_id" in error.fields) onDenied();
        else failure(error, onDenied);
      }
    },
    onSettled: () => {
      lock.current = false;
    },
    onSuccess: (value) => {
      if (mounted.current)
        navigate(`/coach/teams/${teamId}/players/${value.id}`);
      void qc.invalidateQueries({ queryKey: ["coach"] });
    },
  });
  return (
    <form
      className="card"
      noValidate
      onSubmit={form.handleSubmit((values) => {
        if (!lock.current) {
          lock.current = true;
          mutation.mutate(values);
        }
      })}
    >
      <h2>
        {player
          ? "Изменить личные и спортивные данные"
          : "Личные и спортивные данные"}
      </h2>
      <div className="grid-two">
        {(["first_name", "last_name", "birth_date"] as const).map(
          (field, index) => (
            <Field
              key={field}
              label={["Имя", "Фамилия", "Дата рождения"][index]}
              error={form.formState.errors[field]?.message}
            >
              <Input
                {...form.register(field)}
                type={field === "birth_date" ? "date" : "text"}
                max={field === "birth_date" ? today() : undefined}
              />
            </Field>
          ),
        )}
        <Field
          label="Ведущая нога"
          error={form.formState.errors.preferred_foot?.message}
        >
          <Select {...form.register("preferred_foot")}>
            {Object.entries(foot).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field
          label="Позиции (необязательно)"
          error={form.formState.errors.positions?.message}
        >
          <Select multiple size={4} {...form.register("positions")}>
            {["Вратарь", "Защитник", "Полузащитник", "Нападающий"].map(
              (label) => (
                <option key={label} value={label}>
                  {label}
                </option>
              ),
            )}
          </Select>
        </Field>
        <Field label="Увлечения (необязательно)">
          <textarea className="input" {...form.register("hobbies")} />
        </Field>
      </div>
      <p>
        Команда задаётся выбранным составом. Возраст рассчитывается по дате
        рождения. Фото необязательно: его можно добавить после создания карточки
        при отдельном действующем основании для фото.
      </p>
      {mutation.error && <Alert>{mutation.error.message}</Alert>}
      <div className="actions">
        <Button type="submit" disabled={mutation.isPending}>
          {mutation.isPending
            ? "Сохранение…"
            : player
              ? "Сохранить изменения"
              : "Создать карточку"}
        </Button>
        <Link
          to={
            player
              ? `/coach/teams/${teamId}/players/${player.id}`
              : `/coach/teams/${teamId}`
          }
        >
          Отмена
        </Link>
      </div>
    </form>
  );
}
type Draft = {
  id: string;
  team: string;
  age_group: string;
  position_group: string;
  created_at: string;
};
export function PlayerDraftPage() {
  const { draftId } = useParams();
  const query = usePrivateData<Draft>("coach", `player-drafts/${draftId}`);
  if (query.isPending) return <Skeleton />;
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (!query.data) return null;
  return (
    <section className="card">
      <h1>Обезличенный черновик</h1>
      <p>Возрастная группа: {query.data.age_group || "Не указана"}</p>
      <p>Группа позиции: {query.data.position_group || "Не указана"}</p>
      <p>Имя, фамилия, точная дата рождения и фото не сохранялись.</p>
      <Link to={`/coach/teams/${query.data.team}/players/new`}>
        К созданию карточки
      </Link>
    </section>
  );
}
export function PlayerCreate() {
  const { teamId } = useParams();
  const [chosen, setChosen] = useState("");
  const [denied, setDenied] = useState(false);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const team = usePrivateData<{ name: string; status: string }>(
    "coach",
    `teams/${teamId}`,
  );
  const bases = usePrivateData<Basis[]>(
    "coach",
    `teams/${teamId}/player-bases`,
    team.data?.status === "active",
    true,
  );
  const drafts = usePrivateData<Draft[]>(
    "coach",
    `player-drafts?team_id=${teamId}`,
    team.data?.status === "active",
    true,
  );
  const eligible = !denied && bases.data?.some((row) => row.id === chosen);
  if (team.isPending) return <Skeleton />;
  if (team.error)
    return <ErrorState error={team.error} retry={() => void team.refetch()} />;
  if (!team.data) return null;
  if (team.data.status !== "active") return <Alert>Команда ограничена.</Alert>;
  return (
    <>
      <Link to={`/coach/teams/${teamId}`}>← Состав команды</Link>
      <h1>Новый футболист · {team.data.name}</h1>
      {denied && (
        <Alert>
          Основание недоступно или изменилось. Введённые персональные данные
          очищены; выберите действующее основание заново.
        </Alert>
      )}
      <section className="card">
        <h2>Основание обработки</h2>
        <Alert>
          Выбирается ранее проверенная запись для основной обработки. Выбор не
          создаёт согласие или полномочия представителя. При отсутствии
          основания допустим только отдельный обезличенный черновик.
        </Alert>
        {bases.isPending ? (
          <Skeleton />
        ) : bases.error ? (
          <ErrorState error={bases.error} retry={() => void bases.refetch()} />
        ) : (
          <Field label="Подтверждённое основание">
            <Select
              value={eligible ? chosen : ""}
              onChange={(e) => {
                setDenied(false);
                setChosen(e.target.value);
              }}
            >
              <option value="">Выберите основание обработки</option>
              {bases.data?.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.purpose} · {row.basis_type} · документ{" "}
                  {row.document_version}
                </option>
              ))}
            </Select>
          </Field>
        )}
        {!bases.isPending && !bases.data?.length && (
          <p>
            Проверенных действующих оснований нет. Обратитесь к ответственному
            за обработку данных.
          </p>
        )}
      </section>
      {eligible ? (
        <ProfileForm
          key={chosen}
          teamId={teamId!}
          basisId={chosen}
          onDenied={() => {
            setDenied(true);
            setChosen("");
            qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
            void qc.invalidateQueries();
          }}
        />
      ) : (
        <section className="card">
          <h2>Идентифицирующие данные недоступны</h2>
          <fieldset disabled>
            <Field label="Имя">
              <Input />
            </Field>
            <Field label="Фамилия">
              <Input />
            </Field>
            <Field label="Дата рождения">
              <Input type="date" />
            </Field>
            <Field label="Фото">
              <Input type="file" />
            </Field>
            <Button disabled>Создать карточку</Button>
          </fieldset>
        </section>
      )}
      <section className="card">
        <h2>Сохранить без данных ребёнка</h2>
        <ApiForm
          path="player-drafts"
          extra={{ team: teamId }}
          fields={[
            {
              name: "age_group",
              label: "Возрастная группа",
              required: false,
              options: ["U8", "U10", "U12", "U14", "U16", "U18"].map((v) => ({
                value: v,
                label: v,
              })),
            },
            {
              name: "position_group",
              label: "Группа позиции",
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
          onSuccess={async (value) => {
            await qc.invalidateQueries({ queryKey: ["coach"] });
            navigate(`/coach/drafts/${(value as Draft).id}`);
          }}
        />
        <h3>Сохранённые черновики</h3>
        {drafts.isPending ? (
          <Skeleton />
        ) : drafts.error ? (
          <ErrorState
            error={drafts.error}
            retry={() => void drafts.refetch()}
          />
        ) : (
          <DataList
            items={(drafts.data ?? []).map((d) => ({
              id: d.id,
              label: `${d.age_group || "Без группы"} · ${d.position_group || "Без позиции"}`,
              action: (
                <Link to={`/coach/drafts/${d.id}`}>Открыть черновик</Link>
              ),
            }))}
          />
        )}
      </section>
    </>
  );
}
function AssessmentPreview({ player }: { player: PlayerCardData }) {
  const query = usePrivateData<
    {
      id: string;
      tested_on: string;
      status: string;
      author: string;
      version: string;
    }[]
  >(
    "coach",
    `players/${player.id}/assessments?team_id=${player.team_id}`,
    player.can_assess,
    true,
  );
  return (
    <section className="card">
      <h2>Оценивание</h2>
      {!player.can_assess ? (
        <p>Нет действующего основания для оценивания.</p>
      ) : query.isPending ? (
        <Skeleton />
      ) : query.error ? (
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      ) : query.data?.length ? (
        <DataList
          items={query.data.map((a) => ({
            id: a.id,
            label: `${a.tested_on} · ${a.status === "published" ? "Опубликована" : "Черновик"} · автор ${a.author} · версия ${a.version}`,
          }))}
        />
      ) : (
        <Empty />
      )}
      <p>
        Оценки хранятся отдельно. Изменение профиля не переписывает их историю.
      </p>
    </section>
  );
}
function AccessPreview({ player }: { player: PlayerCardData }) {
  const query = usePrivateData<
    { id: string; scope: string[]; revoked_at: string | null }[]
  >(
    "coach",
    `players/${player.id}/parent-access?team_id=${player.team_id}`,
    player.can_manage_access,
    true,
  );
  return (
    <section className="card">
      <h2>Доступ родителей</h2>
      <p>Отдельно от личной информации и согласий на обработку.</p>
      {!player.can_manage_access ? (
        <p>Проверкой и управлением доступом занимается главный тренер.</p>
      ) : query.isPending ? (
        <Skeleton />
      ) : query.error ? (
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      ) : (
        <>
          <p>Записей доступа: {query.data?.length ?? 0}</p>
          <DataList
            items={(query.data ?? []).map((g) => ({
              id: g.id,
              label: `${g.revoked_at ? "Отозвано" : "Выдано"} · ${g.scope.join(", ")}`,
            }))}
          />
        </>
      )}
    </section>
  );
}
export function PlayerCardPage({ edit = false }: { edit?: boolean }) {
  const { teamId, playerId } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [denied, setDenied] = useState(false);
  const [leave, setLeave] = useState(false);
  const query = usePrivateData<PlayerCardData>(
    "coach",
    `teams/${teamId}/players/${playerId}`,
  );
  const history = usePrivateData<
    {
      id: string;
      player_id: string;
      action: string;
      reason: string;
      created_at: string;
    }[]
  >("coach", `teams/${teamId}/history`, !!query.data, true);
  const deny = useRef(() => {});
  deny.current = () => {
    setDenied(true);
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
    void qc.invalidateQueries({ queryKey: ["session"] });
  };
  const stableDenied = useRef(() => deny.current()).current;
  useEffect(() => setDenied(false), [teamId, playerId]);
  if (denied)
    return (
      <Alert>
        Доступ недоступен или отозван. Данные и несохранённая форма очищены.
      </Alert>
    );
  if (query.isPending) return <Skeleton />;
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (!query.data) return null;
  const p = query.data;
  const refresh = () => void qc.invalidateQueries({ queryKey: ["coach"] });
  return (
    <>
      <Link to={`/coach/teams/${teamId}`}>← Состав команды {p.team_name}</Link>
      <h1>
        {edit ? "Редактирование футболиста" : `${p.first_name} ${p.last_name}`}
      </h1>
      <p>
        {age(p.birth_date) === null
          ? "Возраст не указан"
          : `${age(p.birth_date)} лет`}{" "}
        · закрытая карточка
      </p>
      {edit ? (
        <>
          <Alert>
            Основание подтверждено сервером при открытии. При прекращении
            основания карточка закрывается и не превращается в черновик. История
            оценок не переписывается.
          </Alert>
          {p.can_edit ? (
            <ProfileForm
              key={p.id}
              teamId={teamId!}
              player={p}
              onDenied={stableDenied}
            />
          ) : (
            <Alert>
              Изменение общей карточки требует согласованной процедуры.
            </Alert>
          )}
          <PhotoUpload player={p} onDone={refresh} onDenied={stableDenied} />
          <Link to={`/coach/teams/${teamId}/players/${playerId}`}>
            Вернуться к карточке
          </Link>
        </>
      ) : (
        <>
          <div className="grid-two">
            <section className="card">
              <h2>Личные и спортивные данные</h2>
              <PrivatePhoto id={p.photo_id} onDenied={stableDenied} />
              <dl>
                <dt>Дата рождения</dt>
                <dd>{p.birth_date}</dd>
                <dt>Позиции</dt>
                <dd>{p.positions.join(", ") || "Не выбраны"}</dd>
                <dt>Ведущая нога</dt>
                <dd>{foot[p.preferred_foot] ?? "Не определена"}</dd>
                <dt>Команда</dt>
                <dd>{p.team_name}</dd>
                <dt>Увлечения</dt>
                <dd>{p.hobbies || "Не указаны"}</dd>
              </dl>
              <Link
                className="button primary"
                to={`/coach/teams/${teamId}/players/${playerId}/edit`}
              >
                Редактировать данные
              </Link>
            </section>
            <AssessmentPreview player={p} />
            <section className="card">
              <h2>История членства</h2>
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
                  aria-label="История членства футболиста"
                  tabIndex={0}
                >
                  <DataList
                    items={(history.data ?? [])
                      .filter((e) => e.player_id === p.id)
                      .map((e) => ({
                        id: e.id,
                        label: `${new Date(e.created_at).toLocaleString("ru-RU", { timeZone: "Europe/Minsk" })} · ${e.action === "player_joined" ? "Вступление" : e.action === "player_left" ? "Выход" : "Изменение членства"} · ${e.reason}`,
                      }))}
                  />
                </div>
              )}
            </section>
            <AccessPreview player={p} />
          </div>
          <section className="card">
            <h2>Членство в команде</h2>
            <Button variant="outline" onClick={() => setLeave(true)}>
              Оформить выход из команды
            </Button>
            <p>
              Перевод и привязка существующей карточки требуют утверждённой
              процедуры и проверки полномочий. Публичный поиск и произвольное
              объединение карточек недоступны.
            </p>
          </section>
          <Dialog
            open={leave}
            onClose={() => setLeave(false)}
            title="Выход футболиста из команды"
          >
            <Alert>
              Закроется только текущее членство. Карточка и законно хранимая
              история оценок не удаляются.
            </Alert>
            <ApiForm
              path={`teams/${teamId}/players/${playerId}/leave`}
              fields={[
                { name: "reason", label: "Причина выхода", multiline: true },
              ]}
              submit="Подтвердить выход"
              onSuccess={async () => {
                setLeave(false);
                await qc.invalidateQueries({ queryKey: ["coach"] });
                navigate(`/coach/teams/${teamId}`);
              }}
            />
          </Dialog>
        </>
      )}
    </>
  );
}
