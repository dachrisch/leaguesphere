import { useEffect } from 'react';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import AppHeader from '../AppHeader';
import { GamedayProvider, useGamedayContext } from '../../../context/GamedayContext';
import i18n from '../../../i18n/testConfig';

describe('AppHeader', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en');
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

  describe('single app bar', () => {
    // The Django site header (base.html) already carries brand, search, help,
    // account and the DE/EN switcher; a second copy here is the duplicate bar.
    it.each(['/', '/designer/1'])('adds no brand, search, help or account state on %s', (path) => {
      renderHeader(path);

      const header = screen.getByTestId('app-header');
      expect(header.querySelectorAll('a')).toHaveLength(0);
      expect(header.querySelectorAll('img')).toHaveLength(0);
      expect(screen.queryByTestId('user-avatar')).not.toBeInTheDocument();
    });

    it.each(['/', '/designer/1'])('offers no language switcher of its own on %s', (path) => {
      renderHeader(path);

      expect(screen.queryByRole('button', { name: /^(DE|EN)$/ })).not.toBeInTheDocument();
    });
  });

  describe('application chrome', () => {
    it('renders application title', () => {
      renderHeader();
      expect(screen.getByText(/Gameday Designer/i)).toBeInTheDocument();
    });

    it('renders the dashboard title on the list', () => {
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

    it('keeps the back button in the toolbar', () => {
      renderHeader('/designer/1');
      expect(screen.getByTestId('app-toolbar')).toContainElement(screen.getByTitle(/Back to Dashboard/i));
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
      const templates = screen.getByTestId('open-template-library-button');
      expect(toolbar).toContainElement(templates);
      // "Publish" is the editor's main action.
      expect(templates).toHaveClass('btn-outline-secondary');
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
