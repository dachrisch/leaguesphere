import { render, screen, fireEvent } from '@testing-library/react';
import { vi } from 'vitest';
import SaveTemplateSheet from '../SaveTemplateSheet';
import type { DesignerPermissions } from '../../../../api/designerApiTypes';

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

// with the templates area on, the config hint says an LA holds template.share
// in some league; saving still asks the per-template gate on the server
const LA_ON: DesignerPermissions = {
  'template.share': true,
  'template.share_global': false,
  'team.create_mock': false,
};

describe('SaveTemplateSheet', () => {
  it('requires a name before saving', () => {
    const onSave = vi.fn();
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={onSave} permissions={NON_STAFF_OFF} />);
    fireEvent.click(screen.getByRole('button', { name: /save template/i }));
    expect(onSave).not.toHaveBeenCalled();
  });

  it('calls onSave with name, description and sharing on submit', () => {
    const onSave = vi.fn();
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={onSave} permissions={STAFF_OFF} />);
    fireEvent.change(screen.getByPlaceholderText(/template name/i), { target: { value: 'My Format' } });
    fireEvent.click(screen.getByTestId('sharing-option-association'));
    fireEvent.click(screen.getByRole('button', { name: /save template/i }));
    expect(onSave).toHaveBeenCalledWith({ name: 'My Format', description: '', sharing: 'ASSOCIATION' });
  });

  it('applies the correct CSS classes for backdrop and modal', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} permissions={NON_STAFF_OFF} />);
    // React Bootstrap Modal usually puts the modal container in the body
    const modal = document.querySelector('.modal');
    expect(modal).toHaveClass('template-save-modal');

    // Backdrop is also in the body
    const backdrop = document.querySelector('.modal-backdrop');
    expect(backdrop).toHaveClass('template-save-backdrop');
  });

  it('only offers Personal to a non-staff user while every area is off', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} permissions={NON_STAFF_OFF} />);
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-association')).not.toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-global')).not.toBeInTheDocument();
  });

  it('only offers Personal to an LA without staff while every area is off', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} permissions={LA_WITHOUT_STAFF_OFF} />);
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-association')).not.toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-global')).not.toBeInTheDocument();
  });

  it('offers all sharing options to a staff user while every area is off', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} permissions={STAFF_OFF} />);
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-association')).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-global')).toBeInTheDocument();
  });

  it('offers Personal and Association, not Global, to an LA with the area on', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} permissions={LA_ON} />);
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-association')).toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-global')).not.toBeInTheDocument();
  });

  it('a non-staff user cannot submit a non-PRIVATE sharing value', () => {
    const onSave = vi.fn();
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={onSave} permissions={NON_STAFF_OFF} />);
    fireEvent.change(screen.getByPlaceholderText(/template name/i), { target: { value: 'My Format' } });
    fireEvent.click(screen.getByRole('button', { name: /save template/i }));
    expect(onSave).toHaveBeenCalledWith({ name: 'My Format', description: '', sharing: 'PRIVATE' });
  });
});
