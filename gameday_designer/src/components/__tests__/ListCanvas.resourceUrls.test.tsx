/**
 * Regression test for designer resource URLs after the grouped-props / context
 * split (stack 2774).
 *
 * The live designer-state payload carries no `id` in `state_data.metadata`, so
 * the metadata accordion relies on the route-provided `gamedayId` to load and
 * save `resource_urls`. ListCanvas must forward `data.gamedayId` to
 * MetadataTeamPoolRow; dropping it silently disabled resource URL editing.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import '@testing-library/jest-dom';
import ListCanvas from '../ListCanvas';
import { DesignerListProvider } from '../list/context/DesignerListContext';
import { defaultDesignerCanvasProps } from './designerCanvasTestProps';
import type { ListCanvasProps } from '../ListCanvas';
import type { GamedayMetadata } from '../../types/flowchart';
import i18n from '../../i18n/testConfig';

const { gamedayApi } = vi.hoisted(() => ({
  gamedayApi: {
    listSeasons: vi.fn(),
    listLeagues: vi.fn(),
    getGameday: vi.fn(),
    patchGameday: vi.fn(),
  },
}));

vi.mock('../../hooks/api/useGamedayMetadataActions', () => ({
  useGamedayMetadataActions: () => gamedayApi,
}));

/** Metadata as it arrives from `/designer-state/`: no `id` key. */
const metadataWithoutId = {
  name: 'Test Gameday',
  date: '2026-05-01',
  start: '10:00',
  format: '6_2',
  author: 1,
  address: 'Test Field',
  season: 1,
  league: 1,
  status: 'DRAFT',
} as unknown as GamedayMetadata;

const GAMEDAY_ID = 634;

function buildProps(
  overrides: Partial<Pick<ListCanvasProps, 'metadata'>> = {}
): ListCanvasProps {
  const base = defaultDesignerCanvasProps();
  return {
    ...base,
    data: { ...base.data, gamedayId: GAMEDAY_ID },
    metadata: {
      ...base.metadata,
      metadata: metadataWithoutId,
      ...overrides.metadata,
    },
  };
}

function renderCanvas(props: ListCanvasProps = buildProps()) {
  return render(
    <DesignerListProvider
      value={{
        data: props.data,
        selection: props.selection,
        actions: props.actions,
        view: props.view,
      }}
    >
      <ListCanvas {...props} />
    </DesignerListProvider>
  );
}

describe('ListCanvas - resource URLs keep the route gameday id', () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    await i18n.changeLanguage('en');
    gamedayApi.listSeasons.mockResolvedValue([]);
    gamedayApi.listLeagues.mockResolvedValue([]);
    gamedayApi.getGameday.mockResolvedValue({
      ...metadataWithoutId,
      id: GAMEDAY_ID,
      resource_urls: [
        { id: 5, url: 'https://twitch.tv/live', description: 'Livestream' },
      ],
    });
    gamedayApi.patchGameday.mockResolvedValue({
      ...metadataWithoutId,
      id: GAMEDAY_ID,
      resource_urls: [],
    });
  });

  it('loads resource URLs with data.gamedayId when metadata has no id', async () => {
    renderCanvas();

    await waitFor(() => {
      expect(gamedayApi.getGameday).toHaveBeenCalledWith(GAMEDAY_ID);
    });

    expect(await screen.findByDisplayValue('Livestream')).toBeInTheDocument();
    expect(
      screen.getByDisplayValue('https://twitch.tv/live')
    ).toBeInTheDocument();
  });

  it('saves resource URLs with data.gamedayId when metadata has no id', async () => {
    gamedayApi.getGameday.mockResolvedValue({
      ...metadataWithoutId,
      id: GAMEDAY_ID,
      resource_urls: [],
    });
    renderCanvas();

    await waitFor(() => {
      expect(gamedayApi.getGameday).toHaveBeenCalledWith(GAMEDAY_ID);
    });

    await userEvent.click(screen.getByTestId('resource-url-add'));
    await userEvent.type(
      screen.getByTestId('resource-url-description'),
      'Ticker'
    );
    await userEvent.type(
      screen.getByTestId('resource-url-url'),
      'https://example.com/ticker'
    );
    fireEvent.blur(screen.getByTestId('resource-url-url'));

    await waitFor(() => {
      expect(gamedayApi.patchGameday).toHaveBeenCalledWith(GAMEDAY_ID, {
        resource_urls: [
          { url: 'https://example.com/ticker', description: 'Ticker' },
        ],
      });
    });
  });
});
