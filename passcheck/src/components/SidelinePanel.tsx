import { useState } from "react";
import { Badge, Table } from "react-bootstrap";
import { SidelineEntry } from "../common/types";
import SidelineModal from "./SidelineModal";

type Props = {
  entries: SidelineEntry[];
  onToggle(id: number): void;
};

/**
 * The non-playing squad of the gameday (Trainer, Physio, ...).
 *
 * Presented like the player roster table: one row per sideline entry with the
 * role instead of a jersey, the name and the pass number. Clicking a row opens
 * the detail popup where the official selects or skips the person, saved with
 * the roster PUT. A banned entry cannot be selected, exactly like a banned
 * player.
 */
function SidelinePanel({ entries, onToggle }: Props) {
  const [modalVisible, setModalVisible] = useState<boolean>(false);
  const [currentIndex, setCurrentIndex] = useState<number>(0);

  if (entries.length === 0) {
    return null;
  }
  const present = entries.filter((entry) => entry.present).length;
  const currentEntry = entries[Math.min(currentIndex, entries.length - 1)];

  const handleClose = () => {
    setCurrentIndex(0);
  };

  const nextEntry = (value: number | null) => {
    if (value === null) {
      setModalVisible(false);
      return;
    }
    if (value === -1) {
      setCurrentIndex((index) => Math.max(0, index - 1));
      return;
    }
    if (currentIndex + 1 >= entries.length) {
      setModalVisible(false);
      setCurrentIndex(0);
      return;
    }
    setCurrentIndex(currentIndex + 1);
  };

  return (
    <div className="mb-3" data-testid="sideline-panel">
      <h5>
        Sideline{" "}
        <Badge bg="info" text="dark">
          {present} von {entries.length} anwesend
        </Badge>
        {present > 0 && (
          <>
            {" "}
            <Badge bg="success">
              <i className="bi bi-check-lg" style={{ fontSize: "1rem" }}></i>
              {"  "}
              {present}
            </Badge>
          </>
        )}
      </h5>
      <Table bordered hover size="sm" className="rounded-table">
        <thead>
          <tr>
            <th className="table-border">Rolle</th>
            <th className="table-border">Name</th>
            <th className="table-border">Passnr</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry, index) => (
            <tr
              className={
                entry.isBanned
                  ? "disabled-row"
                  : entry.present
                    ? "table-success"
                    : ""
              }
              key={entry.id}
              onClick={() => {
                setCurrentIndex(index);
                setModalVisible(true);
              }}
            >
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
      <SidelineModal
        modalVisible={modalVisible}
        handleClose={handleClose}
        nextEntry={nextEntry}
        entry={currentEntry}
        onToggle={onToggle}
      />
    </div>
  );
}

export default SidelinePanel;
