import { render, screen, fireEvent } from '@testing-library/react';
import { vi } from 'vitest';
import TemplatePreview from '../TemplatePreview';
import { SelectedTemplate } from '../TemplateList';
import type { DesignerPermissions } from '../../../../api/designerApiTypes';
import type { TournamentTemplate } from '../../../../types/tournament';

const STAFF_OFF: DesignerPermissions = {
  'template.share': true,
  'template.share_global': true,
  'team.create_mock': true,
};

const NON_STAFF_OFF: DesignerPermissions = {
  'template.share': false,
  'template.share_global': false,
  'team.create_mock': false,
};

// an LA without staff: off, the legacy staff rule answers "no" (D56 parity)
const LA_WITHOUT_STAFF_OFF: DesignerPermissions = { ...NON_STAFF_OFF };

// with the templates area on, the config hint says the LA holds template.share
// in some league (not the global one); the per-template gate stays the authority
const LA_ON: DesignerPermissions = {
  'template.share': true,
  'template.share_global': false,
  'team.create_mock': false,
};

const mockBuiltinTemplate = {
  id: 'f6_2_2',
  name: '6-Team Cup',
  teamCount: { min: 6, max: 6 },
  fieldOptions: [2],
  stages: [],
  timing: { firstGameStartTime: '09:00', defaultGameDuration: 15, defaultBreakBetweenGames: 5 },
};

const mockSavedTemplate = {
  id: 1, name: 'Club Standard', sharing: 'PRIVATE' as const,
  num_teams: 8, num_fields: 2, num_groups: 2, game_duration: 70,
  association: null, created_by: 1, updated_by: 1, created_at: '2026-01-12T00:00:00Z', updated_at: '2026-01-12T00:00:00Z',
};

const noop = () => {};

describe('TemplatePreview', () => {
  it('renders empty state when no template selected', () => {
    render(<TemplatePreview selected={null} currentUserId={1} permissions={NON_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByText(/select a template/i)).toBeInTheDocument();
  });

  it("starts at the gameday's own start time", () => {
    const selected: SelectedTemplate = { type: 'builtin', template: mockBuiltinTemplate as unknown as TournamentTemplate };
    const onApply = vi.fn();
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={STAFF_OFF} dayStartTime="10:30:00" onApply={onApply} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);

    expect(screen.getByTestId('configure-start-time')).toHaveValue('10:30');
    fireEvent.click(screen.getByTestId('apply-template-button'));
    expect(onApply).toHaveBeenCalledWith(selected, expect.objectContaining({ startTime: '10:30', breakDuration: 5 }));
  });

  it('shows the description of a saved template', () => {
    const selected: SelectedTemplate = { type: 'saved', template: { ...mockSavedTemplate, description: 'Two groups, then finals' } };
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByText('Two groups, then finals')).toBeInTheDocument();
  });

  it('shows Apply for a staff user while every area is off', () => {
    const selected: SelectedTemplate = { type: 'builtin', template: mockBuiltinTemplate as unknown as TournamentTemplate };
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByRole('button', { name: /apply/i })).toBeInTheDocument();
  });

  it('hides Apply for a non-staff user while every area is off', () => {
    const selected: SelectedTemplate = { type: 'builtin', template: mockBuiltinTemplate as unknown as TournamentTemplate };
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={NON_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.queryByRole('button', { name: /apply/i })).not.toBeInTheDocument();
  });

  it('hides Apply for an LA without staff while every area is off (today it is staff-only)', () => {
    const selected: SelectedTemplate = { type: 'saved', template: mockSavedTemplate };
    render(<TemplatePreview selected={selected} currentUserId={2} permissions={LA_WITHOUT_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.queryByRole('button', { name: /apply/i })).not.toBeInTheDocument();
  });

  it('shows Apply for an LA when the templates area is on (template.share)', () => {
    const selected: SelectedTemplate = { type: 'saved', template: mockSavedTemplate };
    render(<TemplatePreview selected={selected} currentUserId={2} permissions={LA_ON} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByRole('button', { name: /apply/i })).toBeInTheDocument();
  });

  it('shows Delete button only when currentUserId matches created_by', () => {
    const selected: SelectedTemplate = { type: 'saved', template: mockSavedTemplate };
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={NON_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByRole('button', { name: /delete/i })).toBeInTheDocument();
  });

  it('hides Delete button when currentUserId does not match created_by', () => {
    const selected: SelectedTemplate = { type: 'saved', template: { ...mockSavedTemplate, created_by: 99 } };
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={NON_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.queryByRole('button', { name: /delete/i })).not.toBeInTheDocument();
  });

  it('calls onApply when Apply is clicked', () => {
    const onApply = vi.fn();
    const selected: SelectedTemplate = { type: 'saved', template: mockSavedTemplate };
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={STAFF_OFF} onApply={onApply} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    fireEvent.click(screen.getByRole('button', { name: /apply/i }));
    expect(onApply).toHaveBeenCalledWith(selected, expect.objectContaining({
      startTime: '09:00',
      gameDuration: 70,
      breakDuration: 0,
      numFields: 2,
    }));
  });

  it('Number of fields input appears for both saved and builtin templates', () => {
    const selected: SelectedTemplate = { type: 'saved', template: mockSavedTemplate };
    const { rerender } = render(<TemplatePreview selected={selected} currentUserId={1} permissions={NON_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByLabelText(/number of fields/i)).toBeInTheDocument();

    const builtinSelected: SelectedTemplate = { type: 'builtin', template: mockBuiltinTemplate as unknown as TournamentTemplate };
    rerender(<TemplatePreview selected={builtinSelected} currentUserId={1} permissions={NON_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByLabelText(/number of fields/i)).toBeInTheDocument();
  });

  it('shows the association badge for an association template', () => {
    const selected: SelectedTemplate = { type: 'saved', template: { ...mockSavedTemplate, sharing: 'ASSOCIATION' as const } };
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={NON_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByText('Association')).toBeInTheDocument();
  });

  it('shows the community badge for a global template', () => {
    const selected: SelectedTemplate = { type: 'saved', template: { ...mockSavedTemplate, sharing: 'GLOBAL' as const } };
    render(<TemplatePreview selected={selected} currentUserId={1} permissions={NON_STAFF_OFF} onApply={vi.fn()} onClone={vi.fn()} onDelete={vi.fn()} onSave={noop} />);
    expect(screen.getByText('Community')).toBeInTheDocument();
  });
});
