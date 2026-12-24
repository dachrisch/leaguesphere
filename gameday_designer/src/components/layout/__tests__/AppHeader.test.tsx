import { useEffect } from 'react';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import AppHeader from '../AppHeader';
import { GamedayProvider, useGamedayContext } from '../../../context/GamedayContext';
import { designerApi } from '../../../api/designerApi';
import i18n from '../../../i18n/testConfig';

// Mock LanguageSelector since it's tested separately
vi.mock('../../../components/LanguageSelector', () => ({
  default: () => <div data-testid="language-selector">LanguageSelector</div>,
}));

const baseConfig = {
  mock_teams: false,
  permissions: {
    'template.share': false,
    'template.share_global': false,
    'team.create_mock': false,
  },
  username: '',
  avatar_url: null,
};

describe('AppHeader', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en');
    vi.restoreAllMocks();
    vi.spyOn(designerApi, 'getConfig').mockResolvedValue(baseConfig);
  });

  const renderHeader = (path = '/') => {
    return render(
      <MemoryRouter initialEntries={[path]}>
        <GamedayProvider>
          <Routes>
            <Route path="*" element={<AppHeader />} />
          </Routes>
        </GamedayProvider>
      </MemoryRouter>
    );
  };

  describe('option D brand bar', () => {
    it('renders the on-dark ball mark and light wordmark linking home', () => {
      renderHeader();

      const brand = screen.getByRole('link', { name: 'LeagueSphere home' });
      expect(brand).toHaveAttribute('href', '/');
      expect(brand.querySelector('img[src="/static/league_manager/brand/logo-ball-swoosh-on-dark.svg"]')).toBeInTheDocument();
      expect(brand.querySelector('img[src="/static/league_manager/brand/logo-wordmark-light.svg"]')).toBeInTheDocument();
    });

    it('links the search icon to the site omnisearch entry point', () => {
      renderHeader();

      const search = screen.getByRole('link', { name: 'Search' });
      expect(search).toHaveAttribute('href', '/?search=1');
      expect(search).toHaveAccessibleName('Search');
    });

    it('links the help icon to /help/', () => {
      renderHeader();

      const help = screen.getByRole('link', { name: 'Help' });
      expect(help).toHaveAttribute('href', '/help/');
    });

    it('shows "Anmelden" as a guest instead of an avatar', async () => {
      await i18n.changeLanguage('de');
      renderHeader();

      const signIn = screen.getByRole('link', { name: 'Anmelden' });
      expect(signIn).toHaveAttribute('href', '/login/');
      expect(screen.queryByTestId('user-avatar')).not.toBeInTheDocument();
    });

    it('shows the avatar with initials for a signed-in user', async () => {
      vi.spyOn(designerApi, 'getConfig').mockResolvedValue({
        ...baseConfig,
        username: 'jdoe',
        avatar_url: '/media/avatars/jdoe.png',
      });
      renderHeader();

      const avatar = await screen.findByTestId('user-avatar');
      expect(avatar).toHaveTextContent('JD');
      expect(screen.getByRole('img', { name: 'Signed in as jdoe' })).toBe(avatar);
      expect(screen.queryByRole('link', { name: 'Sign in' })).not.toBeInTheDocument();
    });
  });

  describe('application chrome', () => {
    it('renders application title', () => {
      renderHeader();
      expect(screen.getByText(/Gameday Designer/i)).toBeInTheDocument();
    });

    it('renders dashboard title via brand click', () => {
      renderHeader('/');
      expect(screen.getByText(/Gameday Designer/i)).toBeInTheDocument();
    });

    it('renders gameday name when in designer and name is provided via props', () => {
      renderHeader('/designer/1');
      expect(screen.getByText(/New Gameday/i)).toBeInTheDocument();
    });

    it('shows back button only when in designer', () => {
      renderHeader('/');
      expect(screen.queryByTitle(/Back to Dashboard/i)).not.toBeInTheDocument();

      renderHeader('/designer/1');
      expect(screen.getByTitle(/Back to Dashboard/i)).toBeInTheDocument();
    });

    it('keeps app controls in a toolbar below the brand bar', () => {
      renderHeader('/designer/1');

      const bar = screen.getByTestId('app-header').querySelector('.gd-header__bar') as HTMLElement;
      const toolbar = screen.getByTestId('app-toolbar');
      const back = screen.getByTitle(/Back to Dashboard/i);
      const language = screen.getByTestId('language-selector');

      expect(bar).not.toContainElement(back);
      expect(bar).not.toContainElement(language);
      expect(toolbar).toContainElement(back);
      expect(toolbar).toContainElement(language);
    });

    it('renders language selector', () => {
      renderHeader();
      expect(screen.getByTestId('language-selector')).toBeInTheDocument();
    });
  });

  describe('replay tour button', () => {
    const SetReplayHandler = () => {
      const { setReplayTourA } = useGamedayContext();
      useEffect(() => {
        setReplayTourA(() => () => {});
        return () => setReplayTourA(null);
      }, [setReplayTourA]);
      return null;
    };

    const renderHeaderWithReplayHandler = (path: string) => {
      return render(
        <MemoryRouter initialEntries={[path]}>
          <GamedayProvider>
            <SetReplayHandler />
            <Routes>
              <Route path="*" element={<AppHeader />} />
            </Routes>
          </GamedayProvider>
        </MemoryRouter>
      );
    };

    it('is hidden when no replay handler is registered', () => {
      renderHeader('/');
      expect(screen.queryByTestId('replay-tour-button')).not.toBeInTheDocument();
    });

    it('shows on the dashboard when a replay handler is registered', () => {
      renderHeaderWithReplayHandler('/');
      expect(screen.getByTestId('replay-tour-button')).toBeInTheDocument();
    });

    it('shows on the designer page when a replay handler is registered', () => {
      renderHeaderWithReplayHandler('/designer/1');
      expect(screen.getByTestId('replay-tour-button')).toBeInTheDocument();
    });
  });

  describe('designer toolbar controls', () => {
    const SetDesignerControls = ({ withTemplates = true }: { withTemplates?: boolean }) => {
      const { setOnOpenTemplates, setToolbarProps } = useGamedayContext();
      useEffect(() => {
        if (withTemplates) setOnOpenTemplates(() => () => {});
        setToolbarProps({
          onImport: vi.fn(),
          onExport: vi.fn(),
          onNotify: vi.fn(),
          canExport: true,
        });
        return () => {
          setOnOpenTemplates(null);
          setToolbarProps(null);
        };
      }, [setOnOpenTemplates, setToolbarProps, withTemplates]);
      return null;
    };

    const renderWithControls = (withTemplates = true) => {
      return render(
        <MemoryRouter initialEntries={['/designer/1']}>
          <GamedayProvider>
            <SetDesignerControls withTemplates={withTemplates} />
            <Routes>
              <Route path="*" element={<AppHeader />} />
            </Routes>
          </GamedayProvider>
        </MemoryRouter>
      );
    };

    it('renders the templates button and flow toolbar in the designer toolbar', () => {
      renderWithControls();

      const toolbar = screen.getByTestId('app-toolbar');
      expect(toolbar).toContainElement(screen.getByTestId('open-template-library-button'));
      expect(toolbar).toContainElement(screen.getByTestId('flow-toolbar'));
    });

    it('omits the templates button when no handler is registered', () => {
      renderWithControls(false);

      expect(screen.queryByTestId('open-template-library-button')).not.toBeInTheDocument();
      expect(screen.getByTestId('flow-toolbar')).toBeInTheDocument();
    });
  });

  describe('swiss control button absence', () => {
    // Task 7 retired the SwissControlModal: standings live embedded in the
    // designer canvas, so the header no longer offers a 🏁 control button.
    it('never renders a swiss control button on the designer page', () => {
      renderHeader('/designer/1');
      expect(screen.queryByTestId('open-swiss-control-button')).not.toBeInTheDocument();
    });
  });
});
