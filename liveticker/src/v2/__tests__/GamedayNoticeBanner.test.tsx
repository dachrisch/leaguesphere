import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { GamedayNoticeBanner } from "../components/GamedayNoticeBanner";

describe("GamedayNoticeBanner", () => {
  it("renders nothing without a notice", () => {
    const { container } = render(<GamedayNoticeBanner notice={null} />);

    expect(container).toBeEmptyDOMElement();
  });

  it("renders an info notice as a polite status", () => {
    render(
      <GamedayNoticeBanner notice={{ kind: "info", message: "Feld 2 gesperrt" }} />,
    );

    const status = screen.getByRole("status", { name: "Hinweis" });
    expect(status).toHaveTextContent("Feld 2 gesperrt");
    expect(status).toHaveClass("lt-notice-info");
  });

  it("renders a cancellation as an alert with cancel styling", () => {
    render(
      <GamedayNoticeBanner notice={{ kind: "cancel", message: "Abgesagt" }} />,
    );

    const alert = screen.getByRole("alert", { name: "Absage" });
    expect(alert).toHaveTextContent("Abgesagt");
    expect(alert).toHaveClass("lt-notice-cancel");
  });
});
