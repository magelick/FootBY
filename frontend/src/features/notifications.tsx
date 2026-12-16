import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type Role } from "../shared/api";
import { usePrivateData } from "../shared/queries";
import {
  Alert,
  Badge,
  Button,
  DataList,
  ErrorState,
  Skeleton,
} from "../shared/ui";
import { date } from "./access";
type Notice = {
  id: string;
  type: string;
  safe_payload: { message?: string };
  created_at: string;
  read_at: string | null;
};
export function NotificationBell({ role }: { role: Role }) {
  const counter = usePrivateData<{ unread_count: number }>(
    role,
    `notifications/unread?role=${role}`,
  );
  const count = counter.data?.unread_count;
  return (
    <Link
      className="button outline notification-bell"
      to={`/${role}/notifications`}
      aria-label={
        counter.error
          ? "Уведомления: счётчик недоступен"
          : count === undefined
            ? "Уведомления: загрузка"
            : `Уведомления: непрочитанных ${count}`
      }
    >
      <svg
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        aria-hidden="true"
      >
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" />
      </svg>
      <span aria-live="polite" aria-atomic="true">
        {counter.error ? "!" : (count ?? "…")}
      </span>
    </Link>
  );
}
export function NotificationCentre({ role }: { role: Role }) {
  const qc = useQueryClient();
  const lock = useRef(false);
  const query = usePrivateData<Notice[]>(
    role,
    `notifications?role=${role}`,
    true,
    true,
  );
  const mark = useMutation({
    mutationFn: (id: string | null) =>
      api(
        id
          ? `notifications/${id}/read?role=${role}`
          : `notifications/read-all?role=${role}`,
        { method: "POST", body: "{}" },
      ),
    onSettled: () => {
      lock.current = false;
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: [role] }),
  });
  function read(id: string | null) {
    if (!lock.current) {
      lock.current = true;
      mark.mutate(id);
    }
  }
  return (
    <section className="card">
      <h1>Центр уведомлений</h1>
      <p>
        Переход открывается только при действующих правах. Если доступ
        изменился, данные объекта закрываются.
      </p>
      {mark.error && <Alert>{mark.error.message}</Alert>}
      {query.error ? (
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      ) : query.isPending ? (
        <Skeleton />
      ) : !query.data?.length ? (
        <p className="empty">Уведомлений пока нет.</p>
      ) : (
        <>
          <Button
            variant="outline"
            disabled={mark.isPending || !query.data.some((n) => !n.read_at)}
            onClick={() => read(null)}
          >
            Отметить все прочитанными
          </Button>
          <DataList
            items={query.data.map((n) => ({
              id: n.id,
              label: (
                <>
                  <strong>
                    {n.safe_payload.message ?? "Сервисное уведомление"}
                  </strong>
                  <p>
                    <time dateTime={n.created_at}>{date(n.created_at)}</time> ·{" "}
                    <Badge>{n.read_at ? "Прочитано" : "Не прочитано"}</Badge>
                  </p>
                </>
              ),
              action: (
                <div className="actions">
                  <Button
                    variant="outline"
                    disabled={mark.isPending || !!n.read_at}
                    onClick={() => read(n.id)}
                  >
                    Отметить прочитанным
                  </Button>
                  <Link to={`/${role}/notifications/${n.id}`}>
                    Открыть уведомление
                  </Link>
                </div>
              ),
            }))}
          />
        </>
      )}
    </section>
  );
}
export function NotificationOpen({ role }: { role: Role }) {
  const { notificationId } = useParams();
  return (
    <FreshNotificationOpen
      key={`${role}:${notificationId}`}
      role={role}
      id={notificationId}
    />
  );
}
function FreshNotificationOpen({
  role,
  id,
}: {
  role: Role;
  id: string | undefined;
}) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState<Error | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setError(null);
    // Resolve every visit directly: a cached address cannot prove current access.
    void api<{ target: string }>(`notifications/${id}/open?role=${role}`, {
      signal: controller.signal,
    })
      .then(({ target }) => {
        if (!active) return;
        if (!target.startsWith(`/${role}/`))
          throw new Error("Объект больше недоступен.");
        navigate(target, { replace: true });
      })
      .catch((failure: unknown) => {
        if (!active) return;
        if (
          failure instanceof ApiError &&
          [401, 403, 404].includes(failure.status)
        ) {
          void qc.cancelQueries();
          qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
          void qc.invalidateQueries({ queryKey: ["session"] });
        }
        setError(
          failure instanceof Error
            ? failure
            : new Error("Объект больше недоступен."),
        );
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [role, id, attempt, navigate, qc]);
  if (error)
    return (
      <section className="card">
        <h1>Объект больше недоступен</h1>
        <p>
          Права или состояние объекта изменились. Дополнительные данные не
          раскрываются.
        </p>
        <ErrorState error={error} retry={() => setAttempt((n) => n + 1)} />
        <Link to={`/${role}/notifications`}>К уведомлениям</Link>
      </section>
    );
  return <Skeleton />;
}

export function ParentInvitationStatus() {
  const { invitationId } = useParams();
  const query = usePrivateData<{
    status: string;
    expires_at: string;
    target_email: string;
  }>("parent", `player-invitations/${invitationId}`);
  const states: Record<string, string> = {
    pending: "Ожидает принятия",
    approved: "Принято",
    cancelled: "Отменено",
    expired: "Срок истёк",
    rejected: "Отклонено",
  };
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (query.isPending) return <Skeleton />;
  if (!query.data) return null;
  return (
    <section className="card">
      <h1>Статус приглашения представителю</h1>
      <Badge>{states[query.data.status] ?? "Недоступно"}</Badge>
      <p>Получатель: {query.data.target_email}</p>
      <p>Срок до {date(query.data.expires_at)}</p>
      <p>
        Для принятия откройте одноразовую ссылку, переданную тренером. Страница
        статуса не заменяет ссылку или проверку полномочий.
      </p>
      <Link to="/parent/children">Разрешённые дети</Link>
      <p>
        <Link to="/parent/notifications">К уведомлениям</Link>
      </p>
    </section>
  );
}
