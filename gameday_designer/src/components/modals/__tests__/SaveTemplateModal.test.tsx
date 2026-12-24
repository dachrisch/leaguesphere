import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';

import i18n from '../../../i18n/testConfig';
import SaveTemplateModal from '../SaveTemplateModal';

describe('SaveTemplateModal save errors', () => {
  afterEach(async () => {
    await i18n.changeLanguage('en');
  });

  const saveWith = async (rejection: unknown) => {
    await i18n.changeLanguage('de');
    render(<SaveTemplateModal show onHide={vi.fn()} onSave={vi.fn().mockRejectedValue(rejection)} />);
    fireEvent.change(screen.getAllByRole('textbox')[0], { target: { value: 'Meine Vorlage' } });
    fireEvent.click(screen.getByRole('button', { name: /Vorlage speichern|^Speichern/ }));
    return screen.findByRole('alert');
  };

  it('shows a translated message when the failure carries none', async () => {
    expect(await saveWith('offline')).toHaveTextContent('Vorlage konnte nicht gespeichert werden');
  });

  it('shows the message of a real error', async () => {
    expect(await saveWith(new Error('Name schon vergeben'))).toHaveTextContent('Name schon vergeben');
  });
});
