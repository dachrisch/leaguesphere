#!/usr/bin/env node
/*
 * Matchday user journey on the demo. Steps, checks and pitfalls:
 * ../matchday-journey-runbook.md
 *
 *   node journey.js login                                  save the admin session
 *   node journey.js season "<name>"                        season, 8 teams, table config -> season id
 *   node journey.js gameday <season> <template> <fields> "<name>"   template: F6-2-2 | F8-2-3 -> gameday id
 *   node journey.js publish <gameday>
 *   node journey.js passcheck <gameday> <team>             seven players, phone screen
 *   node journey.js score <gameday> <game> '<plan>'        one game in the scorecard, phone screen
 *   node journey.js play <gameday>                         all remaining games by API
 *   node journey.js table <gameday> [<gameday> ...]        league table recomputed from the results
 *
 * A plan is a list of plays: ["h",3,"+1"] = home touchdown by #3 with one extra
 * point ("+2", or "x" for a missed try), "HALF" = halftime, "OT" = overtime.
 *
 * Needs playwright. Session and screenshots go to $JOURNEY_DIR (default: ./journey-out).
 */
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

// Creates and finishes games, so it runs against the demo only.
const BASE = "https://demo.leaguesphere.app";
const OUT = process.env.JOURNEY_DIR || "journey-out";
const STATE = path.join(OUT, "admin.json");
const LEAGUE = "3"; // League One
const TEAMS = ["1", "2", "3", "4", "5", "6", "8", "11"];
const TEAM_NAMES = [
  "Phoenix United", "Stellar Strikers", "Velocity FC", "Thunder Titans",
  "Crystal Eagles", "Quantum Wolves", "Nexus Rockets", "Infinity Cougars",
];
const PLACEHOLDER = /^P\d |Gewinner|Verlierer|Platz|Rang|Gruppe \d|dummy/i;
const PHONE = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true };

async function open(phone = false) {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1366, height: 850 }, locale: "de-DE", timezoneId: "Europe/Berlin",
    storageState: fs.existsSync(STATE) ? STATE : undefined, ...(phone ? PHONE : {}),
  });
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  page.on("response", (r) => {
    if (r.status() >= 400 && new URL(r.url()).origin === BASE) console.log("HTTP", r.status(), r.request().method(), r.url());
  });
  page.on("pageerror", (e) => console.log("PAGE ERROR", e.message));
  return { browser, context, page };
}
const shot = (page, name) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
const button = (page, name, exact = false) => page.getByRole("button", { name, exact });
const games = async (page, gameday) => (await page.request.get(`${BASE}/api/gamedays/${gameday}/games/`)).json();

