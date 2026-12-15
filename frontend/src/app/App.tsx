import { useEffect, useState } from "react";
import {
  Link,
  Navigate,
  NavLink,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api, ApiError, forgetCsrf, type User, type Role } from "../shared/api";
import { useContext } from "./context";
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
const loginSchema = z.object({
  email: z.email("Введите корректный email"),
  password: z.string().min(1, "Введите пароль"),
});
function Login() {
  const qc = useQueryClient();
  const form = useForm<z.infer<typeof loginSchema>>({
    resolver: zodResolver(loginSchema),
  });
  const mutation = useMutation({
    mutationFn: (data: z.infer<typeof loginSchema>) =>
      api<User>("auth/login", { method: "POST", body: JSON.stringify(data) }),
    onSuccess: (user) => {
      forgetCsrf();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      qc.setQueryData(["session"], user);
    },
    onError: (error) => {
      if (error instanceof ApiError)
        for (const [field, messages] of Object.entries(error.fields)) {
          if (field === "email" || field === "password")
            form.setError(field, { message: String(messages) });
        }
    },
  });
  return (
    <main id="main" className="auth card">
      <p className="brand">FOOTBY</p>
      <h1>Вход в кабинет</h1>
      <p>Команды, развитие и безопасный доступ к данным.</p>
      <form
        onSubmit={form.handleSubmit((data) => {
          if (!mutation.isPending) mutation.mutate(data);
        })}
      >
        <Field label="Email" error={form.formState.errors.email?.message}>
          <Input
            type="email"
            autoComplete="username"
            {...form.register("email")}
          />
        </Field>
        <Field label="Пароль" error={form.formState.errors.password?.message}>
          <Input
            type="password"
            autoComplete="current-password"
            {...form.register("password")}
          />
        </Field>
        {mutation.error && <Alert>{mutation.error.message}</Alert>}
        <Button disabled={mutation.isPending}>
          {mutation.isPending ? "Входим…" : "Войти"}
        </Button>
      </form>
    </main>
  );
}
function Resource({
  path,
  label,
  role,
}: {
  path: string;
  label: string;
  role: Role;
}) {
  const [denied, setDenied] = useState<Error | null>(null);
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: [role, path],
    queryFn: ({ signal }) => api<unknown>(path, { signal }),
    retry: false,
    enabled: !denied,
    refetchInterval: 30000,
  });
  useEffect(() => {
    if (
      query.error instanceof ApiError &&
      [401, 403, 404].includes(query.error.status)
    ) {
      setDenied(query.error);
      void qc.cancelQueries();
      qc.removeQueries({
        predicate: (q) => q.queryKey[0] !== "session",
      });
      void qc.invalidateQueries({ queryKey: ["session"] });
    }
  }, [query.error, qc, path]);
  useEffect(() => setDenied(null), [path]);
  if (denied) return <Alert>{denied.message}</Alert>;
  if (query.isPending) return <Skeleton />;
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  const result = query.data;
  const records = Array.isArray(result)
    ? result
    : result &&
        typeof result === "object" &&
        "results" in result &&
        Array.isArray(result.results)
      ? result.results
      : [];
  return (
    <section className="card">
      <h2>{label}</h2>
      <DataList
        items={records.map(
          (
            item: {
              id: string;
              name?: string;
              title?: string;
            },
            i,
          ) => ({
            id: String(item.id ?? i),
            label: item.name ?? item.title ?? "Доступная запись",
          }),
        )}
      />
    </section>
  );
}
function Workspace({ user, role }: { user: User; role: Role }) {
  const context = useContext();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const change = useMutation({
    mutationFn: (next: Role) =>
      api("me/role-context", {
        method: "POST",
        body: JSON.stringify({ role: next }),
      }),
    onSuccess: async (_, next) => {
      await qc.cancelQueries();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      context.setRole(next);
      navigate("/", { replace: true });
    },
  });
  const logout = useMutation({
    mutationFn: () => api("auth/logout", { method: "POST" }),
    onSuccess: async () => {
      await qc.cancelQueries();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      forgetCsrf();
      qc.setQueryData(["session"], null);
      setConfirm(false);
    },
  });
  const base = "/" + role;
  return (
    <div className="workspace">
      <header className="greeting">
        <p className="eyebrow">
          КАБИНЕТ {role === "coach" ? "ТРЕНЕРА" : "РОДИТЕЛЯ"}
        </p>
        <h1>Добрый день{user.first_name ? ", " + user.first_name : ""}</h1>
        <p>Ваше рабочее пространство FootBY</p>
      </header>
      <nav className="card navigation" aria-label="Основная навигация">
        <div className="nav-top">
          <Link className="brand" to={base}>
            FOOTBY
          </Link>
          <Badge>{role === "coach" ? "Тренер" : "Родитель"}</Badge>
        </div>
        <div className="nav-links">
          {[
            ["", "Главная"],
            [
              role === "coach" ? "teams" : "children",
              role === "coach" ? "Команды" : "Ребёнок",
            ],
            ["access", "Доступы"],
            ["notifications", "Уведомления"],
            ["settings", "Настройки"],
          ].map(([path, label]) => (
            <NavLink key={path} to={base + (path ? "/" + path : "")} end>
              {label}
            </NavLink>
          ))}
        </div>
      </nav>
      <main id="main" tabIndex={-1}>
        {change.error && <Alert>{change.error.message}</Alert>}
        <Routes>
          <Route
            index
            element={
              <section className="card">
                <h2>
                  Начните с {role === "coach" ? "команды" : "доступа к ребёнку"}
                </h2>
                <p>
                  {role === "coach"
                    ? "Откройте список ваших команд."
                    : "Доступные карточки появляются после проверки полномочий."}
                </p>
                <Link
                  className="button primary"
                  to={base + (role === "coach" ? "/teams" : "/children")}
                >
                  {role === "coach" ? "Мои команды" : "Доступные дети"}
                </Link>
              </section>
            }
          />
          <Route
            path="teams"
            element={
              role === "coach" ? (
                <Resource role={role} path="teams" label="Команды" />
              ) : (
                <Denied />
              )
            }
          />
          <Route
            path="children"
            element={
              role === "parent" ? (
                <Resource
                  role={role}
                  path="me/children"
                  label="Доступные дети"
                />
              ) : (
                <Denied />
              )
            }
          />
          <Route
            path="access"
            element={
              <Resource role={role} path="access-requests" label="Доступы" />
            }
          />
          <Route
            path="notifications"
            element={
              <Resource
                role={role}
                path="access-notifications"
                label="Уведомления"
              />
            }
          />
          <Route
            path="settings"
            element={
              <section className="card">
                <h2>Настройки</h2>
                <Field label="Рабочее пространство">
                  <Select
                    value={role}
                    disabled={change.isPending}
                    onChange={(event) =>
                      change.mutate(event.target.value as Role)
                    }
                  >
                    {user.roles.map((item) => (
                      <option key={item} value={item}>
                        {item === "coach" ? "Тренер" : "Родитель"}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Button variant="outline" onClick={() => setConfirm(true)}>
                  Выйти
                </Button>
                {logout.error && <Alert>{logout.error.message}</Alert>}
              </section>
            }
          />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      <Confirm
        title="Выйти из аккаунта?"
        open={confirm}
        onClose={() => setConfirm(false)}
        onConfirm={() => {
          if (!logout.isPending) logout.mutate();
        }}
        pending={logout.isPending}
      >
        <p>Сессия будет завершена, загруженные данные очищены.</p>
      </Confirm>
      <footer>FootBY · Развитие начинается с внимания</footer>
    </div>
  );
}
function Denied() {
  return (
    <section className="card">
      <h1>Доступ недоступен или отозван</h1>
      <p>Выберите разрешённое рабочее пространство.</p>
      <Link to="/">На главную</Link>
    </section>
  );
}
function NotFound() {
  return (
    <section className="card">
      <h1>Страница не найдена</h1>
      <Link to="/">На главную</Link>
    </section>
  );
}
export function App() {
  const qc = useQueryClient();
  const location = useLocation();
  const context = useContext();
  const [online, setOnline] = useState(navigator.onLine);
  const session = useQuery({
    queryKey: ["session"],
    queryFn: async ({ signal }) => {
      try {
        return await api<User>("me", { signal });
      } catch (error) {
        if (error instanceof ApiError && [401, 403].includes(error.status))
          return null;
        throw error;
      }
    },
    refetchInterval: 30000,
  });
  useEffect(() => {
    const off = () => {
      void qc.cancelQueries();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      qc.setQueryData(["session"], null);
      setOnline(false);
    };
    const on = () => {
      setOnline(true);
      void qc.invalidateQueries();
    };
    window.addEventListener("offline", off);
    window.addEventListener("online", on);
    return () => {
      window.removeEventListener("offline", off);
      window.removeEventListener("online", on);
    };
  }, [qc]);
  useEffect(() => {
    document.querySelector<HTMLElement>("#main")?.focus();
  }, [location.pathname, qc]);
  if (!online)
    return (
      <main id="main" className="card auth">
        <h1>Нет подключения</h1>
        <p>Для безопасного просмотра данных подключитесь к интернету.</p>
        <Button
          onClick={() => {
            if (navigator.onLine) {
              setOnline(true);
              void qc.invalidateQueries();
            }
          }}
        >
          Повторить
        </Button>
      </main>
    );
  if (session.isPending)
    return (
      <main className="auth">
        <Skeleton />
      </main>
    );
  if (session.error)
    return (
      <main className="auth">
        <ErrorState
          error={session.error}
          retry={() => void session.refetch()}
        />
      </main>
    );
  if (!session.data) return <Login />;
  const user = session.data;
  const preferred = user.roles.includes(context.role)
    ? context.role
    : user.roles[0];
  if (!preferred)
    return (
      <main className="card auth">
        <h1>Выберите роль</h1>
        <Empty>Для работы в кабинете добавьте роль в аккаунт.</Empty>
      </main>
    );
  return (
    <>
      <a className="skip" href="#main">
        К содержимому
      </a>
      <Routes>
        <Route path="/" element={<Navigate to={"/" + preferred} replace />} />
        <Route
          path="/login"
          element={<Navigate to={"/" + preferred} replace />}
        />
        {(["coach", "parent"] as Role[]).map((role) => (
          <Route
            key={role}
            path={"/" + role + "/*"}
            element={
              user.roles.includes(role) && preferred === role ? (
                <Workspace user={user} role={role} />
              ) : (
                <Denied />
              )
            }
          />
        ))}
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  );
}
