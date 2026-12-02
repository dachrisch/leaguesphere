import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import ScoreSheet from "./ScoreSheet";

function renderSheet(half: 1 | 2 = 2) {
  const onSubmit = vi.fn(async () => undefined);
  render(
    <ScoreSheet
      away={{ name: "Wolves", score: 30, firsthalf: 20 }}
      half={half}
      home={{ name: "Ravens", score: 20, firsthalf: 10 }}
      onClose={vi.fn()}
      onSubmit={onSubmit}
    />,
  );
  return { onSubmit };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ScoreSheet", () => {
  it("prefills the current total and previews the split in the second half", () => {
    renderSheet(2);

    expect(screen.getByRole("textbox", { name: /Ravens/ })).toHaveValue("20");
    expect(screen.getByRole("textbox", { name: /Wolves/ })).toHaveValue("30");
    expect(screen.getByText(/1. Halbzeit 10:20/)).toBeInTheDocument();
    expect(screen.getByText(/2. Halbzeit 10:10/)).toBeInTheDocument();
    expect(screen.getByText(/Endstand 20:30/)).toBeInTheDocument();
  });

  it("blocks a second-half total below the first half", async () => {
    const { onSubmit } = renderSheet(2);

    await userEvent.clear(screen.getByRole("textbox", { name: /Ravens/ }));
    await userEvent.type(
      screen.getByRole("textbox", { name: /Ravens/ }),
      "7",
    );

    expect(screen.getByText(/mindestens 10/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Spielstand speichern" }),
    ).toBeDisabled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("blocks a second-half away total below the first half", async () => {
    const { onSubmit } = renderSheet(2);

    await userEvent.clear(screen.getByRole("textbox", { name: /Wolves/ }));
    await userEvent.type(
      screen.getByRole("textbox", { name: /Wolves/ }),
      "15",
    );

    expect(screen.getByText(/mindestens 20/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Spielstand speichern" }),
    ).toBeDisabled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("waits for an empty field", async () => {
    renderSheet(2);

    await userEvent.clear(screen.getByRole("textbox", { name: /Wolves/ }));

    expect(
      screen.getByRole("button", { name: "Spielstand speichern" }),
    ).toBeDisabled();
  });

  it("submits the cumulative entry", async () => {
    const { onSubmit } = renderSheet(2);

    await userEvent.click(
      screen.getByRole("button", { name: "Spielstand speichern" }),
    );

    expect(onSubmit).toHaveBeenCalledWith({ half: 2, home: 20, away: 30 });
  });

  it("saves the first-half score in the first half", async () => {
    const { onSubmit } = renderSheet(1);

    await userEvent.click(
      screen.getByRole("button", { name: "Spielstand speichern" }),
    );

    expect(onSubmit).toHaveBeenCalledWith({ half: 1, home: 20, away: 30 });
    expect(screen.getByText(/1. Halbzeit 20:30/)).toBeInTheDocument();
  });

  it("blocks a second-half total below the first half on the away side", async () => {
    renderSheet(2);

    await userEvent.clear(screen.getByRole("textbox", { name: /Wolves/ }));
    await userEvent.type(
      screen.getByRole("textbox", { name: /Wolves/ }),
      "7",
    );

    expect(screen.getByText(/mindestens 20/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Spielstand speichern" }),
    ).toBeDisabled();
  });

  it("uses zero for an empty field in the first half", async () => {
    renderSheet(1);

    await userEvent.clear(screen.getByRole("textbox", { name: /Wolves/ }));

    expect(screen.getByText(/1. Halbzeit 20:0/)).toBeInTheDocument();
  });

  it("treats a missing navigator as online", () => {
    vi.stubGlobal("navigator", undefined);
    renderSheet(2);

    expect(
      screen.getByRole("button", { name: "Spielstand speichern" }),
    ).not.toBeDisabled();
  });

  it("is online only", () => {
    vi.stubGlobal("navigator", { onLine: false });
    renderSheet(2);

    expect(screen.getByText("Nur online möglich.")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Spielstand speichern" }),
    ).toBeDisabled();
  });
});
