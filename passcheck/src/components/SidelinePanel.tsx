import { Badge, Form, Table } from "react-bootstrap";
import { SidelineEntry } from "../common/types";

type Props = {
  entries: SidelineEntry[];
  onToggle(id: number): void;
};

/**
 * The non-playing squad of the gameday (Trainer, Physio, ...).
 *
 * Presented like the player roster table: one row per sideline entry with the
 * role instead of a jersey, the name and the pass number, plus a checkbox for
 * presence saved with the roster PUT. A banned entry cannot be ticked, exactly
 * like a banned player.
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
      <Table bordered hover size="sm" className="rounded-table">
        <thead>
          <tr>
            <th className="table-border">Anwesend</th>
            <th className="table-border">Rolle</th>
            <th className="table-border">Name</th>
            <th className="table-border">Passnr</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr
              key={entry.id}
              className={
                entry.isBanned
                  ? "disabled-row"
                  : entry.present
                    ? "table-success"
                    : ""
              }
            >
              <td className="table-border">
                <Form.Check
                  id={`sideline-${entry.id}`}
                  type="checkbox"
                  checked={entry.present && !entry.isBanned}
                  disabled={entry.isBanned}
                  onChange={() => onToggle(entry.id)}
                  aria-label={`${entry.first_name} ${entry.last_name} (${entry.role})`}
                />
              </td>
              <td className="table-border">{entry.role}</td>
              <td className="table-border">
                <span>
                  {entry.first_name} {entry.last_name}
                </span>
                {entry.isBanned && (
                  <span className="text-danger"> – {entry.validationError}</span>
                )}
              </td>
              <td className="table-border">{entry.pass_number}</td>
            </tr>
          ))}
        </tbody>
      </Table>
    </div>
  );
}

export default SidelinePanel;
