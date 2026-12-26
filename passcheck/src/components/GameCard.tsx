import {useTranslation} from 'react-i18next';
import {Badge, Button, Card} from 'react-bootstrap';
import {TEAM_URL} from '../common/routes';
import {Game} from '../common/types';

type Props = {
  game: Game;
};

function GameCard({game}: Props) {
  const {t} = useTranslation();
  return (
    <div className='card-div'>
      <Card>
        <Card.Header>
          {t('ui:gameCard.header', {
            time: game.scheduled.slice(0, 5),
            field: game.field,
          })}
        </Card.Header>
        <Card.Body>
          <div className='d-grid gap-2'>
            {(['home', 'away'] as const).map((side) => {
              const team = game[side];
              if (team.isCheckable === false) {
                return (
                  <div
                    key={side}
                    className='d-flex justify-content-between align-items-center gap-2 border rounded px-3 py-2 text-muted'
                  >
                    <span className='text-break'>{team.name}</span>{' '}
                    <small>{t('ui:gameCard.undecided')}</small>
                  </div>
                );
              }
              return (
                <Button
                  key={side}
                  href={`#${TEAM_URL}/${team.id}/gameday/${game.gameday_id}`}
                  variant='outline-secondary'
                  size='lg'
                  className='d-flex justify-content-between align-items-center gap-2 text-start'
                >
                  <span className='text-break'>{team.name}</span>{' '}
                  <Badge bg={team.isChecked ? 'success' : 'primary'}>
                    {team.isChecked ? t('ui:gameCard.checked') : t('ui:gameCard.open')}
                  </Badge>
                </Button>
              );
            })}
          </div>
        </Card.Body>
      </Card>
    </div>
  );
}

export default GameCard;
