import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ConnectionStatus } from "../components/ConnectionStatus";
import { ContextHeader } from "../components/ContextHeader";
import { EventList } from "../components/EventList";
import { FollowTeamButton } from "../components/FollowTeamButton";
import { GameDetail } from "../components/GameDetail";
import { LiveStrip } from "../components/LiveStrip";
import { Scoreboard } from "../components/Scoreboard";
import { TopBar } from "../components/TopBar";
import { tickIdentity } from "../context/LivetickerContext";
import type { Game } from "../types";
import { game } from "./fixture";

describe("ContextHeader", () => {
  it("renders league, gameday, field and kickoff", () => {
    render(<ContextHeader game={game} />);
    expect(screen.getByRole("heading", { name: "Testtag" })).toBeInTheDocument();
    expect(screen.getByText(/Testliga/)).toBeInTheDocument();
    expect(screen.getByText(/Feld 1/)).toBeInTheDocument();
  });

  it("falls back to the legacy kickoff when scheduled_at is missing", () => {
    const { container } = render(
      <ContextHeader game={{ ...game, scheduled_at: "", time: "10:00" }} />,
    );
    expect(container.textContent).toContain("Anstoß 10:00");
  });

  it("does not add empty context parts", () => {
    render(
      <ContextHeader
        game={{
          ...game,
          league: "",
          gameday: { ...game.gameday, address: "", name: "" },
          field: 0,
          stage: "",
          standing: "",
        }}
      />,
    );
    expect(screen.getByRole("heading", { name: "Liveticker" })).toBeInTheDocument();
  });
});

