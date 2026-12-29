import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getPasscheckData } from "../common/games";
import { Game, GameList, GameOverviewInfo, Gameday } from "../common/types";
import useMessage from "../hooks/useMessage";
import { ApiError } from "../utils/api";
import GameCard from "./GameCard";
import { Form } from "react-bootstrap";
import { useNavigate, useParams } from "react-router-dom";

function GameOverview() {
  const {t} = useTranslation();
  const [games, setGames] = useState<GameList>([]);
  const [gamedays, setGamedays] = useState<Gameday[]>([]);
  const [, setOfficials] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [showAllGamedays, setShowAllGamedays] = useState<boolean>(false);
  const { setMessage } = useMessage();
  const { gamedayId } = useParams();
  const navigate = useNavigate();

  useEffect(() => {
    getPasscheckData(gamedayId)
      .then((result: GameOverviewInfo) => {
        setGames(result.games);
        setOfficials(result.officialsTeamName);
        setGamedays(result.gamedays);
        setMessage({ text: "" });
        setLoading(false);
      })
      .catch((error: ApiError) => {
        setMessage({ text: error.message });
        setLoading(false);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gamedayId]);

  return (
    <>
      {loading && <p>{t('ui:gameOverview.loading')}</p>}
      {!loading && (
        <>
          <h2>{t('ui:gameOverview.pickGame')}</h2>
          {games.map((game: Game, index: number) => (
            <GameCard key={index} game={game} />
          ))}
          <div className="row mt-5">
            <div className="col">
              <Form.Check
                type={"checkbox"}
                id="select-all-gamedays-checkbox"
                label={t('ui:gameOverview.selectAllGamedays')}
                onClick={() => {
                  setShowAllGamedays(!showAllGamedays);
                  if (showAllGamedays) {
                    navigate("/");
                  }
                }}
              />
            </div>
          </div>
          {showAllGamedays && (
            <div className="row mt-2">
              <div className="col">
                <Form.Select
                  onChange={(event) =>
                    navigate(`/gameday/${event.target.value}`)
                  }
                >
                  <option>{t('ui:gameOverview.pickGameday')}</option>
                  {gamedays.map((currentGameday, index) => (
                    <option key={index} value={currentGameday.id}>
                      {currentGameday.name}
                    </option>
                  ))}
                </Form.Select>
              </div>
            </div>
          )}
        </>
      )}
    </>
  );
}

export default GameOverview;
