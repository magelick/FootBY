import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../shared/api";
import { usePrivateData } from "../shared/queries";
import {
  Alert,
  Badge,
  Button,
  Confirm,
  Empty,
  ErrorState,
  Skeleton,
} from "../shared/ui";
import { ApiForm } from "./auth";
type Entry = {
  can_decide: boolean;
  id: string;
  team_id: string;
  team_name: string;
  email?: string;
  sender_name: string;
  recipient_name?: string;
  status: string;
  expires_at: string;
  created_at: string;
};
const statuses: Record<string, string> = {
  pending: "Ожидает принятия",
  accepted: "Принято",
  rejected: "Отклонено",
  cancelled: "Отменено",
  expired: "Срок истёк",
};
const rights =
  "Второй тренер работает с составом и оценками своей команды. Приглашение и исключение тренеров, передача управления, архивирование и управление доступом родителей остаются у главного тренера.";
function Action({
  entry,
  kind,
  action,
  label,
}: {
  entry: Entry;
  kind: "invitations" | "transfers";
  action: string;
  label: string;
}) {
  const [open, setOpen] = useState(false);
  const lock = useRef(false);
  const qc = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      api(
        `${kind === "invitations" ? "coach-invitations" : "ownership-transfers"}/${entry.id}/${action}`,
        { method: "POST" },
      ),
    onSettled: () => {
      lock.current = false;
    },
    onSuccess: async () => {
      setOpen(false);
      await qc.invalidateQueries({ queryKey: ["coach"] });
    },
  });
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        {label}
      </Button>
      <Confirm
        open={open}
        onClose={() => {
          if (!mutation.isPending) setOpen(false);
        }}
        title={label}
        pending={mutation.isPending}
        onConfirm={() => {
          if (!lock.current) {
            lock.current = true;
            mutation.mutate();
          }
        }}
      >
        <p>
          {kind === "transfers"
            ? "Принятие меняет роли главного и второго тренеров. Отказ или отмена сохраняет прежние роли. Данные детей и история не удаляются."
            : action === "accept"
              ? rights
              : "Доступ к команде по этому приглашению не будет предоставлен."}
        </p>
        {mutation.error && (
          <Alert>
            {mutation.error.message} Обновите состояние, если оно изменилось.
          </Alert>
        )}
      </Confirm>
    </>
  );
}
function Entries({
  path,
  kind,
  outgoing = false,
}: {
  path: string;
  kind: "invitations" | "transfers";
  outgoing?: boolean;
}) {
  const query = usePrivateData<Entry[]>("coach", path, true, true);
  if (query.isPending) return <Skeleton />;
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (!query.data?.length) return <Empty />;
  return (
    <ul className="data-list">
      {query.data.map((entry) => (
        <li key={entry.id}>
          <div>
            <strong>{entry.team_name}</strong>
            <p>{entry.email ?? entry.recipient_name ?? entry.sender_name}</p>
            <Badge>{statuses[entry.status] ?? "Статус недоступен"}</Badge>
            <p>
              Срок:{" "}
              <time dateTime={entry.expires_at}>
                {new Date(entry.expires_at).toLocaleString("ru-RU", {
                  timeZone: "Europe/Minsk",
                })}
              </time>
            </p>
            <div className="actions">
              {outgoing ? (
                entry.status === "pending" && (
                  <Action
                    entry={entry}
                    kind={kind}
                    action="cancel"
                    label={
                      kind === "invitations"
                        ? "Отменить приглашение"
                        : "Отменить передачу"
                    }
                  />
                )
              ) : (
                <Link to={`/coach/${kind}/${entry.id}`}>Открыть решение</Link>
              )}
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}
export function CoachInbox() {
  return (
    <>
      <h1>Приглашения и передача управления</h1>
      <p>Доступ к новой команде появится только после принятия приглашения.</p>
      <div className="grid-two">
        <section className="card">
          <h2>Приглашения тренеру</h2>
          <Entries path="me/coach-invitations" kind="invitations" />
        </section>
        <section className="card">
          <h2>Входящая передача управления</h2>
          <Entries path="me/ownership-transfers" kind="transfers" />
        </section>
      </div>
    </>
  );
}
export function CoachDecision({ kind }: { kind: "invitations" | "transfers" }) {
  const { lifecycleId } = useParams();
  const query = usePrivateData<Entry>(
    "coach",
    `${kind === "invitations" ? "coach-invitations" : "ownership-transfers"}/${lifecycleId}`,
  );
  if (query.isPending) return <Skeleton />;
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (!query.data) return null;
  const item = query.data;
  return (
    <section className="card">
      <Link to="/coach/invitations">← Входящие</Link>
      <h1>
        {kind === "invitations"
          ? "Приглашение в команду"
          : "Передача управления"}
      </h1>
      <h2>{item.team_name}</h2>
      <p>Отправитель: {item.sender_name}</p>
      <p>
        {kind === "invitations"
          ? "Роль: второй тренер"
          : "Новая роль при принятии: главный тренер"}
      </p>
      <Alert>
        {kind === "invitations"
          ? rights
          : "После принятия вы становитесь главным тренером; отправитель становится вторым тренером. Карточки детей и история сохраняются."}
      </Alert>
      <Badge>{statuses[item.status] ?? "Статус недоступен"}</Badge>
      <p>
        Срок:{" "}
        {new Date(item.expires_at).toLocaleString("ru-RU", {
          timeZone: "Europe/Minsk",
        })}
      </p>
      {item.status === "pending" && item.can_decide && (
        <div className="actions">
          <Action entry={item} kind={kind} action="accept" label="Принять" />
          <Action entry={item} kind={kind} action="reject" label="Отклонить" />
        </div>
      )}
      {item.status === "accepted" && (
        <Link to={`/coach/teams/${item.team_id}`}>Открыть команду</Link>
      )}
    </section>
  );
}
export function TeamCoaches() {
  const { teamId } = useParams();
  const qc = useQueryClient();
  const team = usePrivateData<{ name: string; role: string; status: string }>(
    "coach",
    `teams/${teamId}`,
  );
  const permitted =
    team.data?.role === "primary" && team.data.status === "active";
  const members = usePrivateData<
    { coach_id: string; first_name: string; last_name: string; role: string }[]
  >("coach", `teams/${teamId}/memberships`, !!permitted, true);
  const refresh = async () => {
    await qc.invalidateQueries({ queryKey: ["coach"] });
  };
  if (team.isPending) return <Skeleton />;
  if (team.error)
    return <ErrorState error={team.error} retry={() => void team.refetch()} />;
  if (!team.data) return null;
  if (!permitted)
    return (
      <Alert>
        Управление приглашениями и передачей доступно главному тренеру активной
        команды.
      </Alert>
    );
  return (
    <>
      <Link to={`/coach/teams/${teamId}`}>← Состав команды</Link>
      <h1>Тренеры · {team.data.name}</h1>
      <div className="grid-two">
        <section className="card">
          <h2>Пригласить второго тренера</h2>
          <p>Команда: {team.data.name}</p>
          <p>Роль: второй тренер</p>
          <Alert>{rights} Доступ появится только после принятия.</Alert>
          <ApiForm
            path={`teams/${teamId}/coach-invitations`}
            fields={[{ name: "email", label: "Email тренера", type: "email" }]}
            submit="Отправить приглашение"
            onSuccess={refresh}
          />
          <h3>Состояние приглашений</h3>
          <Entries
            path={`teams/${teamId}/coach-invitations`}
            kind="invitations"
            outgoing
          />
        </section>
        <section className="card">
          <h2>Передать управление</h2>
          <p>
            Получатель — действующий второй тренер. Данные детей сохраняются.
          </p>
          {members.isPending ? (
            <Skeleton />
          ) : members.error ? (
            <ErrorState
              error={members.error}
              retry={() => void members.refetch()}
            />
          ) : members.data?.some((m) => m.role === "assistant") ? (
            <ApiForm
              path={`teams/${teamId}/transfer-ownership`}
              fields={[
                {
                  name: "recipient_id",
                  label: "Получатель",
                  options: members.data
                    .filter((m) => m.role === "assistant")
                    .map((m) => ({
                      value: m.coach_id,
                      label: m.first_name + " " + m.last_name,
                    })),
                },
                { name: "reason", label: "Причина передачи", multiline: true },
              ]}
              confirmation="Предложить передачу управления выбранному тренеру? До принятия роли сохраняются. После принятия вы станете вторым тренером. Данные детей не удаляются."
              submit="Предложить передачу"
              onSuccess={refresh}
            />
          ) : (
            <p>Сначала необходимо действующее членство второго тренера.</p>
          )}
          <h3>Состояние передачи</h3>
          <Entries
            path={`teams/${teamId}/transfer-ownership`}
            kind="transfers"
            outgoing
          />
        </section>
      </div>
    </>
  );
}
