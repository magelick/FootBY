import {
  ParentHome,
  PrivacyLinks,
  PrivacyRequests,
  ConsentPage,
} from "../features/privacy";
import {
  AccessRequests,
  PlayerAccess,
  ParentChildren,
  ParentCardPage,
  AcceptParentInvitation,
} from "../features/access";
import {
  AssessmentPage,
  CoachAssessmentHistory,
  ParentAssessmentHistory,
} from "../features/assessments";
import {
  PlayerCreate,
  PlayerCardPage,
  PlayerDraftPage,
} from "../features/players";
import { CoachInbox, CoachDecision, TeamCoaches } from "../features/coaches";
import { TeamsList, TeamDetail, CoachDashboard } from "../features/teams";
import { AuthPanel, RolePicker } from "../features/auth";
import { ProfileSettings } from "../features/profile";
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
import { api, ApiError, forgetCsrf, type User, type Role } from "../shared/api";
import { useContext } from "./context";
import {
  Alert,
  Badge,
  Button,
  Confirm,
  DataList,
  ErrorState,
  Field,
  Select,
  Skeleton,
} from "../shared/ui";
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
      qc.getMutationCache().clear();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      qc.setQueryData(["session"], { ...user, role_context: next });
      context.selectTeam(null);
      context.setRole(next);
      navigate("/", { replace: true });
    },
  });
  const logout = useMutation({
    mutationFn: () => api("auth/logout", { method: "POST" }),
    onSuccess: async () => {
      await qc.cancelQueries();
      qc.getMutationCache().clear();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      context.selectTeam(null);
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
            ...(role === "coach" ? [["invitations", "Тренеры"]] : []),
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
            path="teams/:teamId/players/:playerId/access"
            element={role === "coach" ? <PlayerAccess /> : <Denied />}
          />
          <Route
            path="children/:playerId"
            element={role === "parent" ? <ParentCardPage /> : <Denied />}
          />
          <Route
            path="teams/:teamId/players/:playerId/assessments"
            element={role === "coach" ? <CoachAssessmentHistory /> : <Denied />}
          />
          <Route
            path="teams/:teamId/players/:playerId/assessments/new"
            element={
              role === "coach" ? <AssessmentPage mode="new" /> : <Denied />
            }
          />
          <Route
            path="teams/:teamId/players/:playerId/assessments/:assessmentId"
            element={role === "coach" ? <AssessmentPage /> : <Denied />}
          />
          <Route
            path="teams/:teamId/players/:playerId/assessments/:assessmentId/correct"
            element={
              role === "coach" ? <AssessmentPage mode="correct" /> : <Denied />
            }
          />
          <Route
            path="children/:playerId/assessments"
            element={
              role === "parent" ? <ParentAssessmentHistory /> : <Denied />
            }
          />
          <Route
            path="children/:playerId/assessments/:assessmentId"
            element={
              role === "parent" ? <AssessmentPage role="parent" /> : <Denied />
            }
          />

          <Route
            path="drafts/:draftId"
            element={role === "coach" ? <PlayerDraftPage /> : <Denied />}
          />
          <Route
            path="teams/:teamId/players/:playerId/edit"
            element={role === "coach" ? <PlayerCardPage edit /> : <Denied />}
          />
          <Route
            path="invitations"
            element={role === "coach" ? <CoachInbox /> : <Denied />}
          />
          <Route
            path="invitations/:lifecycleId"
            element={
              role === "coach" ? (
                <CoachDecision kind="invitations" />
              ) : (
                <Denied />
              )
            }
          />
          <Route
            path="transfers/:lifecycleId"
            element={
              role === "coach" ? <CoachDecision kind="transfers" /> : <Denied />
            }
          />
          <Route
            path="teams/:teamId/coaches"
            element={role === "coach" ? <TeamCoaches /> : <Denied />}
          />
          <Route
            index
            element={role === "coach" ? <CoachDashboard /> : <ParentHome />}
          />
          <Route
            path="teams/:teamId"
            element={role === "coach" ? <TeamDetail /> : <Denied />}
          />
          <Route
            path="teams/:teamId/players/new"
            element={role === "coach" ? <PlayerCreate /> : <Denied />}
          />
          <Route
            path="teams/:teamId/players/:playerId"
            element={role === "coach" ? <PlayerCardPage /> : <Denied />}
          />
          <Route
            path="teams"
            element={role === "coach" ? <TeamsList /> : <Denied />}
          />
          <Route
            path="privacy"
            element={role === "parent" ? <PrivacyLinks /> : <Denied />}
          />
          <Route
            path="privacy/:evidenceId"
            element={role === "parent" ? <ConsentPage /> : <Denied />}
          />
          <Route
            path="children"
            element={role === "parent" ? <ParentChildren /> : <Denied />}
          />
          <Route
            path="access"
            element={<AccessRequests role={role} user={user} />}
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
                <div className="grid-two">
                  <ProfileSettings user={user} role={role} />
                  {role === "parent" && <PrivacyLinks />}
                  <PrivacyRequests user={user} role={role} />
                </div>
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
  const navigate = useNavigate();
  const [online, setOnline] = useState(navigator.onLine);
  const [invitationToken, setInvitationToken] = useState(() =>
    navigator.onLine && location.pathname === "/parent-invitations"
      ? (new URLSearchParams(location.hash.slice(1)).get("token") ?? "")
      : "",
  );
  useEffect(() => {
    if (location.pathname === "/parent-invitations" && location.hash) {
      setInvitationToken(
        online && navigator.onLine
          ? (new URLSearchParams(location.hash.slice(1)).get("token") ?? "")
          : "",
      );
      navigate(location.pathname, { replace: true });
    } else if (!online || location.pathname !== "/parent-invitations")
      setInvitationToken("");
  }, [location.pathname, location.hash, navigate, online]);
  useEffect(() => {
    if (!invitationToken) return;
    const timer = window.setTimeout(
      () => setInvitationToken(""),
      5 * 60 * 1000,
    );
    return () => window.clearTimeout(timer);
  }, [invitationToken]);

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
      qc.getMutationCache().clear();
      forgetCsrf();
      setInvitationToken("");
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
  if (!session.data) return <AuthPanel key={location.pathname} />;
  const user = session.data;
  if (location.pathname === "/parent-invitations")
    return (
      <AcceptParentInvitation
        token={invitationToken}
        clear={() => setInvitationToken("")}
        user={user}
      />
    );
  if (location.pathname.startsWith("/auth/"))
    return <AuthPanel key={location.pathname} user={user} />;
  const preferred =
    user.role_context && user.roles.includes(user.role_context)
      ? user.role_context
      : user.roles.includes(context.role)
        ? context.role
        : user.roles[0];
  if (!preferred)
    return (
      <main className="card auth">
        <RolePicker user={user} />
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
