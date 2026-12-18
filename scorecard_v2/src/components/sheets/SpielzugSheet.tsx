import {
  useEffect,
  useLayoutEffect,
  useRef,
  type ComponentType,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import { LABEL } from "../../app/vocabulary";

import type { PlayResult, PlayType } from "./PlaySheet";
import {
  ArrowRight,
  Football,
  Play,
  PlusCircle,
  Shield,
  SwapArrows,
  User,
  Whistle,
  type IconProps,
} from "../icons";
import Sheet from "./Sheet";

/** The entries behind the old **Mehr** menu: the plays live beside them. */
export type SpielzugPick =
  | "first"
  | "turnover"
  | "challenge"
  | "fieldpos"
  | "quarterback"
  | "safety"
  | "overtime";

interface Tile {
  /** Number key that picks the tile, as shown in the label's hint. */
  key: string;
  /** The tile's visible label, resolved with the active translator. */
  label: (t: (key: string) => string) => string;
  Icon: ComponentType<IconProps>;
  /** A play tile opens the play wizard on this type. */
  play?: { type: PlayType; result?: PlayResult };
  /** Every other tile runs the handler the old menu row ran. */
  pick?: SpielzugPick;
}

/**
 * The sheet's entries, in the order the number keys pick them.
 *
 * The plays come first because they are the entry an official makes on almost
 * every snap; the rarer scores and the game phases follow. "1st Down" stays
 * here although the board has its own tile: that tile saves on the tap and
 * offers the jersey afterwards, while this row opens the form with the jersey
 * picker, so neither replaces the other.
 */
const PLAYS: Tile[] = [
  { key: "1", label: () => LABEL.pass, Icon: Play, play: { type: "pass" } },
  { key: "2", label: () => LABEL.run, Icon: ArrowRight, play: { type: "run" } },
];

const OTHERS: Tile[] = [
  { key: "3", label: () => LABEL.turnover, Icon: SwapArrows, pick: "turnover" },
  { key: "4", label: (t) => t("ui:play.spielzug.firstDown"), Icon: ArrowRight, pick: "first" },
  { key: "5", label: (t) => t("ui:play.spielzug.safety"), Icon: Shield, pick: "safety" },
  { key: "6", label: () => LABEL.challenge, Icon: Whistle, pick: "challenge" },
  // No number key: 7 was freed when the Mehr menu went, and the tile is a
  // setup correction, not a per-snap entry.
  { key: "", label: (t) => t("ui:play.spielzug.qb"), Icon: User, pick: "quarterback" },
];

const PHASE: Tile[] = [
  { key: "0", label: () => LABEL.overtime, Icon: PlusCircle, pick: "overtime" },
  { key: "", label: () => LABEL.field_position, Icon: Football, pick: "fieldpos" },
];

const TILES = [...PLAYS, ...OTHERS, ...PHASE];

/**
 * **Spielzug**: the one tile for the snap's entry.
 *
 * It replaces the four play tiles and the **Mehr** menu of the board: the
 * plays open the play wizard they always opened, the rarer entries (short-form
 * touchdown, turnover, first down, safety, challenge) and the game phases
 * (overtime, the spot) run the handlers the menu rows ran. The number keys
 * pick a tile, so a desktop official keeps the same speed as before.
 */
export default function SpielzugSheet({
  disabled = false,
  onClose,
  onPick,
  onPlay,
}: {
  disabled?: boolean;
  onClose: () => void;
  onPick: (pick: SpielzugPick) => void;
  onPlay: (type: PlayType, result?: PlayResult) => void;
}) {
  const { t } = useTranslation();
  // The keydown listener stays subscribed and reads the latest handlers, as
  // `useTrackingShortcuts` does: re-subscribing while the sheet is open kept
  // the previous listener live for a render.
  const handlers = useRef({ disabled, onPick, onPlay });
  useLayoutEffect(() => {
    handlers.current = { disabled, onPick, onPlay };
  });

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if (
        event.defaultPrevented ||
        event.repeat ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.shiftKey
      ) {
        return;
      }
      const tile = TILES.find((entry) => entry.key === event.key);
      if (tile === undefined) {
        return;
      }
      event.preventDefault();
      const latest = handlers.current;
      if (latest.disabled) {
        return;
      }
      if (tile.play !== undefined) {
        latest.onPlay(tile.play.type, tile.play.result);
      } else if (tile.pick !== undefined) {
        latest.onPick(tile.pick);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const activate = (tile: Tile): void => {
    if (tile.play !== undefined) {
      onPlay(tile.play.type, tile.play.result);
      return;
    }
    if (tile.pick !== undefined) {
      onPick(tile.pick);
    }
  };

  const group = (aria: string, tiles: Tile[], large = false): ReactNode => (
    <div
      aria-label={aria}
      className={large ? "spielzuggrid spielzuggrid-plays" : "spielzuggrid"}
      role="group"
    >
      {tiles.map((tile) => {
        const label = tile.label(t);
        return (
          <button
            className="action"
            disabled={disabled}
            key={label}
            onClick={() => activate(tile)}
            type="button"
          >
            <tile.Icon className="action-icon" size={22} />
            <span>{label}</span>
            {tile.key === "" ? null : (
              <span aria-hidden="true" className="spielzugkey">
                {tile.key}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );

  return (
    <Sheet onClose={onClose} title={t("ui:play.spielzug.title")}>
      <p className="sheetnote">
        {t("ui:play.spielzug.note")}
      </p>
      {group(t("ui:play.spielzug.title"), PLAYS, true)}
      <h3 className="sheetsection">{t("ui:play.spielzug.more")}</h3>
      {group(t("ui:play.spielzug.more"), OTHERS)}
      <h3 className="sheetsection">{t("ui:play.spielzug.phase")}</h3>
      {group(t("ui:play.spielzug.phase"), PHASE)}
    </Sheet>
  );
}
