import { afterEach, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { age, PhotoUpload, type PlayerCardData } from "../src/features/players";
const player = {
  id: "synthetic-player",
  team_id: "synthetic-team",
  can_photo: true,
} as PlayerCardData;
class Transfer {
  static instances: Transfer[] = [];
  constructor() {
    Transfer.instances.push(this);
  }
  upload: { onprogress?: (event: Partial<ProgressEvent>) => void } = {};
  open = vi.fn();
  setRequestHeader = vi.fn();
  send = vi.fn();
  abort = vi.fn(() => this.onabort?.());
  withCredentials = false;
  responseType = "";
  status = 201;
  response = {};
  onload?: () => void;
  onerror?: () => void;
  onabort?: () => void;
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  Transfer.instances = [];
});
test("age is derived on the birthday boundary", () => {
  expect(age("2015-06-15", "2026-06-14")).toBe(10);
  expect(age("2015-06-15", "2026-06-15")).toBe(11);
  expect(age(null, "2026-06-15")).toBeNull();
});
test("photo progress follows transport bytes, uses CSRF and aborts active upload on unmount", async () => {
  vi.stubGlobal("XMLHttpRequest", Transfer);
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({ csrfToken: "synthetic-csrf" })),
  );
  const done = vi.fn();
  const view = render(
    <PhotoUpload player={player} onDone={done} onDenied={vi.fn()} />,
  );
  const file = new File(["synthetic bytes"], "synthetic.png", {
    type: "image/png",
  });
  fireEvent.change(screen.getByLabelText("Фото футболиста"), {
    target: { files: [file] },
  });
  await waitFor(() => expect(Transfer.instances[0]?.send).toHaveBeenCalled());
  const transfer = Transfer.instances[0];
  expect(transfer.withCredentials).toBe(true);
  expect(transfer.setRequestHeader).toHaveBeenCalledWith(
    "X-CSRFToken",
    "synthetic-csrf",
  );
  expect(transfer.open).toHaveBeenCalledWith(
    "POST",
    "/api/v1/teams/synthetic-team/players/synthetic-player/photo",
  );
  expect(transfer.send.mock.calls[0][0].get("file")).toBe(file);
  act(() =>
    transfer.upload.onprogress?.({
      lengthComputable: true,
      loaded: 40,
      total: 100,
    }),
  );
  expect(screen.getByRole("progressbar")).toHaveAttribute("value", "40");
  expect(done).not.toHaveBeenCalled();
  view.unmount();
  expect(transfer.abort).toHaveBeenCalledOnce();
  expect(done).not.toHaveBeenCalled();
});
test("closing photo form while CSRF loads prevents any late private upload", async () => {
  vi.stubGlobal("XMLHttpRequest", Transfer);
  let release!: (r: Response) => void;
  vi.stubGlobal(
    "fetch",
    vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    ),
  );
  const view = render(
    <PhotoUpload player={player} onDone={vi.fn()} onDenied={vi.fn()} />,
  );
  fireEvent.change(screen.getByLabelText("Фото футболиста"), {
    target: {
      files: [new File(["synthetic"], "synthetic.png", { type: "image/png" })],
    },
  });
  view.unmount();
  await act(async () => {
    release(Response.json({ csrfToken: "synthetic" }));
    await Promise.resolve();
  });
  expect(Transfer.instances).toHaveLength(0);
});
