import { useContext } from "../app/context";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiForm, RolePicker } from "./auth";
import { api, forgetCsrf, type User, type Role } from "../shared/api";
import {
  Alert,
  Button,
  Confirm,
  ErrorState,
  Skeleton,
  DataList,
} from "../shared/ui";
type Profile = {
  first_name: string;
  last_name: string;
  email: string;
  contact: string;
  education: string;
  has_photo: boolean;
  search_visible: boolean;
};
type Impact = {
  impact: {
    ready: boolean;
    blocker?: string;
    teams: { id: string; name: string; role: string; consequence: string }[];
    parent_access_ends?: number;
  };
  consequences: string;
};
function Avatar({ version }: { version: number }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState(false);
  useEffect(() => {
    let objectUrl = "";
    let disposed = false;
    const controller = new AbortController();
    fetch("/api/v1/me/photo", {
      credentials: "same-origin",
      cache: "no-store",
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) throw new Error();
        return response.blob();
      })
      .then((blob) => {
        if (disposed) return;
        objectUrl = URL.createObjectURL(blob);
        if (!disposed) setUrl(objectUrl);
      })
      .catch(() => {
        if (!disposed) setError(true);
      });
    return () => {
      disposed = true;
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [version]);
  return error ? (
    <Alert>Фото недоступно.</Alert>
  ) : url ? (
    <img className="profile-photo" alt="Ваше фото" src={url} />
  ) : (
    <Skeleton />
  );
}
export function ProfileSettings({
  user,
  role = user.role_context ?? user.roles[0] ?? "parent",
}: {
  user: User;
  role?: Role;
}) {
  const qc = useQueryClient();
  const [saved, setSaved] = useState(false);
  const [emailSent, setEmailSent] = useState(false);
  const [version, setVersion] = useState(0);
  const [uploadError, setUploadError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [impactOpen, setImpactOpen] = useState(false);
  const profile = useQuery({
    queryKey: ["profile", role],
    queryFn: ({ signal }) =>
      api<Profile>(`me/profile?role=${role}`, { signal }),
  });
  const impact = useQuery({
    queryKey: ["deletion-impact"],
    queryFn: ({ signal }) => api<Impact>("me/deletion-request", { signal }),
    enabled: impactOpen,
  });
  const deletion = useMutation({
    mutationFn: () =>
      api("me/deletion-request", {
        method: "POST",
        body: JSON.stringify({ confirmed: true }),
      }),
    onError: async () => {
      setConfirm(false);
      await qc.invalidateQueries({ queryKey: ["deletion-impact"] });
    },
    onSuccess: async () => {
      await qc.cancelQueries();
      qc.clear();
      useContext.getState().selectTeam(null);
      forgetCsrf();
      qc.setQueryData(["session"], null);
      window.location.assign("/login?deletion=requested");
    },
  });
  async function upload(file: File | undefined) {
    if (!file || uploading) return;
    setUploadError("");
    if (
      !["image/jpeg", "image/png"].includes(file.type) ||
      file.size > 5 * 1024 * 1024
    ) {
      setUploadError("Выберите JPEG или PNG до 5 МБ.");
      return;
    }
    setUploading(true);
    try {
      const data = new window.FormData();
      data.append("photo", file);
      await api("me/photo", { method: "POST", body: data });
      setVersion((v) => v + 1);
      await qc.invalidateQueries({ queryKey: ["profile"] });
    } catch (error) {
      setUploadError((error as Error).message);
    } finally {
      setUploading(false);
    }
  }
  return (
    <>
      <section className="card">
        <h2>Профиль</h2>
        {profile.isPending ? (
          <Skeleton />
        ) : profile.error ? (
          <ErrorState
            error={profile.error}
            retry={() => void profile.refetch()}
          />
        ) : (
          <>
            <ApiForm
              key={
                profile.data.email +
                profile.data.first_name +
                profile.data.last_name +
                profile.data.contact +
                profile.data.education
              }
              path={`me/profile?role=${role}`}
              method="PATCH"
              fields={[
                { name: "first_name", label: "Имя" },
                { name: "last_name", label: "Фамилия" },
                { name: "contact", label: "Контакт", required: false },
                ...(role === "coach"
                  ? [
                      {
                        name: "education",
                        label: "Образование",
                        required: false,
                      },
                    ]
                  : []),
              ]}
              defaults={{
                first_name: profile.data.first_name,
                last_name: profile.data.last_name,
                contact: profile.data.contact,
                education: profile.data.education,
              }}
              onSuccess={async () => {
                setSaved(true);
                await qc.invalidateQueries({ queryKey: ["profile"] });
                await qc.invalidateQueries({ queryKey: ["session"] });
              }}
            />
            {saved && <p role="status">Профиль сохранён</p>}
            {role === "coach" && (
              <section>
                <h3>Видимость профиля тренера</h3>
                <p>
                  Ваш выбор действует вместе с одобрением оператора справочника.
                </p>
                <ApiForm
                  key={String(profile.data.search_visible)}
                  path="me/profile?role=coach"
                  method="PATCH"
                  fields={[
                    {
                      name: "search_visible",
                      label: "Видимость в поиске родителей",
                      options: [
                        { value: "true", label: "Доступен в поиске" },
                        { value: "false", label: "Скрыт из поиска" },
                      ],
                    },
                  ]}
                  defaults={{
                    search_visible: String(profile.data.search_visible),
                  }}
                  submit="Сохранить видимость"
                  onSuccess={() =>
                    void qc.invalidateQueries({ queryKey: ["profile"] })
                  }
                />
              </section>
            )}
            {role === "coach" && (
              <div>
                {profile.data.has_photo && (
                  <Avatar key={version} version={version} />
                )}
                <label className="field">
                  Фото тренера (JPEG/PNG, до 5 МБ)
                  <input
                    type="file"
                    accept="image/jpeg,image/png"
                    disabled={uploading}
                    onChange={(event) => void upload(event.target.files?.[0])}
                  />
                </label>
                {uploading && <p role="status">Загрузка фото…</p>}
                {uploadError && <Alert>{uploadError}</Alert>}
                {profile.data.has_photo && (
                  <Button
                    variant="outline"
                    disabled={uploading}
                    onClick={async () => {
                      setUploading(true);
                      try {
                        await api("me/photo", { method: "DELETE" });
                        await qc.invalidateQueries({ queryKey: ["profile"] });
                      } catch (error) {
                        setUploadError((error as Error).message);
                      } finally {
                        setUploading(false);
                      }
                    }}
                  >
                    Удалить фото
                  </Button>
                )}
              </div>
            )}
          </>
        )}
      </section>
      <section className="card">
        <h2>Изменить email</h2>
        <p>
          Текущий email: {profile.data?.email ?? user.email}. Изменение вступит
          в силу после подтверждения.
        </p>
        <ApiForm
          path="me/email-change"
          fields={[{ name: "email", label: "Новый email", type: "email" }]}
          submit="Отправить подтверждение"
          onSuccess={() => setEmailSent(true)}
        />
      </section>
      {emailSent && (
        <p role="status">Письмо отправлено. Подтвердите новый email.</p>
      )}
      <RolePicker user={user} />
      <section className="card">
        <h2>Удаление аккаунта</h2>
        <p>
          Данные детей и оценки проходят отдельную процедуру. Сначала
          ознакомьтесь с последствиями по командам.
        </p>
        <Button variant="outline" onClick={() => setImpactOpen(true)}>
          Показать последствия
        </Button>
        {impactOpen &&
          (impact.isPending ? (
            <Skeleton />
          ) : impact.error ? (
            <ErrorState
              error={impact.error}
              retry={() => void impact.refetch()}
            />
          ) : impact.data ? (
            <>
              <p>{impact.data.consequences}</p>
              {!impact.data.impact.ready ? (
                <Alert>
                  Удаление пока недоступно: оператор должен подготовить
                  процедуру обработки и проверить последствия. Пустой список
                  команд не означает отсутствия последствий.
                </Alert>
              ) : (
                <>
                  <DataList
                    items={impact.data.impact.teams.map((team) => ({
                      id: team.id,
                      label: (
                        <>
                          {team.name}:{" "}
                          {team.role === "primary"
                            ? "команда перейдёт в ограниченный режим до проверки хранения; управление автоматически не передаётся"
                            : "ваше членство завершится"}
                        </>
                      ),
                    }))}
                  />
                  <p>
                    Ваших разрешений доступа завершится:{" "}
                    {impact.data.impact.parent_access_ends ?? 0}.
                  </p>
                  <Button
                    variant="destructive"
                    onClick={() => setConfirm(true)}
                  >
                    Запросить удаление аккаунта
                  </Button>
                </>
              )}
            </>
          ) : null)}
        {deletion.error && <Alert>{deletion.error.message}</Alert>}
      </section>
      <Confirm
        title="Запросить удаление аккаунта?"
        open={confirm}
        pending={deletion.isPending}
        onClose={() => setConfirm(false)}
        onConfirm={() => {
          if (impact.data?.impact.ready && !deletion.isPending)
            deletion.mutate();
        }}
      >
        {deletion.error && <Alert>{deletion.error.message}</Alert>}
        <p>
          Сессии и членство завершатся. Команды без главного тренера будут
          ограничены. Карточки детей не удаляются автоматически. Запрос
          передаётся на проверку хранения.
        </p>
      </Confirm>
    </>
  );
}
