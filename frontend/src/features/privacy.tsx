import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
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
  Select,
  Skeleton,
  Confirm,
} from "../shared/ui";
import { ApiForm } from "./auth";
import { date, type Grant } from "./access";
import type { Assessment } from "./assessments-model";
type Subject = {
  id: string;
  player_id: string;
  team_id: string;
  label: string;
  evidence_expires_at: string;
};
type Document = {
  id: string;
  purpose: string;
  version: string;
  title: string;
  body: string;
  approved_at: string;
  review_at: string;
  acceptance_enabled: boolean;
};
type Receipt = {
  id: string;
  purpose: string;
  document_version: string;
  representative_name: string;
  created_at: string;
  review_at: string | null;
  revoked_at: string | null;
  effective_status: string;
  document_id: string | null;
  source: "privacy" | "players";
  can_revoke: boolean;
  expires_at: string | null;
};
type Context = {
  subject: Subject;
  policy_ready: boolean;
  can_accept: boolean;
  documents: Document[];
  consents: Receipt[];
  processing: Record<string, boolean>;
};
const purpose: Record<string, string> = {
  profile: "Данные для ведения карточки",
  photo: "Использование фотографии",
  assessment: "Оценивание и история развития",
};
const status: Record<string, string> = {
  active: "Согласие действует",
  revoked: "Согласие отозвано",
  review_due: "Требуется перепроверка",
  authority_expired: "Полномочия требуют проверки",
  expired: "Срок согласия истёк",
  not_effective: "Согласие пока не действует",
};
function refreshPrivate(qc: ReturnType<typeof useQueryClient>) {
  void qc.resetQueries({ predicate: (q) => q.queryKey[0] !== "session" });
}
function DocumentDialog({
  doc,
  evidenceId,
  onClose,
  canAccept,
}: {
  doc: Document;
  evidenceId: string;
  onClose: () => void;
  canAccept: boolean;
}) {
  const [ack, setAck] = useState(false);
  const lock = useRef(false);
  const qc = useQueryClient();
  const consent = useMutation({
    mutationFn: () =>
      api("me/consents", {
        method: "POST",
        body: JSON.stringify({
          evidence_id: evidenceId,
          document_id: doc.id,
          acknowledged: ack,
        }),
      }),
    onSettled: () => {
      lock.current = false;
    },
    onSuccess: () => {
      onClose();
      refreshPrivate(qc);
    },
  });
  return (
    <Dialog open onClose={onClose} title={doc.title}>
      <p>
        Версия {doc.version} · {purpose[doc.purpose] ?? doc.purpose}
      </p>
      <p>
        Одобрен {date(doc.approved_at)}. Перепроверка до {date(doc.review_at)}.
      </p>
      <div
        className="information-document"
        tabIndex={0}
        role="region"
        aria-label="Текст информационного документа"
      >
        {doc.body}
      </div>
      {canAccept && (
        <>
          <Alert>
            Это согласие для выбранной цели. Доступ к карточке и решение
            оператора о начале обработки оформляются отдельно. Полномочия
            проверяются сервером.
          </Alert>
          <label className="field">
            <input
              type="checkbox"
              checked={ack}
              onChange={(e) => setAck(e.target.checked)}
            />
            Я ознакомился с этой версией документа и предоставляю согласие для
            указанной цели
          </label>
          {consent.error && <Alert>{consent.error.message}</Alert>}
          <Button
            disabled={!ack || consent.isPending}
            onClick={() => {
              if (!lock.current) {
                lock.current = true;
                consent.mutate();
              }
            }}
          >
            {consent.isPending ? "Сохранение…" : "Предоставить согласие"}
          </Button>
        </>
      )}
    </Dialog>
  );
}
function HistoricalDocument({
  id,
  evidenceId,
  onClose,
}: {
  id: string;
  evidenceId: string;
  onClose: () => void;
}) {
  const query = usePrivateData<Document>(
    "parent",
    `privacy-documents/${id}?evidence_id=${evidenceId}`,
  );
  if (query.error)
    return (
      <Dialog open title="Информационный документ" onClose={onClose}>
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      </Dialog>
    );
  return query.data ? (
    <DocumentDialog
      doc={query.data}
      evidenceId={evidenceId}
      onClose={onClose}
      canAccept={false}
    />
  ) : (
    <Dialog open title="Информационный документ" onClose={onClose}>
      <Skeleton />
    </Dialog>
  );
}
export function ConsentPage() {
  const { evidenceId } = useParams();
  const qc = useQueryClient();
  const query = usePrivateData<Context>(
    "parent",
    `parent/privacy-contexts/${evidenceId}`,
  );
  const [doc, setDoc] = useState<Document | null>(null);
  const [historical, setHistorical] = useState("");
  const [withdraw, setWithdraw] = useState<Receipt | null>(null);
  const lock = useRef(false);
  const revoke = useMutation({
    mutationFn: (receipt: Receipt) =>
      api(
        receipt.source === "players"
          ? `me/player-consents/${receipt.id}/revoke`
          : `consents/${receipt.id}/revoke`,
        {
          method: "POST",
          ...(receipt.source === "players"
            ? { body: JSON.stringify({ evidence_id: evidenceId }) }
            : {}),
        },
      ),
    onSettled: () => {
      lock.current = false;
    },
    onSuccess: () => {
      setWithdraw(null);
      refreshPrivate(qc);
    },
  });
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (query.isPending) return <Skeleton />;
  if (!query.data) return null;
  const c = query.data;
  return (
    <>
      <Link to="/parent/privacy">← Полномочия и разрешения</Link>
      <h1>Согласия и приватность</h1>
      <p>{c.subject.label}</p>
      <Alert>
        Отказ от просмотра и отзыв согласия — отдельные действия. Согласие не
        заменяет основание обработки; законная история не удаляется
        автоматически.
      </Alert>
      {!c.policy_ready && (
        <Alert>
          Утверждённый регламент оператора не настроен. История доступна,
          предоставление новых согласий заблокировано.
        </Alert>
      )}
      {!c.can_accept && (
        <Alert>
          Командный контекст завершён или ограничен. Собственная история и
          обращения сохраняются; новые согласия в этом контексте недоступны.
        </Alert>
      )}
      <div className="grid-two">
        {Object.entries(purpose).map(([key, title]) => (
          <section className="card" key={key}>
            <h2>{title}</h2>
            <p>
              {key === "photo"
                ? "Необязательная цель. Основная карточка может работать при другом соответствующем основании."
                : "Основание и актуальные полномочия проверяются отдельно."}
            </p>
            <p>
              Обработка сейчас:{" "}
              {c.processing[key]
                ? "разрешена действующим основанием"
                : "не разрешена"}
            </p>
            {c.consents
              .filter((r) => r.purpose === key)
              .slice(0, 1)
              .map((r) => (
                <p key={r.id}>
                  <Badge>{status[r.effective_status]}</Badge> · версия{" "}
                  {r.document_version}
                </p>
              ))}
            {c.documents
              .filter((d) => d.purpose === key)
              .map((d) => (
                <Button key={d.id} variant="outline" onClick={() => setDoc(d)}>
                  Ознакомиться с документом · {d.version}
                </Button>
              ))}
            {!c.documents.some((d) => d.purpose === key) && (
              <p>
                Действующий документ для предоставления согласия отсутствует.
                Обратитесь к оператору.
              </p>
            )}
          </section>
        ))}
      </div>
      <section className="card">
        <h2>История согласий</h2>
        <DataList
          items={c.consents.map((r) => ({
            id: r.id,
            label: (
              <>
                <strong>{purpose[r.purpose] ?? r.purpose}</strong>
                <p>
                  {status[r.effective_status]} · документ {r.document_version}
                </p>
                <p>
                  Предоставил: {r.representative_name} · {date(r.created_at)}
                </p>
                {r.review_at && (
                  <p>Перепроверка полномочий/согласия до {date(r.review_at)}</p>
                )}
                {r.expires_at && <p>Срок согласия до {date(r.expires_at)}</p>}
                {r.source === "players" && (
                  <p>Первоначальная запись согласия</p>
                )}
                {r.revoked_at && <p>Отозвано {date(r.revoked_at)}</p>}
              </>
            ),
            action: (
              <div className="actions">
                {r.document_id ? (
                  <Button
                    variant="outline"
                    onClick={() => setHistorical(r.document_id!)}
                  >
                    Прочитать предоставленную версию
                  </Button>
                ) : (
                  <p>
                    Исторический текст документа не зарегистрирован оператором.
                  </p>
                )}
                {r.source === "players" &&
                  !r.can_revoke &&
                  r.effective_status !== "revoked" && (
                    <p>
                      Согласие связано с несколькими контекстами. Для
                      согласованного отзыва{" "}
                      <Link to="/parent/settings">
                        отправьте обращение оператору
                      </Link>
                      .
                    </p>
                  )}
                {r.can_revoke && (
                  <Button
                    variant="outline"
                    onClick={() => {
                      revoke.reset();
                      setWithdraw(r);
                    }}
                  >
                    Отозвать согласие
                  </Button>
                )}
              </div>
            ),
          }))}
        />
      </section>
      {doc && (
        <DocumentDialog
          doc={doc}
          evidenceId={evidenceId!}
          onClose={() => setDoc(null)}
          canAccept={c.policy_ready && c.can_accept}
        />
      )}
      {historical && (
        <HistoricalDocument
          id={historical}
          evidenceId={evidenceId!}
          onClose={() => setHistorical("")}
        />
      )}
      <Confirm
        open={!!withdraw}
        onClose={() => setWithdraw(null)}
        title="Отозвать согласие для выбранной цели?"
        pending={revoke.isPending}
        onConfirm={() => {
          if (withdraw && !lock.current) {
            lock.current = true;
            revoke.mutate(withdraw);
          }
        }}
      >
        <p>
          Обработка по этому согласию прекратится. При наличии другого законного
          основания она может продолжаться. Просмотр по связи доступа, удаление
          аккаунта и юридическое обращение оформляются отдельно.
        </p>
        {revoke.error && <Alert>{revoke.error.message}</Alert>}
      </Confirm>
      <Link to="/parent/access">Отдельно управлять просмотром карточки</Link>
    </>
  );
}
export function PrivacyLinks() {
  const query = usePrivateData<Subject[]>(
    "parent",
    "parent/privacy-contexts",
    true,
    true,
  );
  return (
    <section className="card">
      <h2>Полномочия и разрешения по детям</h2>
      <p>
        Собственные согласия и обращения доступны при действующих полномочиях, в
        том числе после отказа от просмотра.
      </p>
      {query.error ? (
        <ErrorState error={query.error} retry={() => void query.refetch()} />
      ) : query.isPending ? (
        <Skeleton />
      ) : (
        <DataList
          items={(query.data ?? []).map((s) => ({
            id: s.id,
            label: (
              <>
                {s.label}
                <p>Полномочия до {date(s.evidence_expires_at)}</p>
              </>
            ),
            action: (
              <Link to={`/parent/privacy/${s.id}`}>Согласия и история</Link>
            ),
          }))}
        />
      )}
      <Link to="/parent/access">Доступ и отказ от просмотра</Link>
    </section>
  );
}
const kinds: Record<string, string> = {
  access: "Предоставить информацию",
  rectify: "Исправить данные",
  erase: "Рассмотреть удаление данных",
  stop: "Прекратить обработку",
};
export function PrivacyRequests({ user, role }: { user: User; role: Role }) {
  const qc = useQueryClient();
  const subjects = usePrivateData<Subject[]>(
    role,
    "parent/privacy-contexts",
    role === "parent",
    true,
  );
  const records = usePrivateData<
    {
      id: string;
      subject_id: string;
      kind: string;
      details: string;
      status: string;
      due_at: string;
      policy_version: string;
      result: string;
    }[]
  >(role, "me/data-subject-requests", true, true);
  return (
    <section className="card">
      <h2>Обращение оператору</h2>
      <p>
        Укажите необходимые изменения или запрос. Не добавляйте документы и
        данные других детей. Обращение не выполняет удаление автоматически:
        оператор проверит основания и ответит в срок по своему регламенту.
      </p>
      {subjects.error && role === "parent" && (
        <ErrorState
          error={subjects.error}
          retry={() => void subjects.refetch()}
        />
      )}
      <ApiForm
        path="me/data-subject-requests"
        fields={[
          {
            name: "subject_id",
            label: "Кого касается обращение",
            options: [
              { value: user.id, label: "Мой аккаунт" },
              ...(subjects.data ?? []).map((s) => ({
                value: s.player_id,
                label: s.label,
              })),
            ],
          },
          {
            name: "kind",
            label: "Вид обращения",
            options: Object.entries(kinds).map(([value, label]) => ({
              value,
              label,
            })),
          },
          {
            name: "details",
            label: "Описание обращения (необязательно)",
            multiline: true,
            required: false,
          },
        ]}
        submit="Отправить обращение"
        onSuccess={() => void qc.invalidateQueries({ queryKey: [role] })}
      />
      <h3>Мои обращения</h3>
      {records.error ? (
        <ErrorState
          error={records.error}
          retry={() => void records.refetch()}
        />
      ) : records.isPending ? (
        <Skeleton />
      ) : (
        <DataList
          items={(records.data ?? []).map((r) => ({
            id: r.id,
            label: (
              <>
                {kinds[r.kind]} ·{" "}
                {r.status === "pending"
                  ? "Ожидает рассмотрения"
                  : "Рассмотрено"}
                <p>
                  Ответ до {date(r.due_at)} · регламент {r.policy_version}
                </p>
                {r.details && <p>{r.details}</p>}
                {r.result && <p>Ответ: {r.result}</p>}
              </>
            ),
          }))}
        />
      )}
    </section>
  );
}
function PublishedSummary({ grant }: { grant: Grant }) {
  const query = usePrivateData<Assessment[]>(
    "parent",
    `parent/players/${grant.player_id}/progress?team_id=${grant.team_id}`,
    grant.effective_scope.includes("assessments"),
    true,
  );
  if (!grant.effective_scope.includes("assessments"))
    return <p>Просмотр оценок не входит в текущий объём доступа.</p>;
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (query.isPending) return <Skeleton />;
  const latest = [...(query.data ?? [])].sort((a, b) =>
    b.tested_on.localeCompare(a.tested_on),
  )[0];
  return latest ? (
    <>
      <h3>Последняя опубликованная оценка</h3>
      <p>
        {latest.tested_on} · {latest.author_name} · {latest.methodology_name} /{" "}
        {latest.version_label}
      </p>
      <Link
        to={`/parent/children/${grant.player_id}/assessments/${latest.id}?team_id=${grant.team_id}`}
      >
        Прочитать опубликованную оценку
      </Link>
      <p>Текущих опубликованных записей: {query.data?.length ?? 0}</p>
      <Link
        to={`/parent/children/${grant.player_id}/assessments?team_id=${grant.team_id}`}
      >
        История и графики
      </Link>
    </>
  ) : (
    <p>Опубликованных оценок пока нет.</p>
  );
}
export function ParentHome() {
  const query = usePrivateData<Grant[]>("parent", "me/children", true, true);
  const [chosen, setChosen] = useState("");
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  if (query.isPending) return <Skeleton />;
  const rows = query.data ?? [];
  const active = rows.find((g) => g.id === chosen) ?? rows[0];
  return (
    <>
      <h1>Развитие моего ребёнка</h1>
      {active ? (
        <>
          <Field label="Выберите разрешённого ребёнка">
            <Select
              value={active.id}
              onChange={(e) => setChosen(e.target.value)}
            >
              {rows.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.child_name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid-two">
            <section className="card" key={active.id}>
              <h2>{active.child_name}</h2>
              <p>
                Доступ подтверждён сервером; отображаются только разрешённые
                разделы.
              </p>
              {active.effective_scope.includes("profile") && (
                <Link
                  to={`/parent/children/${active.player_id}?team_id=${active.team_id}`}
                >
                  Открыть разрешённую карточку
                </Link>
              )}
              <p>
                <Link to="/parent/access">
                  Запросить доступ к другому ребёнку
                </Link>
              </p>
            </section>
            <section className="card">
              <PublishedSummary key={active.id} grant={active} />
            </section>
          </div>
        </>
      ) : (
        <section className="card">
          <h2>Начните с доступа к ребёнку</h2>
          <p>После проверки полномочий здесь появятся разрешённые карточки.</p>
          <Link to="/parent/access">Отправить запрос тренеру</Link>
        </section>
      )}
      <Link to="/parent/children">Все разрешённые дети</Link>
      <PrivacyLinks />
    </>
  );
}
