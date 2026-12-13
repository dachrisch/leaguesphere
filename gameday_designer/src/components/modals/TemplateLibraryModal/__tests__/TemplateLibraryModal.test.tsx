import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { vi } from 'vitest';
import TemplateLibraryModal from '../../TemplateLibraryModal';
import { NO_DESIGNER_PERMISSIONS } from '../../../../hooks/useDesignerPermissions';

const ALL_PERMISSIONS = {
  ...NO_DESIGNER_PERMISSIONS,
  'template.share': true,
  'template.share_global': true,
  'team.create_mock': true,
};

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

const mockEmpty = { results: [], count: 0, next: null, previous: null };

describe('TemplateLibraryModal', () => {
  beforeEach(() => {
    vi.mocked(designerApi.listTemplates).mockResolvedValue(mockEmpty);
    vi.mocked(designerApi.getConfig).mockResolvedValue({ mock_teams: false, permissions: ALL_PERMISSIONS, username: 'testuser', avatar_url: null });
  });

  it('renders when show=true', () => {
    render(<TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} />);
    expect(screen.getByText(/Template Library/i)).toBeInTheDocument();
  });

  it('shows search input and filter pills', () => {
    render(<TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} />);
    expect(screen.getByPlaceholderText(/search/i)).toBeInTheDocument();
    expect(screen.getByText('All')).toBeInTheDocument();
  });

  it('shows "Save current as template" button in titlebar for a user with permissions', async () => {
    render(<TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} />);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /save current/i })).toBeInTheDocument();
    });
  });

  it('shows "Save current as template" button for a user without permissions too', async () => {
    vi.mocked(designerApi.getConfig).mockResolvedValue({ mock_teams: false, permissions: NO_DESIGNER_PERMISSIONS, username: 'testuser', avatar_url: null });
    render(<TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} />);
    await waitFor(() => {
      expect(designerApi.getConfig).toHaveBeenCalled();
    });
    expect(screen.getByRole('button', { name: /save current/i })).toBeInTheDocument();
  });

  it('lets a user without sharing permissions open the save dialog with only Personal selectable', async () => {
    vi.mocked(designerApi.getConfig).mockResolvedValue({ mock_teams: false, permissions: NO_DESIGNER_PERMISSIONS, username: 'testuser', avatar_url: null });
    render(<TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} />);

    await waitFor(() => {
      expect(designerApi.getConfig).toHaveBeenCalled();
    });

    fireEvent.click(screen.getByRole('button', { name: /save current/i }));

    expect(await screen.findByText(/save as template/i)).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-association')).not.toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-global')).not.toBeInTheDocument();
  });

  // The Apply button is admin-only on the backend, so its visibility must
  // follow template.share_global - not the template.share that an
  // association admin holds. These two pin that mapping through the modal
  // (a wrong mapping would still pass the all/nothing tests above).
  const selectFirstBuiltin = async () => {
    render(<TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} />);
    fireEvent.click((await screen.findAllByTestId(/builtin-template-/))[0]);
    // the preview's Configure section renders once a template is selected
    expect(await screen.findByLabelText(/number of fields/i)).toBeInTheDocument();
  };

  it('hides Apply from an association admin holding only template.share', async () => {
    vi.mocked(designerApi.getConfig).mockResolvedValue({
      mock_teams: false,
      permissions: { ...NO_DESIGNER_PERMISSIONS, 'template.share': true },
      username: 'testuser',
      avatar_url: null,
    });
    await selectFirstBuiltin();
    expect(screen.queryByRole('button', { name: /apply/i })).not.toBeInTheDocument();
  });

  it('shows Apply to a holder of template.share_global', async () => {
    vi.mocked(designerApi.getConfig).mockResolvedValue({
      mock_teams: false,
      permissions: { ...NO_DESIGNER_PERMISSIONS, 'template.share_global': true },
      username: 'testuser',
      avatar_url: null,
    });
    await selectFirstBuiltin();
    expect(screen.getByRole('button', { name: /apply/i })).toBeInTheDocument();
  });

  it('lets a system admin open the save dialog with all sharing options selectable', async () => {
    vi.mocked(designerApi.getConfig).mockResolvedValue({ mock_teams: false, permissions: ALL_PERMISSIONS, username: 'testuser', avatar_url: null });
    render(<TemplateLibraryModal show onHide={vi.fn()} gamedayId={1} currentUserId={1} />);

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /save current/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /save current/i }));

    expect(await screen.findByText(/save as template/i)).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-association')).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-global')).toBeInTheDocument();
  });
});
