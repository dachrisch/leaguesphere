import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { t } from "../../i18n/translate";
import type { Licence } from "../../screens/game-setup/crew";
import DirectionText, { type Direction } from "../DirectionText";
import Sheet from "./Sheet";

/**
 * One crew slot as the start confirmation restates it.
 *
 * `label` is the league's display name for the position, `name` the person
 * stored in it as the screen can display it — which is `null` both for an empty
 * slot **and** for a linked official the team list cannot resolve. `filled` is
 * the slot's own state (`official` set or a non-blank name) and is what decides
 * whether a required slot is missing: a crewed gameday whose names are unknown
 * must still start. `freetext` marks a guest who is only a string, `required`
 * the league's completeness flag, `editable` whether this screen can still
 * change the slot at all — a duplicate row or a position the league does not
 * configure is shown but cannot be fixed here, so it never becomes the reason a
 * start is refused.
 * `licence` is the same verdict and label the preparation screen shows for
 * the slot (`licenceOf(slot)`).
 */
export interface StartCrewLine {
  label: string;
  name: string | null;
  filled: boolean;
  freetext: boolean;
  required: boolean;
  editable: boolean;
  duplicate: boolean;
  licence: Licence;
}

/** Everything the confirmation needs to decide whether the start may happen. */
export interface StartFacts {
  crew: StartCrewLine[];
  /** Team that won the toss, `null` while nobody was chosen. */
  tossTeam: string | null;
  /** Team with the opening possession, `null` while nobody was chosen. */
  possessionTeam: string | null;
  direction: Direction | null;
}

export interface StartConfirmationProps extends StartFacts {
  home: string | null;
  away: string | null;
  /** Kick-off time as the header shows it (`formatGameTime`). */
  time: string;
  field: number;
  /** Tri-state from the games list: `undefined` means "not reported". */
  passcheck: boolean | undefined;
  licenceIssues: { name: string; role: string }[];
  /** Second tap: the caller writes the setup and starts the game. */
  onStart: () => void;
  onClose: () => void;
}

/** At least a first and a last name — the free-text rule from the crew picker. */
function hasBothNames(name: string): boolean {
  return name.trim().split(/\s+/).filter((part) => part !== "").length >= 2;
}

/**
 * The German reasons that keep the game from starting; empty when it may.
 *
 * A wrong setup entry costs the whole game, so incomplete input is refused with
 * a specific reason instead of being confirmed. The test is always the slot's
 * own state, never the display name: a linked official the team list cannot
 * resolve has no name, and refusing that would strand a fully crewed gameday.
 * Only slots this screen can still edit are judged — a required slot the league
 * does not configure, or a duplicate row, is a data problem the operator cannot
 * fix here. A free-text name only has to carry both names where the league
 * requires the slot; an optional guest called "N.N." is restated but not
 * refused.
 */
export function startBlockers(facts: StartFacts): string[] {
  const blockers: string[] = [];
  for (const line of facts.crew) {
    if (!line.editable) {
      continue;
    }
    if (!line.filled) {
      if (line.required) {
        blockers.push(
          t("ui:start.blocker.missingRequired", { role: line.label }),
        );
      }
      continue;
    }
    if (
      line.required &&
      line.freetext &&
      line.name !== null &&
      !hasBothNames(line.name)
    ) {
      blockers.push(
        t("ui:start.blocker.freeTextNames", {
          role: line.label,
          name: line.name,
        }),
      );
    }
  }
  if (facts.tossTeam === null) {
    blockers.push(t("ui:start.blocker.toss"));
  }
  if (facts.possessionTeam === null) {
    blockers.push(t("ui:start.blocker.possession"));
  }
  if (facts.direction === null) {
    blockers.push(t("ui:start.blocker.direction"));
  }
  return blockers;
}

function teamLabel(name: string | null): string {
  return name !== null && name.trim() !== "" ? name : "–";
}

function licenceTone(line: StartCrewLine): "ok" | "bad" | "neutral" {
  switch (line.licence.state) {
    case "valid":
      return "ok";
    case "expired":
    case "notYetValid":
      return "bad";
    case "missing":
      // A free-text guest has no linked licence; the summary does not count
      // them as an issue either, so the popup does not colour them red.
      return line.freetext ? "neutral" : "bad";
    default:
      return "neutral";
  }
}

function CrewLicence({ line }: { line: StartCrewLine }) {
  return (
    <>
      {" "}
      <span className={`startlic startlic-${licenceTone(line)}`}>
        {line.licence.label}
      </span>
    </>
  );
}