const commands = {
  async login({ context, page }) {
    await page.goto(`${BASE}/login/`);
    // public demo account, see docs/topics/deployment/demo-deployment.md
    await page.fill("[name=username]", "admin@demo.local");
    await page.fill("[name=password]", "DemoAdmin123!");
    await page.press("[name=password]", "Enter");
    await page.waitForURL(/home/);
    await context.storageState({ path: STATE });
    console.log((await page.locator("body").innerText()).match(/v\d+\.\d+\.\d+/)?.[0]);
  },

  async season({ page }, name) {
    await page.goto(`${BASE}/gamedays/seasons/new/`);
    await page.fill("form [name=name]", name);
    await button(page, "Saison anlegen").click();
    await page.waitForURL(/seasons\/\d+\/leagues/);
    const season = page.url().match(/seasons\/(\d+)/)[1];
    const form = page.locator(`form[action$="/leagues/${LEAGUE}/"]`);
    await form.locator("select").selectOption(TEAMS);
    await form.locator("button[type=submit]").click();
    await page.getByText("gespeichert").first().waitFor();
    await shot(page, "season"); // shows the "Konfiguration anlegen" warning
    await page.goto(`${BASE}/admin/league_table/leagueseasonconfig/add/?league=${LEAGUE}&season=${season}`);
    await page.selectOption("[name=ruleset]", "2"); // DFFL Liga Regeln
    await page.click("[name=_save]");
    await page.locator(".messagelist .success").waitFor();
    console.log("season", season);
  },

  async gameday({ page }, season, template, fields, name) {
    await page.goto(`${BASE}/gamedays/gameday/design/?season=${season}`);
    await page.getByTestId("create-gameday-button").first().click();
    await page.waitForURL(/designer\/\d+/);
    await page.waitForTimeout(2500);
    await page.fill("#gamedayName", name);
    await page.fill("#gamedayVenue", "Testplatz");
    await page.fill("#gamedayStart", "09:00");
    await page.locator("#gamedayStart").blur();
    await page.waitForTimeout(2000); // autosave
    await button(page, "Turnier generieren").click();
    await page.getByTestId(`builtin-template-${template}`).click();
    await page.getByTestId("configure-num-fields").fill(fields);
    await page.getByTestId("apply-template-button").click();
    const modal = page.locator(".modal.show");
    for (const team of TEAM_NAMES.slice(0, template === "F6-2-2" ? 6 : 8)) await button(modal, team).click();
    await button(modal, "Auf Spieltag anwenden").click();
    await page.getByText("Turnier erfolgreich generiert").waitFor();
    await page.waitForTimeout(3000); // autosave
    const id = page.url().match(/designer\/(\d+)/)[1];
    await shot(page, `designer-${id}`);
    console.log("gameday", id);
  },

  async publish({ page }, gameday) {
    await page.goto(`${BASE}/gamedays/gameday/design/designer/${gameday}`);
    await page.getByTestId("publish-schedule-button").click();
    const modal = page.locator(".modal.show");
    await modal.locator(".modal-footer button").last().waitFor();
    console.log(await modal.innerText()); // read the warnings
    await modal.locator(".modal-footer button").last().click();
    await page.getByText("veröffentlicht und gesperrt").waitFor();
  },

  async passcheck({ page }, gameday, team) {
    await page.goto(`${BASE}/passcheck/#/team/${team}/gameday/${gameday}`);
    await button(page, "Passcheck starten").click();
    for (let i = 0; i < 7; i++) {
      await button(page, "Person bestätigen").click();
      await page.waitForTimeout(200);
    }
    await button(page, /Close|Schließen/).click();
    await page.getByPlaceholder("Vor- und Nachname Official").fill("Rita Referee");
    await button(page, "Passliste abschicken").click();
    const saved = page.waitForResponse((r) => r.request().method() === "PUT" && r.url().includes("/api/passcheck/roster/"));
    await button(page.locator(".modal.show"), "Passliste bestätigen").click();
    console.log("team", team, "HTTP", (await saved).status());
  },

  async score({ page }, gameday, game, planJson) {
    await page.goto(`${BASE}/scorecard/v2/gameday/${gameday}/game/${game}/`);
    await page.getByText("SPIELKONFIGURATION").first().waitFor();
    await page.waitForTimeout(1500); // the roster has to load, or players get no number
    for (const [position, name] of [["Schiedsrichter", "Anna Ref"], ["Down Judge", "Bernd Down"], ["Field Judge", "Clara Field"], ["Side Judge", "Dieter Side"]]) {
      await button(page, `${position}: Offiziellen wählen`, true).click();
      await page.getByPlaceholder("Nachname eingeben").fill(name);
      await page.waitForTimeout(400);
      await button(page, /Als Freitext übernehmen/).click();
      await page.waitForTimeout(300);
    }
    const [home, away] = await page.locator(".seg button").allInnerTexts();
    await button(page, away, true).first().click(); // coin toss
    await button(page, home, true).nth(1).click(); // first possession
    await button(page, /Nord/).click();
    await button(page, /^Spiel starten/).last().click();
    await button(page, "Jetzt starten").click();
    await button(page, /^Spiel beenden/).waitFor();
    await page.waitForTimeout(800);

    for (const play of JSON.parse(planJson)) {
      if (play === "HALF") {
        await button(page, /^Halbzeit/).first().click();
        await button(page, "Halbzeit starten", true).click();
        await button(page, "2. Halbzeit starten").first().click(); // ends the break screen
        await page.waitForTimeout(1200);
        continue;
      }
      if (play === "OT") {
        await button(page, /^Overtime/).first().click(); // first tap arms, second confirms
        await button(page, /Overtime starten/).click();
        await page.waitForTimeout(1200);
        continue;
      }
      const [side, jersey, tryResult] = play;
      const team = page.locator('button[aria-label*="am Ball"]').nth(side === "h" ? 0 : 1);
      if ((await team.getAttribute("aria-pressed")) !== "true") {
        await team.click();
        await page.waitForTimeout(900);
      }
      await button(page, /^Touchdown/).first().click();
      await button(page, new RegExp(`^Trikotnummer ${jersey},`)).click();
      await button(page, "Speichern", true).click();
      if (tryResult === "x") {
        await button(page, "nicht verwandelt", true).click();
        await button(page, "Nicht verwandelt speichern").click();
      } else {
        await button(page, tryResult, true).click();
        await button(page.locator("[role=dialog]"), "Speichern", true).click();
      }
      await page.waitForTimeout(1300); // possession changes after the try
    }
    await shot(page, `score-${game}`);
    await button(page, /^Spiel beenden/).click();
    for (const i of [0, 1]) {
      await page.getByPlaceholder("Nachname").nth(i).fill(`Captain ${i + 1}`);
      await button(page, /^Bestätigen/).first().click();
      await page.waitForTimeout(300);
    }
    // stays disabled for a tied knockout game: plan an "OT"
    await button(page, "Ergebnis abschicken").click();
    await page.getByText("Ergebnis gesendet").waitFor();
    const result = (await games(page, gameday)).find((g) => g.id === Number(game));
    console.log(result.standing, home, result.final_score.home, ":", result.final_score.away, away);
  },

  // Plays what the bracket has resolved, round by round. The lower team id wins.
  // A game somebody has started is locked to that device, so it is left alone.
  async play({ context, page }, gameday) {
    const csrf = (await context.cookies(BASE)).find((c) => c.name === "csrftoken").value;
    const send = async (method, url, data) => {
      const r = await page.request.fetch(BASE + url, {
        method, data: JSON.stringify(data),
        headers: { "X-CSRFToken": csrf, Referer: `${BASE}/`, "Content-Type": "application/json" },
      });
      if (!r.ok()) throw new Error(`${method} ${url} ${r.status()} ${(await r.text()).slice(0, 200)}`);
    };
    for (let count = 0; ; ) {
      const open = (await games(page, gameday)).filter((g) => g.status !== "beendet");
      const ready = open.filter((g) => g.status === "Geplant" && g.results.length === 2 && g.results.every((r) => r.team_id && !PLACEHOLDER.test(r.team_name)));
      if (!ready.length) return console.log(`played ${count}, still open:`, open.map((g) => `${g.id} ${g.standing} ${g.status}`));
      // up to four at a time, like parallel fields
      await Promise.all(ready.slice(0, 4).map(async (g) => {
        const [home, away] = [g.results.find((r) => r.isHome), g.results.find((r) => !r.isHome)];
        const winner = home.team_id < away.team_id ? "home" : "away";
        const event = (e) => send("POST", `/api/game/${g.id}/events`, { events: [e], client_id: crypto.randomUUID() });
        await send("PUT", `/api/game/${g.id}/setup`, {
          ctResult: "away", direction: "Nord", fhPossession: "home", qbHome: null, qbAway: null, device_id: crypto.randomUUID(),
        });
        await event({ type: "possession", code: "home", side: "home" });
        await event({ type: "score", code: "touchdown", side: winner, player: 3, period: 1 });
        await event({ type: "score", code: "pat1", side: winner, player: 3, period: 1 });
        await event({ type: "period", code: "half_time", side: null });
        await event({ type: "score", code: "touchdown", side: winner, player: 5, period: 2 });
        await send("PUT", `/api/game/${g.id}/finalize`, { homeCaptain: "A", awayCaptain: "B", note: "" });
        console.log(g.standing, home.team_name, "-", away.team_name, "winner:", winner);
      }));
      count += Math.min(ready.length, 4);
    }
  },

  async table({ page }, ...gamedays) {
    const table = {};
    for (const gameday of gamedays) {
      for (const g of await games(page, gameday)) {
        if (g.status !== "beendet") continue;
        const points = g.results.map((r) => (r.fh || 0) + (r.sh || 0));
        g.results.forEach((r, i) => {
          const row = (table[r.team_name] ??= { SQ: 0, EP: 0, GP: 0, PD: 0, S: 0, U: 0, N: 0, Sp: 0 });
          const [own, other] = [points[i], points[1 - i]];
          row.EP += own;
          row.GP += other;
          row.PD += own - other;
          row[own > other ? "S" : own === other ? "U" : "N"] += 1;
          row.Sp += 1;
          row.SQ = Number(((row.S + row.U / 2) / row.Sp).toFixed(3));
        });
      }
    }
    console.table(Object.fromEntries(Object.entries(table).sort(([, a], [, b]) => b.SQ - a.SQ || b.PD - a.PD)));
  },
};

(async () => {
  const [name, ...args] = process.argv.slice(2);
  if (!commands[name]) {
    console.error(`usage: node journey.js <${Object.keys(commands).join(" | ")}> ...`);
    process.exit(2);
  }
  fs.mkdirSync(OUT, { recursive: true });
  const session = await open(["passcheck", "score"].includes(name));
  try {
    await commands[name](session, ...args);
  } catch (error) {
    await shot(session.page, `failed-${name}`).catch(() => {});
    console.error("FAILED", name, error.message);
    process.exitCode = 1;
  } finally {
    await session.browser.close();
  }
})();
