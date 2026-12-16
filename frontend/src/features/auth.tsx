import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api, ApiError, forgetCsrf, type User, type Role } from "../shared/api";
import { Alert, Button, Confirm, Field, Input, Select } from "../shared/ui";
import { useContext } from "../app/context";
export type FormField = {
  name: string;
  label: string;
  type?: string;
  required?: boolean;
  min?: number;
  autoComplete?: string;
  minNumber?: number;
  maxNumber?: number;
  options?: { value: string; label: string }[];
  multiline?: boolean;
};
export function ApiForm({
  fields,
  path,
  method = "POST",
  extra = {},
  onSuccess,
  submit = "Сохранить",
  defaults = {},
  confirmation,
}: {
  fields: FormField[];
  path: string;
  method?: string;
  extra?: Record<string, unknown>;
  onSuccess?: (value: unknown) => void;
  submit?: string;
  defaults?: Record<string, string>;
  confirmation?: string;
}) {
  const [prepared, setPrepared] = useState<Record<string, string> | null>(null);
  const lock = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const [visible, setVisible] = useState(false);
  const schema = z.object(
    Object.fromEntries(
      fields.map((field) => [
        field.name,
        field.type === "email"
          ? z.email("Введите корректный email")
          : z
              .string()
              .min(
                field.min ?? (field.required === false ? 0 : 1),
                field.min
                  ? "Используйте не менее " + field.min + " символов"
                  : "Заполните поле",
              )
              .refine((value) => {
                if (value === "" && field.required === false) return true;
                if (field.type === "number")
                  return (
                    Number.isInteger(Number(value)) &&
                    Number(value) >= (field.minNumber ?? -Infinity) &&
                    Number(value) <= (field.maxNumber ?? Infinity)
                  );
                return (
                  !field.options ||
                  field.options.some((option) => option.value === value)
                );
              }, "Проверьте значение"),
      ]),
    ),
  );
  const form = useForm<Record<string, string>>({
    resolver: zodResolver(schema),
    defaultValues: {
      ...Object.fromEntries(fields.map((field) => [field.name, ""])),
      ...defaults,
    },
  });
  const mutation = useMutation({
    mutationFn: (data: Record<string, string>) =>
      api(path, {
        method,
        body: JSON.stringify({
          ...Object.fromEntries(
            Object.entries(data).map(([name, value]) => [
              name,
              fields.find((field) => field.name === name)?.type === "number"
                ? value === ""
                  ? null
                  : Number(value)
                : value,
            ]),
          ),
          ...extra,
        }),
      }),
    onSuccess: (value) => {
      setPrepared(null);
      if (mounted.current) return onSuccess?.(value);
    },
    onError: (error) => {
      if (error instanceof ApiError)
        for (const [field, messages] of Object.entries(error.fields)) {
          if (fields.some((item) => item.name === field))
            form.setError(field, { message: String(messages) });
        }
    },
    onSettled: () => {
      lock.current = false;
    },
  });
  return (
    <>
      <form
        noValidate
        onSubmit={form.handleSubmit((data) => {
          if (lock.current) return;
          if (confirmation) {
            setPrepared(data);
            return;
          }
          lock.current = true;
          mutation.mutate(data);
        })}
      >
        {fields.map((field) => (
          <Field
            key={field.name}
            label={field.label}
            error={form.formState.errors[field.name]?.message}
          >
            {field.options ? (
              <Select {...form.register(field.name)}>
                <option value="">Выберите</option>
                {field.options.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            ) : field.multiline ? (
              <textarea
                className="input"
                rows={4}
                {...form.register(field.name)}
              />
            ) : (
              <Input
                {...form.register(field.name)}
                type={
                  field.type === "password" && visible
                    ? "text"
                    : (field.type ?? "text")
                }
                min={field.minNumber}
                max={field.maxNumber}
                autoComplete={
                  field.name === "password"
                    ? "current-password"
                    : field.name === "email"
                      ? "email"
                      : undefined
                }
                aria-invalid={Boolean(form.formState.errors[field.name])}
              />
            )}
          </Field>
        ))}
        {fields.some((field) => field.type === "password") && (
          <Button
            type="button"
            variant="outline"
            aria-pressed={visible}
            onClick={() => setVisible(!visible)}
          >
            {visible ? "Скрыть пароль" : "Показать пароль"}
          </Button>
        )}
        {mutation.error && (
          <Alert>
            {mutation.error instanceof ApiError &&
            mutation.error.fields.credentials
              ? "Проверьте email, пароль и подтверждение почты."
              : mutation.error.message}
          </Alert>
        )}
        <Button disabled={mutation.isPending || form.formState.isSubmitting}>
          {mutation.isPending ? "Выполняется…" : submit}
        </Button>
      </form>
      <Confirm
        open={prepared !== null}
        onClose={() => {
          if (!lock.current) setPrepared(null);
        }}
        title="Подтвердите намерение"
        pending={mutation.isPending}
        onConfirm={() => {
          if (prepared && !lock.current) {
            lock.current = true;
            mutation.mutate(prepared);
          }
        }}
      >
        <p>{confirmation}</p>
        {mutation.error && <Alert>{mutation.error.message}</Alert>}
      </Confirm>
    </>
  );
}
const email: FormField = { name: "email", label: "Email", type: "email" };
const password: FormField = {
  name: "password",
  label: "Пароль",
  type: "password",
};
const modes: Record<
  string,
  {
    title: string;
    path: string;
    fields: FormField[];
    token?: boolean;
    done?: string;
  }
> = {
  login: {
    title: "Вход в кабинет",
    path: "auth/login",
    fields: [email, password],
  },
  register: {
    title: "Регистрация",
    path: "auth/register",
    fields: [
      { name: "first_name", label: "Имя" },
      { name: "last_name", label: "Фамилия" },
      email,
      { ...password, min: 8, autoComplete: "new-password" },
    ],
    done: "Проверьте почту и подтвердите email. До подтверждения вход ограничен.",
  },
  resend: {
    title: "Повторное письмо",
    path: "auth/resend-verification",
    fields: [email],
    done: "Если подтверждение требуется, письмо будет отправлено. Повторная отправка доступна не чаще раза в минуту.",
  },
  "reset-request": {
    title: "Восстановление пароля",
    path: "auth/password-reset",
    fields: [email],
    done: "Если аккаунт существует, письмо со ссылкой отправлено.",
  },
  reset: {
    title: "Новый пароль",
    path: "auth/password-reset/confirm",
    fields: [{ ...password, min: 8, autoComplete: "new-password" }],
    token: true,
    done: "Пароль изменён. Войдите с новым паролем.",
  },
  verify: {
    title: "Подтверждение email",
    path: "auth/verify-email",
    fields: [],
    token: true,
    done: "Email подтверждён. Теперь можно войти.",
  },
  "email-change": {
    title: "Подтверждение нового email",
    path: "me/email-change/confirm",
    fields: [],
    token: true,
    done: "Email изменён.",
  },
};
export function AuthPanel({ user }: { user?: User }) {
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const requested = location.pathname.split("/")[2] ?? "login";
  const mode = modes[requested] ? requested : "login";
  const config = modes[mode];
  const [token, setToken] = useState(() =>
    location.pathname.startsWith("/auth/")
      ? (new URLSearchParams(location.hash.slice(1)).get("token") ?? "")
      : "",
  );
  const [done, setDone] = useState("");
  useEffect(() => {
    if (location.hash && location.pathname.startsWith("/auth/")) {
      setToken(new URLSearchParams(location.hash.slice(1)).get("token") ?? "");
      setDone("");
      navigate(location.pathname + location.search, { replace: true });
    }
  }, [location.hash, location.pathname, location.search, navigate]);
  if (location.pathname === "/auth/external") {
    const error = new URLSearchParams(location.search).get("error");
    return (
      <main className="card auth">
        <h1>Внешний вход</h1>
        <Alert>
          {error === "cancelled"
            ? "Вход отменён. Можно войти по email."
            : error === "conflict"
              ? "Подтвердите владение аккаунтом: войдите по email и паролю. Автоматическая привязка не выполняется."
              : "Внешний провайдер пока недоступен."}
        </Alert>
        <Link to="/login">Войти по email</Link>
      </main>
    );
  }
  const complete = async (value: unknown) => {
    qc.getMutationCache().clear();
    if (mode === "login") {
      useContext.getState().selectTeam(null);
      forgetCsrf();
      await qc.cancelQueries();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      qc.setQueryData(["session"], value as User);
      const destination =
        location.pathname === "/parent-invitations" ||
        /^\/coach\/(invitations|transfers)\/[0-9a-f-]{36}$/i.test(
          location.pathname,
        )
          ? location.pathname
          : "/";
      navigate(destination);
    } else {
      setDone(config.done ?? "Готово");
      if (mode === "email-change") {
        await qc.invalidateQueries({ queryKey: ["session"] });
        await qc.invalidateQueries({ queryKey: ["profile"] });
      }
    }
  };
  return (
    <main id="main" className="card auth">
      <Link to="/" className="brand">
        FOOTBY
      </Link>
      <h1>{config.title}</h1>
      {new URLSearchParams(location.search).get("deletion") === "requested" && (
        <p role="status">
          Запрос на удаление зарегистрирован. Доступ к аккаунту прекращён;
          данные детей проходят отдельную проверку хранения.
        </p>
      )}
      {done ? (
        <p role="status">{done}</p>
      ) : config.token && !token ? (
        <Alert>
          Откройте одноразовую ссылку из письма. Если срок истёк, запросите
          новую.
        </Alert>
      ) : mode === "email-change" && !user ? (
        <Alert>
          Войдите в нужный аккаунт и снова откройте ссылку из письма.
        </Alert>
      ) : (
        <ApiForm
          fields={config.fields}
          path={config.path}
          extra={config.token ? { token } : {}}
          onSuccess={complete}
          submit={
            mode === "login"
              ? "Войти"
              : mode === "register"
                ? "Зарегистрироваться"
                : "Подтвердить"
          }
        />
      )}
      <div className="actions">
        <Link to="/auth/login">Вход</Link>
        <Link to="/auth/register">Регистрация</Link>
        <Link to="/auth/reset-request">Забыли пароль?</Link>
        <Link to="/auth/resend">Повторить письмо</Link>
      </div>
      {mode === "register" && (
        <p>
          Пароль: не менее 8 символов. Избегайте распространённых паролей и
          личных данных.
        </p>
      )}
    </main>
  );
}
export function RolePicker({ user }: { user: User }) {
  const qc = useQueryClient();
  const context = useContext();
  const navigate = useNavigate();
  const remaining = (["coach", "parent"] as Role[]).filter(
    (role) => !user.roles.includes(role),
  );
  const mutation = useMutation({
    mutationFn: (role: Role) =>
      api<User>("me/roles", { method: "POST", body: JSON.stringify({ role }) }),
    onSuccess: (next, role) => {
      qc.setQueryData(["session"], {
        ...next,
        role_context: user.role_context,
      });
      if (!user.roles.length) {
        context.setRole(role);
        navigate("/" + role);
      }
    },
  });
  return (
    <section className="card">
      <h2>
        {user.roles.length ? "Добавить рабочее пространство" : "Выберите роль"}
      </h2>
      <p>Один аккаунт может совмещать роли тренера и родителя.</p>
      <div className="actions">
        {remaining.map((role) => (
          <Button
            key={role}
            disabled={mutation.isPending}
            onClick={() => mutation.mutate(role)}
          >
            {role === "coach" ? "Я тренер" : "Я родитель"}
          </Button>
        ))}
      </div>
      {mutation.error && <Alert>{mutation.error.message}</Alert>}
    </section>
  );
}
