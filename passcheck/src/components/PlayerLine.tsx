import {useTranslation} from 'react-i18next';
import {Player} from '../common/types';

type Props = {
  playersData: Player;
};

function PlayerLine({playersData: player}: Props) {
  const {t} = useTranslation();
  return (
    <>
      <td className='table-border'>{player.jersey_number}</td>
      <td className='table-border'>
        <span>
          {player.first_name} {player.last_name}
        </span>
        {player.foreigner_marker && (
          <span
            className="badge bg-info text-dark ms-1"
            title={t('ui:playerLine.foreignerTitle')}
          >
            {'A'}
          </span>
        )}
        {player.has_youth_pass && (
          <span
            className="badge bg-info text-dark ms-1"
            title={t('ui:playerLine.youthTitle')}
          >
            {'J'}
          </span>
        )}
      </td>
      <td className='table-border'>{player.pass_number}</td>
    </>
  );
}

export default PlayerLine;
