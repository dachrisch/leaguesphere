import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterAll, afterEach, describe, expect, it, vi } from "vitest";

import i18n from "../../i18n/testConfig";
import { CalendarButton } from "../components/CalendarButton";
import { FollowTeamButton } from "../components/FollowTeamButton";
import { GamedayNoticeBanner } from "../components/GamedayNoticeBanner";
import { NoLive } from "../components/NoLive";
import { ShareButton } from "../components/ShareButton";
import { ShareMenu } from "../components/ShareMenu";
import { TopBar } from "../components/TopBar";
import { game } from "./fixture";

describe("liveticker renders in both languages", () => {
  afterAll(async () => {
    await i18n.changeLanguage("de");
  });

  it("renders the no-live lead in German by default", () => {
    render(<NoLive next={null} now={new Date()} />);

    expect(screen.getByText("Kein Spiel läuft")).toBeInTheDocument();
    expect(screen.getByText("Nächstes Spiel")).toBeInTheDocument();
  });

  it("renders the no-live lead in English", async () => {
    await i18n.changeLanguage("en");

    render(<NoLive next={null} now={new Date()} />);

    expect(screen.getByText("No game running")).toBeInTheDocument();
    expect(screen.getByText("Next game")).toBeInTheDocument();
  });

  it("renders the live count from the catalog", async () => {
    await i18n.changeLanguage("en");

    const { container } = render(
      <TopBar
        league=""
        gamedayName=""
        liveCount={2}
        shareGame={null}
        calendarHref="/liveticker/calendar/gameday/1.ics"
        date=""
        venue=""
        gameCount={1}
        scheduleHref="/gamedays/gameday/1/"
      />,
    );

    expect(screen.getByText("2 LIVE")).toBeInTheDocument();
    expect(screen.getAllByText("Live ticker")).not.toHaveLength(0);
    expect(container.querySelector(".lt-topbar-meta")?.textContent).toContain(
      "1\u00A0game",
    );
  });

  it("shares the translated title", async () => {
    await i18n.changeLanguage("en");
    const share = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { share });
    try {
      render(<ShareButton game={game} />);

      fireEvent.click(screen.getByRole("button", { name: "Share ticker" }));

      await waitFor(() =>
        expect(share).toHaveBeenCalledWith({
          title: "Walldorf Wanderers – Düsseldorf Firecats · Live ticker",
          url: expect.any(String),
        }),
      );
    } finally {
      delete (navigator as { share?: unknown }).share;
      await i18n.changeLanguage("de");
    }
  });
});

describe("newly extracted v2 labels", () => {
  afterEach(async () => {
    await i18n.changeLanguage("de");
  });

  it("renders the calendar actions in English", async () => {
    await i18n.changeLanguage("en");

    render(<CalendarButton url="/liveticker/calendar/gameday/1.ics" />);
    fireEvent.click(screen.getByRole("button", { name: "Subscribe to calendar" }));

    expect(
      screen.getByRole("link", { name: "Subscribe to calendar" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Copy link" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "In your phone calendar choose “Subscribe” and paste the link.",
      ),
    ).toBeInTheDocument();
  });

  it("renders the share menu entries in English", async () => {
    await i18n.changeLanguage("en");

    render(<ShareMenu game={game} />);
    fireEvent.click(screen.getByRole("button", { name: "Share ticker" }));

    expect(
      screen.getByRole("button", { name: "Share link" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Share result card" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open result card" }),
    ).toBeInTheDocument();
  });

  it("labels the bell in German and English", async () => {
    render(<FollowTeamButton teams={[{ id: 1, name: "BBS" }]} />);
    expect(
      screen.getByRole("button", { name: "Benachrichtigungen" }),
    ).toBeInTheDocument();

    await i18n.changeLanguage("en");
    expect(
      screen.getByRole("button", { name: "Notifications" }),
    ).toBeInTheDocument();
  });

  it("renders the notice kind in English", async () => {
    await i18n.changeLanguage("en");

    render(
      <GamedayNoticeBanner
        notice={{ kind: "cancel", message: "Cancelled by the host" }}
      />,
    );

    expect(
      screen.getByRole("alert", { name: "Cancelled" }),
    ).toBeInTheDocument();
  });
});
