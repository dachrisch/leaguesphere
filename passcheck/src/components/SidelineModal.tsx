import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Alert } from "react-bootstrap";
import Button from "react-bootstrap/Button";
import Modal from "react-bootstrap/Modal";
import { SidelineEntry } from "../common/types";

type Props = {
  modalVisible: boolean;
  handleClose(): void;
  nextEntry(value: number | null): void;
  entry: SidelineEntry;
  onToggle(id: number): void;
};

/**
 * The sideline counterpart of PlayerModal: shows the person's details and lets
 * the official select or deselect them for the gameday, or navigate to the next
 * entry without selecting them.
 */
function SidelineModal({
  modalVisible,
  handleClose,
  nextEntry,
  entry,
  onToggle,
}: Props) {
  const {t} = useTranslation();
  const [showSuccessMessage, setShowSuccessMessage] = useState<boolean>(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const timeoutTillNextEntry = 500;
  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, []);
  const toggle = () => {
    onToggle(entry.id);
    if (!entry.present) {
      setShowSuccessMessage(true);
      timerRef.current = setTimeout(() => {
        timerRef.current = null;
        setShowSuccessMessage(false);
        nextEntry(1);
      }, timeoutTillNextEntry);
    }
  };

  const middleLabel = entry.present
    ? t('ui:personNav.remove')
    : t('ui:personNav.confirm');

  return (
    <Modal
      show={modalVisible}
      onHide={() => {
        if (timerRef.current !== null) {
          clearTimeout(timerRef.current);
          timerRef.current = null;
        }
        setShowSuccessMessage(false);
        handleClose();
        nextEntry(null);
      }}
      backdrop="static"
      keyboard={false}
    >
      <Modal.Header closeButton>
        <Modal.Title>
          {entry.first_name} {entry.last_name}
        </Modal.Title>
      </Modal.Header>
      <Modal.Body>
        <div className="row mb-2 align-items-center">
          <div className="col-4">{t('ui:common.name')}:</div>
          <div className="col-8">
            <input
              type="text"
              className="form-control"
              disabled
              value={`${entry.first_name} ${entry.last_name}`}
            />
          </div>
        </div>
        <div className="row mb-2 align-items-center">
          <div className="col-4">{t('ui:common.passNumber')}:</div>
          <div className="col-8">
            <input
              disabled
              type="text"
              className="form-control"
              value={entry.pass_number}
            />
          </div>
        </div>
        <div className="row mb-2 align-items-center">
          <div className="col-4">{t('ui:table.role')}:</div>
          <div className="col-8">
            <input
              disabled
              type="text"
              className="form-control"
              value={entry.role}
            />
          </div>
        </div>
        {entry.isBanned && entry.validationError && (
          <div className="row text-bg-danger">
            <div className="col-4">{t('ui:common.attention')}:</div>
            <div className="col-8">{entry.validationError}</div>
          </div>
        )}
        <div className="row">
          <div className="col">
            {entry.present && (
              <Alert variant="success">
                {t('ui:sidelineModal.personPresent')}
              </Alert>
            )}
          </div>
        </div>
      </Modal.Body>
      <Modal.Footer className="modal-footer">
        <Button
          variant="secondary"
          className="modal-button-left me-auto"
          aria-label={t('ui:personNav.previous')}
          disabled={showSuccessMessage}
          onClick={() => nextEntry(-1)}
        >
          <i className="bi bi-arrow-left" aria-hidden="true"></i>
        </Button>
        <Button
          variant={entry.present ? "danger" : "success"}
          className="modal-button-middle"
          aria-label={middleLabel}
          disabled={showSuccessMessage || entry.isBanned}
          onClick={toggle}
        >
          {!entry.present && <i className="bi bi-check2" aria-hidden="true"></i>}
          {entry.present && <i className="bi bi-x-lg" aria-hidden="true"></i>}
        </Button>
        <Button
          variant="secondary"
          className="modal-button-right ms-auto"
          aria-label={t('ui:personNav.next')}
          disabled={showSuccessMessage}
          onClick={() => nextEntry(1)}
        >
          <i className="bi bi-arrow-right" aria-hidden="true"></i>
        </Button>
      </Modal.Footer>
    </Modal>
  );
}

export default SidelineModal;
