import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  useId,
  useRef,
  cloneElement,
  isValidElement,
  type ReactElement,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
} from "react";
import { cva, type VariantProps } from "class-variance-authority";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { cn } from "../utils";
const buttonVariants = cva("button", {
  variants: {
    variant: {
      default: "primary",
      outline: "outline",
      destructive: "destructive",
    },
  },
  defaultVariants: { variant: "default" },
});
export function Button({
  className,
  variant,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> &
  VariantProps<typeof buttonVariants>) {
  return (
    <button className={cn(buttonVariants({ variant }), className)} {...props} />
  );
}
export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cn("input", props.className)} />;
}
export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cn("input", props.className)} />;
}
export function Alert({ children }: { children: ReactNode }) {
  return (
    <div role="alert" className="alert">
      {children}
    </div>
  );
}
export function Skeleton() {
  return (
    <div role="status" className="skeleton" aria-label="Загрузка">
      Загрузка…
    </div>
  );
}
export function Badge({ children }: { children: ReactNode }) {
  return <span className="badge">{children}</span>;
}
export function Empty({
  children = "Здесь пока нет данных.",
}: {
  children?: ReactNode;
}) {
  return <p className="empty">{children}</p>;
}
export function ErrorState({
  error,
  retry,
}: {
  error: Error;
  retry: () => void;
}) {
  return (
    <Alert>
      <p>{error.message}</p>
      <Button variant="outline" onClick={retry}>
        Повторить
      </Button>
    </Alert>
  );
}
export function Field({
  label,
  error,
  children,
}: {
  label: string;
  error?: string;
  children: ReactNode;
}) {
  const id = useId();
  const errorId = id + "-error";
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {isValidElement(children)
        ? cloneElement(
            children as ReactElement<{
              id: string;
              "aria-describedby"?: string;
              "aria-invalid"?: boolean;
            }>,
            {
              id,
              "aria-describedby": error ? errorId : undefined,
              "aria-invalid": Boolean(error),
            },
          )
        : children}
      {error && (
        <span id={errorId} className="field-error" aria-live="polite">
          {error}
        </span>
      )}
    </div>
  );
}
// Editable shadcn/ui composition using Radix Dialog for focus, Escape and inert background.
export function Dialog({
  open,
  onClose,
  title,
  children,
  drawer = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  drawer?: boolean;
}) {
  const returnFocus = useRef<HTMLElement | null>(null);
  return (
    <DialogPrimitive.Root
      open={open}
      onOpenChange={(value) => {
        if (!value) onClose();
      }}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="dialog-overlay" />
        <DialogPrimitive.Content
          className={cn("dialog-content", drawer && "drawer")}
          aria-describedby={undefined}
          onOpenAutoFocus={() => {
            const target = document.activeElement;
            if (target instanceof window.HTMLElement)
              returnFocus.current = target;
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (
              returnFocus.current?.isConnected &&
              returnFocus.current.tagName !== "BODY"
            )
              returnFocus.current.focus();
            else document.querySelector<HTMLElement>("#main")?.focus();
          }}
        >
          <header>
            <DialogPrimitive.Title>{title}</DialogPrimitive.Title>
            <DialogPrimitive.Close asChild>
              <Button variant="outline" aria-label="Закрыть">
                ×
              </Button>
            </DialogPrimitive.Close>
          </header>
          {children}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
export function Drawer(props: Omit<Parameters<typeof Dialog>[0], "drawer">) {
  return <Dialog {...props} drawer />;
}
export function Confirm({
  open,
  onClose,
  onConfirm,
  pending,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  pending: boolean;
  title: string;
  children: ReactNode;
}) {
  return (
    <Dialog open={open} onClose={onClose} title={title}>
      {children}
      <div className="actions">
        <Button variant="outline" onClick={onClose} disabled={pending}>
          Отмена
        </Button>
        <Button variant="destructive" onClick={onConfirm} disabled={pending}>
          {pending ? "Выполняется…" : "Подтвердить"}
        </Button>
      </div>
    </Dialog>
  );
}
export function DataList({
  items,
}: {
  items: {
    id: string;
    label: ReactNode;
    action?: ReactNode;
  }[];
}) {
  return items.length ? (
    <ul className="data-list">
      {items.map((item) => (
        <li key={item.id}>
          <span>{item.label}</span>
          {item.action}
        </li>
      ))}
    </ul>
  ) : (
    <Empty />
  );
}
export function Chart({
  data,
}: {
  data: {
    date: string;
    value: number | null;
  }[];
}) {
  return data.length ? (
    <figure aria-label="История результатов">
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={data}>
          <XAxis dataKey="date" />
          <YAxis />
          <Tooltip />
          <Line dataKey="value" connectNulls={false} stroke="#535bc0" />
        </LineChart>
      </ResponsiveContainer>
      <table>
        <caption>Результаты</caption>
        <tbody>
          {data.map((row, i) => (
            <tr key={i}>
              <th>{row.date}</th>
              <td>{row.value ?? "Нет данных"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  ) : (
    <Empty>Нет измерений</Empty>
  );
}
