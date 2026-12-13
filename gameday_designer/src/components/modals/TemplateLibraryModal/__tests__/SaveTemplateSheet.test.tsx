import { render, screen, fireEvent } from '@testing-library/react';
import { vi } from 'vitest';
import SaveTemplateSheet from '../SaveTemplateSheet';
import { NO_DESIGNER_PERMISSIONS } from '../../../../hooks/useDesignerPermissions';

const CAN_SHARE = { ...NO_DESIGNER_PERMISSIONS, 'template.share': true };
const ALL = {
  ...NO_DESIGNER_PERMISSIONS,
  'template.share': true,
  'template.share_global': true,
};

describe('SaveTemplateSheet', () => {
  it('requires a name before saving', () => {
    const onSave = vi.fn();
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={onSave} />);
    fireEvent.click(screen.getByRole('button', { name: /save template/i }));
    expect(onSave).not.toHaveBeenCalled();
  });

  it('calls onSave with name, description and sharing on submit', () => {
    const onSave = vi.fn();
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={onSave} permissions={CAN_SHARE} />);
    fireEvent.change(screen.getByPlaceholderText(/template name/i), { target: { value: 'My Format' } });
    fireEvent.click(screen.getByTestId('sharing-option-association'));
    fireEvent.click(screen.getByRole('button', { name: /save template/i }));
    expect(onSave).toHaveBeenCalledWith({ name: 'My Format', description: '', sharing: 'ASSOCIATION' });
  });

  it('applies the correct CSS classes for backdrop and modal', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} />);
    // React Bootstrap Modal usually puts the modal container in the body
    const modal = document.querySelector('.modal');
    expect(modal).toHaveClass('template-save-modal');

    // Backdrop is also in the body
    const backdrop = document.querySelector('.modal-backdrop');
    expect(backdrop).toHaveClass('template-save-backdrop');
  });

  it('only offers the Personal sharing option without template.share', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} permissions={NO_DESIGNER_PERMISSIONS} />);
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-association')).not.toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-global')).not.toBeInTheDocument();
  });

  it('offers Association with template.share and Global with template.share_global', () => {
    render(
      <SaveTemplateSheet
        show
        onHide={vi.fn()}
        onSave={vi.fn()}
        permissions={ALL}
      />
    );
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-association')).toBeInTheDocument();
    expect(screen.getByTestId('sharing-option-global')).toBeInTheDocument();
  });

  it('offers Association but not Global to an association admin', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} permissions={CAN_SHARE} />);
    expect(screen.getByTestId('sharing-option-association')).toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-global')).not.toBeInTheDocument();
  });

  it('defaults to only Personal when permissions are not provided', () => {
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={vi.fn()} />);
    expect(screen.getByTestId('sharing-option-private')).toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-association')).not.toBeInTheDocument();
    expect(screen.queryByTestId('sharing-option-global')).not.toBeInTheDocument();
  });

  it('a user without template.share cannot submit a non-PRIVATE sharing value', () => {
    const onSave = vi.fn();
    render(<SaveTemplateSheet show onHide={vi.fn()} onSave={onSave} permissions={NO_DESIGNER_PERMISSIONS} />);
    fireEvent.change(screen.getByPlaceholderText(/template name/i), { target: { value: 'My Format' } });
    fireEvent.click(screen.getByRole('button', { name: /save template/i }));
    expect(onSave).toHaveBeenCalledWith({ name: 'My Format', description: '', sharing: 'PRIVATE' });
  });
});
