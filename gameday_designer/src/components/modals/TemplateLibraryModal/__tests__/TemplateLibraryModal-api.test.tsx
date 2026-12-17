/**
 * Characterization tests for the TemplateLibraryModal backend calls (N4 / FE6).
 *
 * Pins clone, delete and auto-generate before FE6 moves these calls behind
 * a hook: which call is made with which arguments, and what the user is
 * told on success and on failure.
 */

import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import TemplateLibraryModal from '../../TemplateLibraryModal';
import type { ScheduleTemplate } from '../../../../types/api';

const { designerApi } = vi.hoisted(() => ({
  designerApi: {
    listTemplates: vi.fn(),
    cloneTemplate: vi.fn(),
    deleteTemplate: vi.fn(),
    createTeamsBulk: vi.fn(),
    getLeagueTeams: vi.fn(),
    getConfig: vi.fn(),
  },
}));

// The component reaches the backend through its hook (FE6): mock the hook.
vi.mock('../../../../hooks/api/useTemplateLibraryActions', () => ({
  useTemplateLibraryActions: () => designerApi,
}));
// Hooks outside components/ still read the api module directly.
vi.mock('../../../../api/designerApi', () => ({ designerApi }));

const MINE: ScheduleTemplate = {
  id: 9,
  name: 'Mine',
  num_teams: 2,
  num_fields: 1,
  num_groups: 1,
  game_duration: 30,
  sharing: 'PRIVATE',
  association: null,
  created_by: 1,
  updated_by: 1,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

const page = (results: ScheduleTemplate[]) => ({ results, count: results.length, next: null, previous: null });

describe('TemplateLibraryModal backend calls', () => {
  beforeEach(() => {
    vi.mocked(designerApi.listTemplates).mockImplementation(async (params) =>
      params?.sharing === 'personal' ? page([MINE]) : page([])
    );
    vi.mocked(designerApi.getConfig).mockResolvedValue({
      mock_teams: true,
      permissions: {
      'template.share': true,
      'template.share_global': true,
      'team.create_mock': true,
    },
      username: 'testuser',
      avatar_url: null,
    });
    vi.mocked(designerApi.getLeagueTeams).mockResolvedValue([]);
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  const renderModal = (onNotify = vi.fn()) => {
    render(
      <TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} onNotify={onNotify} />
    );
    return onNotify;
  };

  const openClone = async () => {
    fireEvent.click(await screen.findByText('Mine'));
    fireEvent.click(await screen.findByRole('button', { name: /clone & edit/i }));
    expect(await screen.findByDisplayValue('Copy of Mine')).toBeInTheDocument();
  };

  it('clones a saved template under the new name and reports success', async () => {
    vi.mocked(designerApi.cloneTemplate).mockResolvedValue(MINE);
    const onNotify = renderModal();

    await openClone();
    fireEvent.click(screen.getByRole('button', { name: /^clone$/i }));

    await waitFor(() =>
      expect(designerApi.cloneTemplate).toHaveBeenCalledWith(9, { new_name: 'Copy of Mine' })
    );
    await waitFor(() =>
      expect(onNotify).toHaveBeenCalledWith('Template cloned successfully', 'success', 'Success')
    );
  });

  it('reports a failed clone', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.mocked(designerApi.cloneTemplate).mockRejectedValue(new Error('nope'));
    const onNotify = renderModal();

    await openClone();
    fireEvent.click(screen.getByRole('button', { name: /^clone$/i }));

    await waitFor(() =>
      expect(onNotify).toHaveBeenCalledWith('Failed to clone template', 'danger', 'Error')
    );
    consoleError.mockRestore();
  });

  const confirmDelete = async (onNotify: ReturnType<typeof vi.fn>) => {
    fireEvent.click(await screen.findByText('Mine'));
    fireEvent.click(await screen.findByRole('button', { name: /^delete$/i }));
    expect(onNotify).toHaveBeenCalledWith(
      'Delete "Mine"? This cannot be undone.',
      'warning',
      'Delete Template',
      expect.any(Function),
      10000
    );
    const onConfirm = onNotify.mock.calls[0][3] as () => Promise<void>;
    await onConfirm();
  };

  it('deletes an own saved template after confirmation and reports success', async () => {
    vi.mocked(designerApi.deleteTemplate).mockResolvedValue(undefined);
    const onNotify = renderModal();

    await confirmDelete(onNotify);

    expect(designerApi.deleteTemplate).toHaveBeenCalledWith(9);
    expect(onNotify).toHaveBeenCalledWith('Template deleted successfully', 'success', 'Success');
  });

  it('reports a failed delete', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.mocked(designerApi.deleteTemplate).mockRejectedValue(new Error('nope'));
    const onNotify = renderModal();

    await confirmDelete(onNotify);

    expect(onNotify).toHaveBeenCalledWith('Failed to delete template', 'danger', 'Error');
    consoleError.mockRestore();
  });

  const reachTeamPicker = async () => {
    fireEvent.click(await screen.findByText('Mine'));
    fireEvent.click(await screen.findByTestId('apply-template-button'));
    return screen.findByRole('button', { name: /auto-generate 2 missing teams/i });
  };

  it('auto-generates the missing teams through the bulk endpoint', async () => {
    vi.mocked(designerApi.createTeamsBulk).mockResolvedValue([
      { id: 501, name: 'Gen 1' },
      { id: 502, name: 'Gen 2' },
    ]);
    renderModal();

    fireEvent.click(await reachTeamPicker());

    await waitFor(() => expect(designerApi.createTeamsBulk).toHaveBeenCalledWith(2));
    expect(await screen.findByRole('button', { name: 'Gen 1' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Gen 2' })).toBeInTheDocument();
  });

  it('clones a builtin template into a private saved template', async () => {
    const onSaveTemplate = vi.fn().mockResolvedValue(undefined);
    const onNotify = vi.fn();
    render(
      <TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} onNotify={onNotify} onSaveTemplate={onSaveTemplate} />
    );

    fireEvent.click(await screen.findByText('6 Teams - 2 Groups of 3'));
    fireEvent.click(await screen.findByRole('button', { name: /clone & edit/i }));
    fireEvent.click(screen.getByRole('button', { name: /^clone$/i }));

    await waitFor(() =>
      expect(onSaveTemplate).toHaveBeenCalledWith(
        'Copy of 6 Teams - 2 Groups of 3',
        'Clone of built-in: 6 Teams - 2 Groups of 3',
        'PRIVATE'
      )
    );
    await waitFor(() =>
      expect(onNotify).toHaveBeenCalledWith('Template cloned successfully', 'success', 'Success')
    );
  });

  it('clones a builtin template without a save handler', async () => {
    const onNotify = renderModal();

    fireEvent.click(await screen.findByText('6 Teams - 2 Groups of 3'));
    fireEvent.click(await screen.findByRole('button', { name: /clone & edit/i }));
    fireEvent.click(screen.getByRole('button', { name: /^clone$/i }));

    await waitFor(() =>
      expect(onNotify).toHaveBeenCalledWith('Template cloned successfully', 'success', 'Success')
    );
  });
});
