import { SyntheticEvent, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Accordion,
  Badge,
  CloseButton,
  FloatingLabel,
  Form,
} from "react-bootstrap";
import Button from "react-bootstrap/Button";
import Modal from "react-bootstrap/Modal";
import { AccordionEventKey } from "react-bootstrap/esm/AccordionContext";
import { useNavigate, useParams } from "react-router-dom";
import { getRosterList, submitRoster, getApprovalUrl } from "../common/games";
import { Player, Roster, Team, TeamData } from "../common/types";
import { MessageColor } from "../context/MessageContext";
import useMessage from "../hooks/useMessage";
import { ApiError } from "../utils/api";
import Validator from "../utils/validation";
import RosterTable from "./RosterTable";
import SidelinePanel from "./SidelinePanel";
import { trackEvent } from "../trackEvent";

function RosterOverview() {
  const { t } = useTranslation();
  const { setMessage } = useMessage();
  const [modalVisible, setModalVisible] = useState<boolean>(false);
  const [showStartButton, setShowStartButton] = useState<boolean>(true);
  const [showPlayerModal, setShowPlayerModal] = useState<boolean>(false);
  const [updateFlag, setUpdateFlag] = useState<boolean>(false);
  const [isApprovalUrlLoaded, setApprovalUrlLoaded] = useState<boolean>(false);
  const [team, setTeam] = useState<Team>({
    name: t('ui:common.loading'),
    roster: [],
    sideline: [],
    validator: {},
  });
  const [loadFailed, setLoadFailed] = useState<boolean>(false);
  const [additionalTeams, setAdditionalTeams] = useState<Team[]>([]);
  const [officialName, setOfficialName] = useState<string>("");
  const [note, setNote] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [filteredAdditionalRosters, setFilteredAdditionalRosters] = useState<
    Roster[]
  >([]);
  const [filteredRoster, setFilteredRoster] = useState<Roster>([]);
  const [activeAccordionKey, setActiveAccordionKey] = useState<string[] | null>(
    null
  );
  const searchQueryRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const { teamId } = useParams();
  const { gamedayId } = useParams();
  useEffect(() => {
    getRosterList(teamId!, gamedayId!)
      .then((result: TeamData) => {
        setLoadFailed(false);
        setAdditionalTeams(result.additionalTeams);
        setTeam(result.team);
        setOfficialName(result.official_name);
        setNote(result.note);
      })
      .catch((error: ApiError) => {
        setLoadFailed(true);
        setMessage({ text: error.message });
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teamId, gamedayId]);

  useEffect(() => {
    setFilteredRoster(rosterFilter(team.roster));
    let additionalRostersFiltered: Roster[] = [];
    additionalTeams.forEach((currentTeam) => {
      additionalRostersFiltered = [
        ...additionalRostersFiltered,
        rosterFilter(currentTeam.roster),
      ];
    });
    setFilteredAdditionalRosters(additionalRostersFiltered);
    checkValidation();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchQuery, team, JSON.stringify(additionalTeams)]);
  const rosterFilter = (roster: Roster) => {
    const lowercasedQuery = searchQuery.toLowerCase();
    return roster.filter(
      (player) =>
        player.first_name.toLowerCase().includes(lowercasedQuery) ||
        player.last_name.toLowerCase().includes(lowercasedQuery) ||
        player.pass_number.toString().includes(lowercasedQuery) ||
        player.jersey_number.toString().includes(lowercasedQuery)
    );
  };
  useEffect(() => {
    if (getAllSelectedPlayers().length && officialName) {
      setShowStartButton(false);
    }
    checkValidation();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [team, additionalTeams]);

  const handleSubmit = (event: SyntheticEvent) => {
    event.preventDefault();
    setModalVisible(true);
  };
  const handleClose = () => {
    setModalVisible(false);
  };

  const handleClickEvent = () => {
    setMessage({ text: "" });
    navigate("/");
  };

  const getPlayerCounterElement = (roster: Roster) => {
    if (countCheckedPlayersFor(roster) === 0) {
      return null;
    }
    return (
      <Badge bg="success">
        <i className="bi bi-check-lg" style={{ fontSize: "1rem" }}></i>
        {"  "}
        {countCheckedPlayersFor(roster)}
      </Badge>
    );
  };

  const onSubmitRoster = () => {
    handleClose();
    const selectedPlayers = getAllSelectedPlayers();
    submitRoster({
      teamId: teamId!,
      gamedayId: gamedayId!,
      data: {
        official_name: officialName,
        note: note,
        roster: selectedPlayers,
        sideline: team.sideline.map((entry) => ({
          id: entry.id,
          present: entry.isBanned ? false : entry.present,
        })),
      },
    })
      .then(() => {
        // Track roster submission
        trackEvent('roster_submitted', {
          gameday_id: gamedayId,
          team_id: teamId,
          team_name: team.name,
          verified_count: selectedPlayers.length,
          official_name: officialName,
        });
        setMessage({
          text: t('ui:rosterOverview.saveSuccess'),
          color: MessageColor.Success,
        });
        navigate("/");
      })
      .catch((error: ApiError) => setMessage({ text: error.message }));
  };
  const additionalPlayersList = additionalTeams.flatMap((value: Team) =>
    value.roster.filter((player) => player.isSelected)
  );

  const getAllSelectedPlayers = () => {
    const selectedPlayers = team.roster.filter(
      (player: Player) => player.isSelected
    );
    return [...selectedPlayers, ...additionalPlayersList];
  };
  const countCheckedPlayersFor = (roster: Roster): number => {
    return roster.filter((player: Player) => player.isSelected).length;
  };
  const toggleSideline = (id: number) => {
    setTeam((current) => ({
      ...current,
      sideline: current.sideline.map((entry) =>
        entry.id === id ? { ...entry, present: !entry.present } : entry
      ),
    }));
  };
  const getAllRoster = () => {
    let allRoster: Roster = team.roster;
    additionalTeams.forEach((currentTeam: Team) => {
      allRoster = [...allRoster, ...currentTeam.roster];
    });
    return allRoster;
  };
  const checkValidation = () => {
    const validator = new Validator(team.validator, getAllRoster());
    validator.validateAndUpdate(setMessage);
    setUpdateFlag(!updateFlag);
  };
  const loadApprovalUrl = () => {
    setApprovalUrlLoaded(true);
    getApprovalUrl(teamId!)
      .then((redirectedUrl) => {
        // Track equipment approval access
        trackEvent('equipment_approval_opened', {
          gameday_id: gamedayId,
          team_id: teamId,
          team_name: team.name,
        });
        window.open(redirectedUrl, "_blank");
        setApprovalUrlLoaded(false);
        setMessage({ text: "" });
        checkValidation();
      })
      .catch((error: ApiError) => {
        setMessage({ text: error.message });
        setApprovalUrlLoaded(false);
      });
  };

  // Nothing to check: the message below the page says why.
  if (loadFailed) {
    return (
      <>
        <h2>{t('ui:rosterOverview.loadFailed')}</h2>
        <Button onClick={handleClickEvent} className="full-width-button mb-2">
          {t('ui:rosterOverview.backToGames')}
        </Button>
      </>
    );
  }

  const searchHint =
    additionalTeams.length > 0
      ? t('ui:rosterOverview.searchLists')
      : t('ui:rosterOverview.searchTeam', { team: team.name });

  return (
    <>
      <Button
        variant="outline-danger"
        onClick={handleClickEvent}
        className="full-width-button mt-1 mb-2"
      >
        {t('ui:rosterOverview.cancelSelection')}
      </Button>
      <h2>
        {t('ui:rosterOverview.playerList', { team: team.name })}{" "}
        {getPlayerCounterElement(getAllSelectedPlayers())}
      </h2>
      <div className="row g-2 mb-3">
        <div className="col position-relative">
          <FloatingLabel
            controlId="playerListSearch"
            label={searchHint}
          >
            <Form.Control
              type="text"
              placeholder={searchHint}
              required
              value={searchQuery}
              ref={searchQueryRef}
              onChange={(event) => {
                setSearchQuery(event.target.value);
                setActiveAccordionKey(
                  filteredAdditionalRosters.map((_, index) => `${index}`)
                );
              }}
            />
          </FloatingLabel>
          {searchQuery.length > 0 && (
            <CloseButton
              className="btn-close position-absolute top-50 translate-middle"
              style={{ right: "5px" }}
              onClick={() => {
                setSearchQuery("");
                searchQueryRef.current!.focus();
              }}
            />
          )}
        </div>
      </div>
      {showStartButton && (
        <>
          <Button
            variant="success"
            type="button"
            onClick={() => {
              // Track passcheck start
              trackEvent('passcheck_started', {
                gameday_id: gamedayId,
                team_id: teamId,
                team_name: team.name,
              });
              setShowPlayerModal(true);
              setShowStartButton(false);
            }}
            className="full-width-button mb-3"
          >
            {t('ui:rosterOverview.startPasscheck')}
          </Button>
        </>
      )}
      {!showStartButton && (
        <div className="row justify-content-center">
          <div className="col-auto">
            {t('ui:rosterOverview.clickNameToSelect')}
          </div>
        </div>
      )}
      <RosterTable
        team={team}
        filteredRoster={filteredRoster}
        showModal={showPlayerModal}
        onUpdate={checkValidation}
        allSelectedPlayers={getAllSelectedPlayers()}
        allRoster={getAllRoster()}
        onModalClose={() => {
          setShowStartButton(false);
          checkValidation();
        }}
      />
      <Accordion
        defaultActiveKey={[]}
        activeKey={activeAccordionKey}
        alwaysOpen
        onSelect={(key: AccordionEventKey) => {
          setActiveAccordionKey(
            key === activeAccordionKey ? null : (key as string[])
          );
        }}
        className="mb-2"
      >
        {filteredAdditionalRosters.map((roster: Roster, index: number) => (
          <Accordion.Item key={index} eventKey={`${index}`}>
            <Accordion.Header>
              <div className="additional-team-header">
                {additionalTeams[index].name}{" "}
                {getPlayerCounterElement(additionalTeams[index].roster)}
              </div>
            </Accordion.Header>
            <Accordion.Body>
              <RosterTable
                key={index}
                team={additionalTeams[index]}
                filteredRoster={roster}
                allSelectedPlayers={getAllSelectedPlayers()}
                allRoster={additionalTeams[index].roster}
                showModal={false}
                onUpdate={checkValidation}
                onModalClose={() => setShowStartButton(false)}
              />
            </Accordion.Body>
          </Accordion.Item>
        ))}
      </Accordion>
      <SidelinePanel entries={team.sideline} onToggle={toggleSideline} />
      <div className="mb-2">
        <Button
          variant="warning"
          type="submit"
          className="full-width-button"
          onClick={() => loadApprovalUrl()}
          disabled={isApprovalUrlLoaded}
        >
          {isApprovalUrlLoaded
            ? t('ui:rosterOverview.approvalLoading')
            : t('ui:rosterOverview.openApproval')}
        </Button>
      </div>
      {!showStartButton && (
        <form onSubmit={handleSubmit}>
          <FloatingLabel
            controlId="officialNameInput"
            label={t('ui:rosterOverview.officialNameRequired')}
            className="mb-3"
          >
            <Form.Control
              type="text"
              placeholder={t('ui:rosterOverview.officialName')}
              required
              value={officialName}
              onChange={(event) => setOfficialName(event.target.value)}
            />
          </FloatingLabel>
          <FloatingLabel
            controlId="noteInpput"
            label={t('ui:rosterOverview.notes')}
            className="mb-3"
          >
            <Form.Control
              as="textarea"
              type="textarea"
              placeholder={t('ui:rosterOverview.notesPlaceholder')}
              value={`${note ? note : ""}`}
              onChange={(event) => setNote(event.target.value)}
            />
          </FloatingLabel>
          <div>
            <Button
              variant="success"
              type="submit"
              className="full-width-button"
              disabled={
                getAllSelectedPlayers().length <
                team.validator.minimum_player_strength!
              }
            >
              {t('ui:rosterOverview.submitPassList')}
            </Button>
          </div>
        </form>
      )}

      <Modal
        show={modalVisible}
        onHide={handleClose}
        backdrop="static"
        keyboard={false}
      >
        <Modal.Header closeButton>
          <Modal.Title>{t('ui:rosterOverview.confirmPassList')}</Modal.Title>
        </Modal.Header>
        <Modal.Body>
          <div className="mb-2">
            {t('ui:rosterOverview.playerCount', {
              count: getAllSelectedPlayers().length,
            })}
          </div>
          <div className="mb-2">
            {t('ui:rosterOverview.sidelineCount', {
              count: team.sideline.filter(
                (entry) => entry.present && !entry.isBanned
              ).length,
            })}
          </div>
          <div className="mb-2">
            {t('ui:rosterOverview.team', { team: team.name })}
          </div>
          <div className="mb-2">
            {t('ui:rosterOverview.approvedBy', { name: officialName })}
          </div>
          <div>
            {t('ui:rosterOverview.notesLine', { note: note ? note : "-" })}
          </div>
        </Modal.Body>
        <Modal.Footer className="modal-footer">
          <Button variant="secondary" className="me-auto" onClick={handleClose}>
            {t('ui:common.back')}
          </Button>
          <Button
            variant="primary"
            onClick={onSubmitRoster}
            className="ms-auto"
          >
            {t('ui:rosterOverview.confirmPassList')}
          </Button>
        </Modal.Footer>
      </Modal>
    </>
  );
}

export default RosterOverview;