function Line({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="startrow">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/**
 * Bottom sheet between the tap on **Spiel starten** and the write.
 *
 * It restates what is about to be started — teams, kick-off and field, the crew
 * with the league's labels, toss, first possession, direction, licence warnings
 * and the passcheck — and it names what is missing instead of confirming it.
 * Nothing is written until the footer button is tapped; that single extra tap
 * is also the whole licence confirmation, so a warning never costs two extra
 * taps. The sheet says that starting writes the setup and that no clock runs:
 * v2 has no live clock, and the setup write is not a clock control.
 */
export default function StartConfirmation({
  home,
  away,
  time,
  field,
  crew,
  tossTeam,
  possessionTeam,
  direction,
  passcheck,
  licenceIssues,
  onStart,
  onClose,
}: StartConfirmationProps) {
  const { t } = useTranslation();
  const blockers = startBlockers({
    crew,
    tossTeam,
    possessionTeam,
    direction,
  });
  const blocked = blockers.length > 0;
  const duplicates = crew
    .filter((line) => line.duplicate)
    .map((line) => t("ui:start.duplicate", { role: line.label }));

  let action: string;
  if (blocked) {
    action = t("ui:start.action.missing");
  } else if (licenceIssues.length > 0) {
    action = t("ui:start.action.anyway");
  } else {
    action = t("ui:start.action.now");
  }

  return (
    <Sheet
      footer={
        <button
          aria-describedby={blocked ? "start-blockers" : undefined}
          className="startbtn"
          disabled={blocked}
          onClick={onStart}
          type="button"
        >
          {action}
        </button>
      }
      onClose={onClose}
      title={t("ui:start.title")}
    >
      <p className="sheetnote">
        {t("ui:start.note")}
      </p>

      {blocked ? (
        <div className="sheetwarn" id="start-blockers" role="alert">
          <b>{t("ui:start.blockedTitle")}</b>
          <ul>
            {blockers.map((blocker) => (
              <li key={blocker}>{blocker}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {passcheck !== true || licenceIssues.length > 0 ? (
        // What may need a decision comes first; the restatement follows.
        <div aria-label={t("ui:start.attention")} className="sheetwarn" role="status">
          <b>{t("ui:start.attention")}</b>
          <ul>
            {passcheck === false ? (
              <li>{t("ui:start.passcheckMissing")}</li>
            ) : null}
            {passcheck !== true && passcheck !== false ? (
              <li>{t("ui:start.passcheckUnknown")}</li>
            ) : null}
            {licenceIssues.length > 0 ? (
              <li>
                <b>
                  {licenceIssues.length === 1
                    ? t("ui:start.licenceOne")
                    : t("ui:start.licenceMany", {
                        count: licenceIssues.length,
                      })}
                </b>{" "}
                <span>
                  {licenceIssues
                    .map((issue) => `${issue.name} (${issue.role})`)
                    .join(", ")}
                </span>
              </li>
            ) : null}
          </ul>
          <span>{t("ui:start.canStartAnyway")}</span>
        </div>
      ) : null}

      <h3 className="sheetsection">{t("ui:start.section.game")}</h3>
      <dl className="startlist">
        <Line label={t("ui:start.label.match")}>
          {teamLabel(home)} – {teamLabel(away)}
        </Line>
        <Line label={t("ui:start.label.kickoff")}>
          {t("ui:start.kickoff", { time, field })}
        </Line>
      </dl>

      <h3 className="sheetsection">{t("ui:start.section.officials")}</h3>
      <dl className="startlist">
        {crew.map((line, index) => (
          <Line key={`${line.label}-${index}`} label={line.label}>
            {line.name !== null && line.name.trim() !== "" ? (
              <>
                {line.name}
                <CrewLicence line={line} />
                {line.freetext ? (
                  <span className="startopt">{" "}{t("ui:start.freetext")}</span>
                ) : null}
              </>
            ) : line.filled ? (
              // A linked official the team list cannot resolve: the slot is
              // staffed, only the name is unknown. Never "fehlt".
              <>
                <span className="startopt">{t("ui:start.registered")}</span>
                <CrewLicence line={line} />
              </>
            ) : line.required ? (
              <span className="startmiss">{t("ui:start.missingShort")}</span>
            ) : (
              <span className="startopt">{t("ui:start.notRequired")}</span>
            )}
          </Line>
        ))}
      </dl>
      {duplicates.length > 0 ? (
        <p className="sheetwarn">{duplicates.join(" ")}</p>
      ) : null}
      <p className="sheetnote">
        {t("ui:start.requiredNote")}
      </p>

      <h3 className="sheetsection">{t("ui:start.section.toss")}</h3>
      <dl className="startlist">
        <Line label={t("ui:start.label.toss")}>
          {tossTeam ?? (
            <span className="startmiss">{t("ui:start.notChosen")}</span>
          )}
        </Line>
        <Line label={t("ui:start.label.possession")}>
          {possessionTeam ?? (
            <span className="startmiss">{t("ui:start.notChosen")}</span>
          )}
        </Line>
        <Line label={t("ui:start.label.direction")}>
          {direction === null ? (
            <span className="startmiss">{t("ui:start.notChosen")}</span>
          ) : (
            <DirectionText target={direction} />
          )}
        </Line>
      </dl>

      <h3 className="sheetsection">{t("ui:start.section.checks")}</h3>
      <dl className="startlist">
        <Line label={t("ui:start.label.passcheck")}>
          {passcheck === true
            ? t("ui:start.passcheck.complete")
            : passcheck === false
              ? t("ui:start.passcheck.missing")
              : t("ui:start.passcheck.unknown")}
        </Line>
      </dl>

    </Sheet>
  );
}
