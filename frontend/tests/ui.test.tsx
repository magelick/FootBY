import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import {
  Button,
  Chart,
  DataList,
  Field,
  Input,
  Select,
  Skeleton,
  ErrorState,
  Badge,
} from "../src/shared/ui";
afterEach(cleanup);
test("shared controls expose labels, statuses, empty and retry separately", () => {
  let clicks = 0;
  render(
    <>
      <Field label="Название">
        <Input />
      </Field>
      <Field label="Роль">
        <Select>
          <option>Тренер</option>
        </Select>
      </Field>
      <Button disabled>Сохранить</Button>
      <Skeleton />
      <Badge>Ожидание</Badge>
      <DataList items={[]} />
      <ErrorState error={new Error("Сеть")} retry={() => clicks++} />
    </>,
  );
  expect(screen.getByLabelText("Название")).toBeVisible();
  expect(screen.getByLabelText("Роль")).toBeVisible();
  expect(screen.getByRole("button", { name: "Сохранить" })).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("Загрузка");
  expect(screen.getByText("Здесь пока нет данных.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Повторить" }));
  expect(clicks).toBe(1);
});
test("missing chart measurements are never replaced with zero", () => {
  render(<Chart data={[]} />);
  expect(screen.getByText("Нет измерений")).toBeVisible();
});