describe("Scoreboard", () => {
  it("renders the one-line halves label, possession and a logo", () => {
    render(
      <Scoreboard
        game={{
          ...game,
          home: { ...game.home, logo: "/media/home.png" },
        }}
      />,
    );
    expect(screen.getByText("Ballbesitz")).toBeInTheDocument();
    expect(document.querySelector("img")).toHaveAttribute("src", "/media/home.png");
    expect(document.querySelector(".lt-halves-line")).toHaveTextContent("1. HZ 7:6");
    expect(document.querySelector(".lt-halves")).toBeNull();
  });

  it("shows a football icon next to the possession text", () => {
    const { container } = render(<Scoreboard game={game} />);
    const possession = container.querySelector(".lt-possession");

    expect(possession).not.toBeNull();
    expect(possession?.querySelector("svg")).toBeInTheDocument();
  });

  it("shows a formerly hint for a renamed team", () => {
    const { container } = render(
      <Scoreboard
        game={{
          ...game,
          home: { ...game.home, formerly: "Old Home" },
        }}
      />,
    );
    expect(container.querySelector(".lt-formerly")).toHaveTextContent("Old Home");
  });

  it("splits the top line into a status and a context group", () => {
    const { container } = render(<Scoreboard game={game} />);
    const meta = container.querySelector(".lt-board-meta");

    expect(meta).not.toBeNull();
    expect(meta?.querySelector(".lt-meta-status")).toHaveTextContent(
      "LIVE · 1. HZ",
    );
    expect(meta?.querySelector(".lt-meta-context")).toHaveTextContent(
      "Feld 1 · Vorrunde · Anstoß 11:30",
    );
  });

  it("marks the stage so phones can drop it", () => {
    const { container } = render(<Scoreboard game={game} />);
    const stage = container.querySelector(".lt-meta-stage");

    expect(stage).toHaveClass("lt-meta-stage");
    expect(stage).toHaveTextContent("Vorrunde");
    expect(stage?.parentElement).toHaveClass("lt-meta-context");
  });

  it("leaves out the stage span when the game has no stage", () => {
    const { container } = render(<Scoreboard game={{ ...game, stage: "" }} />);

    expect(container.querySelector(".lt-meta-stage")).toBeNull();
    expect(container.querySelector(".lt-meta-context")).toHaveTextContent(
      "Feld 1 · Anstoß 11:30",
    );
  });

  it("falls back to the legacy kickoff when scheduled_at is missing", () => {
    const { container } = render(
      <Scoreboard game={{ ...game, scheduled_at: "", time: "10:00" }} />,
    );

    expect(container.querySelector(".lt-meta-context")).toHaveTextContent(
      "Anstoß 10:00",
    );
  });

  it("omits the field when the game has none", () => {
    const { container } = render(<Scoreboard game={{ ...game, field: 0 }} />);

    expect(container.querySelector(".lt-meta-context")).toHaveTextContent(
      "Vorrunde · Anstoß 11:30",
    );
    expect(container.querySelector(".lt-meta-context")).not.toHaveTextContent(
      "Feld",
    );
  });

  it("shows Endstand without a live dot or a half", () => {
    const { container } = render(
      <Scoreboard game={{ ...game, status: "beendet" }} />,
    );
    const meta = container.querySelector(".lt-board-meta");

    expect(meta).toHaveClass("lt-final");
    expect(meta?.querySelector(".lt-meta-status")).toHaveTextContent("Endstand");
    expect(container.querySelector(".lt-live-dot")).toBeNull();
  });

  it("keeps the live dot a direct flex child of the meta line, outside the text wrapper", () => {
    const { container } = render(<Scoreboard game={game} />);
    const meta = container.querySelector(".lt-board-meta");
    const dot = container.querySelector(".lt-live-dot");

    expect(dot).not.toBeNull();
    expect(dot?.parentElement).toBe(meta);
    expect(container.querySelector(".lt-board-meta-text .lt-live-dot")).toBeNull();
  });

  it("keeps every separator with the text that follows so none dangles at a line end", () => {
    const { container } = render(<Scoreboard game={game} />);
    const separators = container.querySelectorAll(".lt-board-meta .lt-meta-nowrap");

    expect(separators.length).toBeGreaterThan(1);
    for (const part of Array.from(separators)) {
      expect(part.textContent?.startsWith("·")).toBe(false);
      if (part.textContent?.includes("·")) {
        expect(part.textContent.trim().endsWith("·")).toBe(false);
      }
    }
    expect(container.querySelector(".lt-board-meta")).toHaveTextContent(
      "LIVE · 1. HZ · Feld 1 · Vorrunde · Anstoß 11:30",
    );
  });

  it("renders an actions slot on the right, outside the styled meta text element", () => {
    const { container } = render(
      <Scoreboard game={game} actions={<button type="button">Aktion</button>} />,
    );

    const actions = container.querySelector(".lt-board-actions");
    const head = container.querySelector(".lt-board-head");
    expect(actions).toHaveTextContent("Aktion");
    expect(actions?.parentElement).toBe(head);
    expect(
      actions?.previousElementSibling?.classList.contains("lt-board-meta"),
    ).toBe(true);
    expect(container.querySelector(".lt-board-meta .lt-board-actions")).toBeNull();
  });

  it("falls back to initials when a team logo fails to load", () => {
    const { container, rerender } = render(
      <Scoreboard
        game={{ ...game, home: { ...game.home, logo: "/media/broken.png" } }}
      />,
    );
    const img = container.querySelector("img.lt-crest");
    expect(img).toHaveAttribute("src", "/media/broken.png");

    fireEvent.error(img as HTMLImageElement);

    expect(container.querySelector("img.lt-crest")).toBeNull();
    expect(container.querySelector(".lt-team-home .lt-crest")).toHaveTextContent(
      "WA",
    );

    rerender(
      <Scoreboard
        game={{ ...game, home: { ...game.home, logo: "/media/fixed.png" } }}
      />,
    );
    expect(container.querySelector("img.lt-crest")).toHaveAttribute(
      "src",
      "/media/fixed.png",
    );
  });

  it("keeps the initials badge when a team has no logo", () => {
    const { container } = render(<Scoreboard game={game} />);

    expect(container.querySelector("img.lt-crest")).toBeNull();
    expect(container.querySelector(".lt-team-home .lt-crest")).toHaveTextContent(
      "WA",
    );
  });

  it("shows both halves as one labelled line once the second half is live", () => {
    render(<Scoreboard game={{ ...game, status: "2. Halbzeit" }} />);

    expect(screen.getByText("1. HZ 7:6 · 2. HZ 0:0")).toBeInTheDocument();
  });

  it("hides the second half while the first half is still live", () => {
    render(<Scoreboard game={game} />);

    expect(screen.getByText("1. HZ 7:6")).toBeInTheDocument();
    expect(screen.queryByText(/2\. HZ/)).toBeNull();
  });

  it("derives badges from the distinctive team word", () => {
    render(
      <Scoreboard
        game={{
          ...game,
          home: { ...game.home, full_name: "Demo Wolves", logo: null },
          away: { ...game.away, full_name: "Demo Eagles", logo: null },
        }}
      />,
    );

    expect(screen.getByText("WO")).toBeInTheDocument();
    expect(screen.getByText("EA")).toBeInTheDocument();
    expect(screen.queryByText("DE")).not.toBeInTheDocument();
  });

  it("prefers the resolved fan display name on the scoreboard", () => {
    render(
      <Scoreboard
        game={{
          ...game,
          home: { ...game.home, name: "Oma", display_name: "Lichtenberg Lions" },
          away: { ...game.away, name: "NR", display_name: "Nürnberg Renegades" },
        }}
      />,
    );
    expect(screen.getAllByText("Lichtenberg Lions").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Nürnberg Renegades").length).toBeGreaterThan(0);
    expect(screen.queryByText("Oma")).not.toBeInTheDocument();
  });

  it("falls back to the full name and shows a missing half as a dash", () => {
    render(
      <Scoreboard
        game={{
          ...game,
          home: { ...game.home, name: "", fh: null, sh: 0, isInPossession: false },
          away: { ...game.away, fh: 0, sh: null },
        }}
      />,
    );
    expect(screen.getAllByText("Walldorf Wanderers").length).toBeGreaterThan(0);
    expect(document.querySelector(".lt-halves-line")).toHaveTextContent("–");
  });

  it("omits the halves line when no halves were entered", () => {
    render(
      <Scoreboard
        game={{
          ...game,
          home: { ...game.home, fh: null, sh: null, isInPossession: false },
          away: { ...game.away, fh: null, sh: null },
        }}
      />,
    );
    expect(document.querySelector(".lt-halves-line")).toBeNull();
    expect(screen.queryByText("Ballbesitz")).not.toBeInTheDocument();
  });
});

describe("EventList", () => {
  it("shows an empty state without ticks", () => {
    render(<EventList game={{ ...game, ticks: [] }} />);
    expect(screen.getByText("Noch keine Ereignisse.")).toBeInTheDocument();
  });

  it("renders an icon instead of the letter code", () => {
    const { container } = render(
      <EventList
        game={{
          ...game,
          ticks: [
            {
              text: "Touchdown: #7 Müller",
              type: "touchdown",
              team: "home",
              time: "2026-08-15T12:00:00+00:00",
            },
          ],
        }}
      />,
    );
    const code = container.querySelector(".lt-code");
    expect(code).not.toBeNull();
    expect(code?.querySelector("svg")).toBeInTheDocument();
    expect(code?.textContent).not.toBe("TD");
    expect(code).toHaveAttribute("aria-label", "TD");
  });

  it("names the away team on an away event", () => {
    render(
      <EventList
        game={{
          ...game,
          ticks: [
            {
              text: "Auszeit - 12:00",
              type: "timeout",
              team: "away",
              time: "2026-08-15T12:00:00+00:00",
            },
          ],
        }}
      />,
    );
    expect(screen.getByText("Düsseldorf Firecats")).toBeInTheDocument();
  });

  it("shows the surname the backend appended to the jersey", () => {
    render(
      <EventList
        game={{
          ...game,
          ticks: [
            {
              text: "Touchdown: #7 Müller",
              type: "touchdown",
              team: "home",
              time: "2026-08-15T12:00:00+00:00",
            },
          ],
        }}
      />,
    );
    expect(screen.getByText("#7 Müller")).toBeInTheDocument();
  });

  it("shows the detail of a first down and a run with its player", () => {
    render(
      <EventList
        game={{
          ...game,
          ticks: [
            {
              text: "First Down - 12 Yards · 2nd & M · A17",
              type: "first_down",
              team: "home",
              time: "2026-08-15T12:00:00+00:00",
            },
            {
              text: "Run: #7 - 12 Yards · 2nd & M · A17",
              type: "run",
              team: "home",
              time: "2026-08-15T12:01:00+00:00",
            },
            {
              text: "1-Extra-Punkt: #3 - nicht verwandelt · Deflection #2",
              type: "extra_point",
              team: "away",
              time: "2026-08-15T12:02:00+00:00",
            },
          ],
        }}
      />,
    );

    expect(screen.getByText("First Down")).toBeInTheDocument();
    expect(screen.getByText("12 Yards · 2nd & M · A17")).toBeInTheDocument();
    expect(screen.getByText("Lauf")).toBeInTheDocument();
    expect(screen.getByText("#7 - 12 Yards · 2nd & M · A17")).toBeInTheDocument();
    expect(
      screen.getByText("#3 - nicht verwandelt · Deflection #2"),
    ).toBeInTheDocument();
  });

  it("exposes the all-events toggle with its aria state", async () => {
    const toggle = vi.fn();
    const { rerender } = render(
      <EventList
        game={{ ...game, tick_count: 9 }}
        allExpanded={false}
        onToggleAll={toggle}
      />,
    );
    const button = screen.getByRole("button", { name: "Alle 9 Ereignisse" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(button).toHaveAttribute("aria-controls", "events-1");
    button.click();
    expect(toggle).toHaveBeenCalled();
    rerender(
      <EventList game={{ ...game, tick_count: 9 }} allExpanded onToggleAll={toggle} />,
    );
    expect(screen.getByRole("button", { name: "Weniger anzeigen" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("works without an explicit toggle handler", () => {
    render(<EventList game={{ ...game, tick_count: 9 }} />);
    screen.getByRole("button", { name: "Alle 9 Ereignisse" }).click();
  });

  it("colours a scoring row by the team that scored", () => {
    const { container } = render(
      <EventList
        game={{
          ...game,
          ticks: [
            {
              text: "Touchdown: #7 Müller",
              type: "touchdown",
              team: "home",
              time: "2026-08-15T12:00:00+00:00",
            },
          ],
        }}
      />,
    );
    const row = container.querySelector("li");
    expect(row).toHaveClass("lt-event", "lt-event-home");
  });

  it("does not colour a non-scoring row", () => {
    const { container } = render(
      <EventList
        game={{
          ...game,
          ticks: [
            {
              text: "First Down - 12 Yards · 2nd & M · A17",
              type: "first_down",
              team: "home",
              time: "2026-08-15T12:00:00+00:00",
            },
          ],
        }}
      />,
    );
    const row = container.querySelector("li");
    expect(row).toHaveClass("lt-event");
    expect(row).not.toHaveClass("lt-event-home");
    expect(row).not.toHaveClass("lt-event-away");
  });

  it("renders a neutral event without a team name", () => {
    render(
      <EventList
        game={{
          ...game,
          ticks: [
            {
              text: "Spiel gestartet",
              type: "period_start",
              team: null,
              time: "2026-08-15T12:00:00+00:00",
            },
          ],
        }}
      />,
    );
    expect(screen.getByText("Kick-Off")).toBeInTheDocument();
    expect(screen.queryByText("Walldorf Wanderers")).not.toBeInTheDocument();
  });
});

describe("TopBar", () => {
  const calendarHref = "https://leaguesphere.app/liveticker/calendar/gameday/2.ics";
  const scheduleHref = "https://leaguesphere.app/gamedays/gameday/2/";

  it("keeps the league above the title and adds the details line below", () => {
    const { container } = render(
      <TopBar
        league="Testliga"
        gamedayName="Testtag"
        liveCount={2}
        shareGame={null}
        calendarHref={calendarHref}
        date="Sa 21.03.2026"
        venue="Osterholzer Heerstr. 158, Bremen"
        gameCount={12}
        scheduleHref="https://leaguesphere.app/gamedays/gameday/2/"
      />,
    );

    const league = container.querySelector(".lt-topbar-league");
    expect(league).not.toBeNull();
    expect(league).toHaveTextContent("Testliga");
    expect(container.querySelector(".lt-topbar-title")).toHaveTextContent("Testtag");
    expect(container.querySelector(".lt-live-count")).toHaveTextContent("2 LIVE");
    expect(container.querySelector(".lt-topbar-meta")).toHaveTextContent(
      "Sa 21.03.2026 · Osterholzer Heerstr. 158, Bremen · 12 Spiele",
    );
    expect(container.querySelector(".lt-topbar-meta")?.textContent).toContain(
      "12\u00A0Spiele",
    );
    expect(screen.getByRole("button", { name: "Kalender abonnieren" })).toBeInTheDocument();
    const schedule = screen.getByRole("link", { name: "Spielplan" });
    expect(schedule).toHaveAttribute("href", scheduleHref);
    expect(
      container.querySelector(".lt-topbar-meta")?.lastElementChild?.contains(
        schedule,
      ),
    ).toBe(true);
  });

  it("keeps each separator with the following item while the venue can wrap", () => {
    const { container } = render(
      <TopBar
        league="Testliga"
        gamedayName="Testtag"
        liveCount={0}
        shareGame={null}
        calendarHref={calendarHref}
        date="Sa 21.03.2026"
        venue="Osterholzer Heerstr. 158, 28325 Bremen"
        gameCount={12}
        scheduleHref={scheduleHref}
      />,
    );

    const meta = container.querySelector(".lt-topbar-meta") as HTMLElement;
    const glued = Array.from(meta.querySelectorAll(".lt-meta-nowrap")).map(
      (part) => part.textContent,
    );
    expect(glued).toContain("· Osterholzer");
    expect(glued).toContain("· 12\u00A0Spiele");
    expect(glued[glued.length - 1]).toBe("· Spielplan");
    expect(glued.join("|")).not.toContain("Heerstr.");
    expect(meta).toHaveTextContent(
      "Sa 21.03.2026 · Osterholzer Heerstr. 158, 28325 Bremen · 12 Spiele · Spielplan",
    );
  });

  it("uses the singular for one game", () => {
    const { container } = render(
      <TopBar
        league="Testliga"
        gamedayName="Testtag"
        liveCount={0}
        shareGame={null}
        calendarHref={calendarHref}
        date=""
        venue=""
        gameCount={1}
        scheduleHref={scheduleHref}
      />,
    );

    expect(container.querySelector(".lt-topbar-meta")).toHaveTextContent("1 Spiel");
    expect(container.querySelector(".lt-topbar-meta")?.textContent).toContain(
      "1\u00A0Spiel",
    );
    expect(container.querySelector(".lt-live-count")).toBeNull();
  });

  it("leaves out missing details without stray separators", () => {
    const { container } = render(
      <TopBar
        league="Testliga"
        gamedayName="Testtag"
        liveCount={0}
        shareGame={null}
        calendarHref={calendarHref}
        date=""
        venue="Testfeld"
        gameCount={3}
        scheduleHref={scheduleHref}
      />,
    );

    expect(container.querySelector(".lt-topbar-meta")).toHaveTextContent(
      "Testfeld · 3 Spiele",
    );
    expect(container.querySelector(".lt-topbar-meta")?.textContent).not.toContain("· Testfeld");
  });
});

describe("LiveStrip", () => {
  const games: Game[] = [
    { ...game, gameId: 1 },
    {
      ...game,
      gameId: 2,
      ticks: [
        game.ticks[0],
        {
          text: "Timeout Heimteam",
          type: "timeout",
          team: "home",
          time: "2026-08-15T12:06:00+00:00",
        },
      ],
    },
  ];

  it("flashes a non-selected tab whose game just scored", () => {
    const scoringTick = games[1].ticks[0]; // type: "touchdown"
    const highlighted = new Set([
      `${games[1].gameId}:${tickIdentity(scoringTick)}`,
    ]);
    render(
      <LiveStrip
        games={games}
        selectedId={games[0].gameId}
        onSelect={() => {}}
        highlighted={highlighted}
      />,
    );
    expect(screen.getAllByRole("button")[1]).toHaveClass("lt-live-tab-flash");
  });

  it("does not flash for a non-scoring highlighted tick", () => {
    const timeoutTick = games[1].ticks.find((t) => t.type === "timeout")!;
    const highlighted = new Set([
      `${games[1].gameId}:${tickIdentity(timeoutTick)}`,
    ]);
    render(
      <LiveStrip
        games={games}
        selectedId={games[0].gameId}
        onSelect={() => {}}
        highlighted={highlighted}
      />,
    );
    expect(screen.getAllByRole("button")[1]).not.toHaveClass(
      "lt-live-tab-flash",
    );
  });

  it("does not flash when no highlighted set is provided", () => {
    render(
      <LiveStrip games={games} selectedId={games[0].gameId} onSelect={() => {}} />,
    );
    expect(screen.getAllByRole("button")[1]).not.toHaveClass(
      "lt-live-tab-flash",
    );
  });
});

describe("ConnectionStatus", () => {
  it("stays silent while live so the header badge is the only live mark", () => {
    const { container } = render(<ConnectionStatus status="live" />);
    expect(container.querySelector(".lt-connection")).toBeNull();
    expect(container.textContent).toBe("");
  });

  it("announces a polling fallback", () => {
    render(<ConnectionStatus status="polling" />);
    const line = screen.getByRole("status");
    expect(line).toHaveTextContent("Aktualisierung alle 60 s");
    expect(line).toHaveAttribute("aria-live", "polite");
  });

  it("announces a reconnecting stream", () => {
    render(<ConnectionStatus status="reconnecting" />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "Verbindung wird wiederhergestellt",
    );
  });
});

describe("FollowTeamButton", () => {
  it("is an icon-only button with an accessible name", () => {
    render(<FollowTeamButton teams={[{ id: 1, name: "BBS" }]} />);

    const bell = screen.getByRole("button", { name: "Benachrichtigungen" });
    expect(bell.textContent).toBe("");
    expect(bell.querySelector("svg")).toBeInTheDocument();
    expect(bell).toHaveAttribute("aria-haspopup", "dialog");
  });
});

describe("GameDetail", () => {
  it("mounts the share popover outside the styled meta text element", async () => {
    const { container } = render(
      <GameDetail
        game={game}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={() => {}}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Ticker teilen" }));
    expect(container.querySelector(".lt-action-popover")).not.toBeNull();
    expect(container.querySelector(".lt-board-meta .lt-action-popover")).toBeNull();
    expect(
      container.querySelector(".lt-board-head .lt-action-popover"),
    ).not.toBeNull();
  });

  it("places bell and share inside the score card and tabs directly below", () => {
    const { container } = render(
      <GameDetail
        game={game}
        allExpanded={false}
        onToggleAll={() => {}}
        onEnsureAllTicks={() => {}}
      />,
    );

    const board = container.querySelector(".lt-board-card");
    expect(board).not.toBeNull();
    expect(board?.querySelector(".lt-board-actions")).not.toBeNull();
    expect(
      board?.querySelector("button[aria-label='Benachrichtigungen']"),
    ).not.toBeNull();
    expect(
      board?.querySelector("button[aria-label='Ticker teilen']"),
    ).not.toBeNull();

    const tabs = container.querySelector(".lt-tabs");
    expect(tabs).not.toBeNull();
    expect(board?.nextElementSibling).toBe(tabs);
    expect(container.querySelector(".lt-card-share")).toBeNull();
    expect(container.querySelector(".lt-board-actions .lt-card-share")).toBeNull();
  });
});
