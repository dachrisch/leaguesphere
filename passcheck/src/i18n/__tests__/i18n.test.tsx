import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import type { Player } from '../../common/types';
import PlayerLine from '../../components/PlayerLine';
import i18n from '../testConfig';

const PLAYER: Player = {
  id: 1,
  jersey_number: 7,
  first_name: 'Anna',
  last_name: 'Muster',
  pass_number: 42,
  isSelected: false,
  foreigner_marker: true,
  has_youth_pass: true,
};

function renderPlayer() {
  render(
    <table>
      <tbody>
        <tr>
          <PlayerLine playersData={PLAYER} />
        </tr>
      </tbody>
    </table>,
  );
}

afterEach(async () => {
  await i18n.changeLanguage('de');
});

describe('passcheck i18n', () => {
  it('renders a player line in English and keeps <html lang> in step', async () => {
    await i18n.changeLanguage('en');
    renderPlayer();

    expect(screen.getByTitle('A – foreign player marker')).toBeInTheDocument();
    expect(screen.getByTitle('J – youth pass')).toBeInTheDocument();
    expect(document.documentElement.lang).toBe('en');
  });

  it('stays German by default', () => {
    renderPlayer();

    expect(
      screen.getByTitle('A – Ausländerkennzeichnung'),
    ).toBeInTheDocument();
    expect(document.documentElement.lang).toBe('de');
  });
});
