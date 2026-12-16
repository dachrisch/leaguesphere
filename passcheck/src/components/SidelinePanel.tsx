import { Badge, Form } from "react-bootstrap";
import { SidelineEntry } from "../common/types";

type Props = {
  entries: SidelineEntry[];
  onToggle(id: number): void;
};

/**
 * The non-playing squad of the gameday (Trainer, Physio, ...).
 *
 * A sideline entry has no jersey and is not part of the player strength: its
 * only question is presence, saved with the roster PUT. A banned entry cannot
 * be ticked, exactly like a banned player.
 */
function SidelinePanel({ entries, onToggle }: Props) {
  if (entries.length === 0) {
    return null;
  }
  const present = entries.filter((entry) => entry.present).length;
  return (
    <div className="mb-3" data-testid="sideline-panel">
      <h5>
        Sideline{" "}
        <Badge bg="info" text="dark">
          {present} von {entries.length} anwesend
        </Badge>
      </h5>
      {entries.map((entry) => (
        <Form.Check
          key={entry.id}
          id={`sideline-${entry.id}`}
          type="checkbox"
          checked={entry.present && !entry.isBanned}
          disabled={entry.isBanned}
          onChange={() => onToggle(entry.id)}
          label={
            <>
              {entry.first_name} {entry.last_name} ({entry.role})
              {entry.isBanned && (
                <span className="text-danger"> – {entry.validationError}</span>
              )}
            </>
          }
        />
      ))}
    </div>
  );
}

export default SidelinePanel;
