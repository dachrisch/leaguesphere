import React from 'react';
import {render, screen} from '@testing-library/react';
import {afterAll, describe, expect, it} from 'vitest';

import i18n from '../i18n/testConfig';
import Timer from '../components/layout/Timer';
import Gamedays from '../components/scorecard/Gamedays';

describe('scorecard renders in both languages', () => {
  afterAll(async () => {
    await i18n.changeLanguage('de');
  });

  it('renders German by default', () => {
    render(<Timer isOn={false} durationInSeconds={60} />);

    expect(
      screen.getByText(/verbleibende Spielzeitunterbrechung/),
    ).toBeInTheDocument();
  });

  it('renders English from the catalog', async () => {
    await i18n.changeLanguage('en');

    render(<Timer isOn={false} durationInSeconds={60} />);

    expect(
      screen.getByText(/remaining game time interruption/),
    ).toBeInTheDocument();
  });

  it('renders the gameday picker from the catalog', async () => {
    await i18n.changeLanguage('en');

    render(<Gamedays gamedays={[]} onClick={() => {}} />);

    expect(screen.getByText('No gamedays available')).toBeInTheDocument();
    expect(screen.getByText('Please pick a gameday')).toBeInTheDocument();
  });
});
