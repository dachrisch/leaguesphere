import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import Button from "react-bootstrap/Button";
import Modal from "react-bootstrap/Modal";
import { Player } from "../common/types";
import Validator from "../utils/validation";
import { Alert } from "react-bootstrap";
import { trackEvent } from "../trackEvent";

interface Props {
  modalVisible: boolean;
  handleClose(): void;
  nextPlayer(value: number | null): void;
  player: Player;
  validator: Validator;
}

function PlayerModal({
  modalVisible,
  handleClose,
  nextPlayer,
  player,
  validator,
}: Props) {
  const {t} = useTranslation();
  const [click, setClick] = useState<number>(0);
  const [jerseyNumber, setJerseyNumber] = useState<number | string>(
    player.jersey_number
  );
  const [errorMessages, setErrorMessages] = useState<string[]>([]);
  const [showSuccessMessage, setShowSuccessMessage] = useState<boolean>(false);
  let timeoutTillNextPlayer = 500;
  if (import.meta.env.MODE === "development") {
    timeoutTillNextPlayer = 200;
  }
  useEffect(() => {
    const timer = setTimeout(() => {
      // simple click
      setClick(0);
    }, 250);
    // the duration between this click and the previous one
    // is less than the value of delay = double-click
    if (click === 2) {
      handleDoubleClick();
    }

    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [click]);
  useEffect(() => {
    setJerseyNumber(player.jersey_number);
  }, [player]);

  const update = () => {
    // A ban and the reached A-player limit are not overridable: the
    // double-click confirm still applies to the other validation errors
    // (max gamedays, max subs, max strength).
    if ((player.isBanned || player.isMarkerLimitReached) && !player.isSelected) {
      return;
    }
    if (!isJerseyNumberValid(`${jerseyNumber}`) || errorMessages.length > 0) {
      return;
    }
    setShowSuccessMessage(true);
    player.isSelected = !player.isSelected;
    player.jersey_number = Number(jerseyNumber);

    // Track player eligibility event
    trackEvent('player_eligibility_checked', {
      player_id: player.id,
      player_name: `${player.first_name} ${player.last_name}`,
      status: player.isSelected ? 'approved' : 'removed',
      jersey_number: Number(jerseyNumber),
    });

    setTimeout(() => {
      // only move on to next player if player is checked
      if (player.isSelected === true) {
        nextPlayer(1);
      }
      setShowSuccessMessage(false);
    }, timeoutTillNextPlayer);
  };

  const handleDoubleClick = () => {
    const isSure = window.confirm(t('ui:playerModal.confirmEligibility'));
    if (isSure) {
      update();
    }
  };
  const isJerseyNumberValid = (value: string) => {
    if (!isNaN(Number(value))) {
      const jersNumber = Number(value);
      setJerseyNumber(jersNumber);
      const errors = validator.validateAndGetErrors({
        ...player,
        jersey_number: jersNumber,
      });
      setErrorMessages(errors);
      return errors.length === 0;
    } else {
      setJerseyNumber("");
      setErrorMessages([t('ui:playerModal.jerseyMustBeNumber')]);
    }
    return false;
  };

  const middleLabel = player.isSelected
    ? t('ui:personNav.remove')
    : t('ui:personNav.confirm');

  return (
    <>
      <Modal
        show={modalVisible}
        onHide={() => {
          handleClose();
          setErrorMessages([]);
          nextPlayer(null);
        }}
        backdrop="static"
        keyboard={false}
      >
        <Modal.Header closeButton>
          <Modal.Title>
            {player.first_name} {player.last_name}
            {player.foreigner_marker && (
              <span
                className="badge bg-info text-dark ms-1"
                title={t('ui:playerLine.foreignerTitle')}
              >
                A
              </span>
            )}
            {player.has_youth_pass && (
              <span
                className="badge bg-info text-dark ms-1"
                title={t('ui:playerLine.youthTitle')}
              >
                J
              </span>
            )}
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
                value={`${player.first_name} ${player.last_name}`}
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
                value={player.pass_number}
              />
            </div>
          </div>
          <div className="row mb-2 align-items-center">
            <div className="col-4">{t('ui:common.jerseyNumber')}:</div>
            <div className="col-8">
              <input
                type="text"
                required
                disabled={player.isSelected || !!player.validationError}
                className="form-control"
                id="exampleFormControlInput1"
                placeholder={t('ui:common.jerseyNumber')}
                value={jerseyNumber ?? ""}
                onChange={(event) => isJerseyNumberValid(event.target.value)}
              />
            </div>
          </div>
          {player.validationError && (
            <div className="row text-bg-danger">
              <div className="col-4">{t('ui:common.attention')}:</div>
              <div className="col-8">{player.validationError}</div>
            </div>
          )}
          {errorMessages.length > 0 && (
            <div className="row text-bg-danger">
              <div className="col-4">{t('ui:common.error')}:</div>
              <div className="col-8">
                {errorMessages.map((errorMessage: string, index: number) => (
                  <div key={index}>
                    {errorMessage}
                    <br />
                  </div>
                ))}
              </div>
            </div>
          )}
          <div className="row">
            <div className="col">
              {showSuccessMessage && (
                <>
                  {player.isSelected && (
                    <Alert variant="success">
                      {t('ui:playerModal.personAdded')}
                    </Alert>
                  )}
                  {!player.isSelected && (
                    <Alert variant="success">
                      {t('ui:playerModal.personRemoved')}
                    </Alert>
                  )}
                </>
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
            onClick={() => {
              nextPlayer(-1);
              setErrorMessages([]);
            }}
          >
            <i className="bi bi-arrow-left" aria-hidden="true"></i>
          </Button>
          {player.validationError && (
            <>
              {!player.isSelected && (
                <Button
                  variant={"danger"}
                  className="modal-button-middle"
                  aria-label={middleLabel}
                  style={{ opacity: 0.5 }}
                  disabled={showSuccessMessage || !!player.isMarkerLimitReached}
                  onClick={() => {
                    setClick(click + 1);
                  }}
                >
                  <i className="bi bi-check2" aria-hidden="true"></i>
                </Button>
              )}
              {player.isSelected && (
                <Button
                  variant={"danger"}
                  className="modal-button-middle"
                  aria-label={middleLabel}
                  disabled={showSuccessMessage}
                  onClick={() => update()}
                >
                  <i className="bi bi-x-lg" aria-hidden="true"></i>
                </Button>
              )}
            </>
          )}
          {!player.validationError && (
            <Button
              variant={player.isSelected ? "danger" : "success"}
              className="modal-button-middle"
              aria-label={middleLabel}
              disabled={showSuccessMessage}
              onClick={() => {
                update();
              }}
            >
              {!player.isSelected && <i className="bi bi-check2" aria-hidden="true"></i>}
              {player.isSelected && <i className="bi bi-x-lg" aria-hidden="true"></i>}
            </Button>
          )}
          <Button
            variant="secondary"
            className="modal-button-right ms-auto"
            aria-label={t('ui:personNav.next')}
            disabled={showSuccessMessage}
            onClick={() => {
              nextPlayer(1);
              setErrorMessages([]);
            }}
          >
            <i className="bi bi-arrow-right" aria-hidden="true"></i>
          </Button>
        </Modal.Footer>
      </Modal>
    </>
  );
}

export default PlayerModal;
