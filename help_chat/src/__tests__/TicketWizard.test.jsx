import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import TicketWizard, {
  MAX_ATTACHMENT_BYTES,
  buildTicketBody,
} from '../TicketWizard.jsx';

const URL = 'http://127.0.0.1:8012/help/';
const PATH = '/help/';

class MockFileReader {
  readAsDataURL(file) {
    this.result = `data:${file.type};base64,ZmFrZQ==`;
    this.onload();
  }
}

function renderWizard(overrides = {}) {
  const props = {
    currentPath: PATH,
    currentUrl: URL,
    onCancel: vi.fn(),
    onSubmit: vi.fn(),
    ...overrides,
  };
  render(<TicketWizard {...props} />);
  return props;
}

function next() {
  fireEvent.click(screen.getByRole('button', { name: 'Weiter' }));
}

function chooseBug() {
  fireEvent.click(
    screen.getByRole('radio', { name: /Etwas funktioniert nicht/ }),
  );
}

function reachScreenshots() {
  chooseBug();
  next();
  fireEvent.change(screen.getByLabelText('Kurzbeschreibung'), {
    target: { value: 'Tabelle falsch' },
  });
  next();
  fireEvent.change(screen.getByLabelText('Bereich / Seite (optional)'), {
    target: { value: 'U9' },
  });
  next();
  fireEvent.change(screen.getByLabelText('Was hast du gemacht?'), {
    target: { value: 'Tabelle geöffnet und Spieltag gewählt' },
  });
  next();
  fireEvent.change(screen.getByLabelText('Was hast du erwartet?'), {
    target: { value: 'Richtige Punkte' },
  });
  next();
}

function image(name = 'shot.png', type = 'image/png') {
  return new File(['x'], name, { type });
}

describe('buildTicketBody', () => {
  it('assembles the bug sections with the current URL', () => {
    const body = buildTicketBody({
      category: 'bug',
      currentUrl: URL,
      where: 'U9',
      steps: 'Tabelle geöffnet',
      expected: 'Richtige Punkte',
    });

    expect(body).toContain('### Bug');
    expect(body).toContain(`**Wo ist es passiert?**\n${URL}\nU9`);
    expect(body).toContain('**Was hast du gemacht?**\nTabelle geöffnet');
    expect(body).toContain('**Was hast du erwartet?**\nRichtige Punkte');
  });

  it('uses feature wording and accepts an empty area', () => {
    const body = buildTicketBody({
      category: 'feature',
      currentUrl: URL,
      where: '',
      steps: 'Filter',
      expected: 'Filter nach Liga',
    });

    expect(body).toContain('### Feature request');
    expect(body).not.toContain('\n\n\n**Was möchtest du tun?**');
    expect(body).toContain('**Was möchtest du tun?**\nFilter');
    expect(body).toContain('**Wie stellst du es dir vor?**\nFilter nach Liga');
  });
});

describe('TicketWizard', () => {
  beforeEach(() => {
    vi.stubGlobal('FileReader', MockFileReader);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('requires a category before continuing', () => {
    renderWizard();

    expect(screen.getByRole('button', { name: 'Weiter' })).toBeDisabled();
    chooseBug();
    expect(screen.getByRole('button', { name: 'Weiter' })).toBeEnabled();
  });

  it('walks the questions and submits the assembled ticket', () => {
    const props = renderWizard();

    reachScreenshots();
    next();
    expect(screen.getByText('Prüfen und absenden')).toBeInTheDocument();
    expect(screen.getByText(URL)).toBeInTheDocument();
    expect(screen.getByText('Tabelle falsch')).toBeInTheDocument();
    expect(screen.getByText('Richtige Punkte')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Ticket erstellen' }));

    expect(props.onSubmit).toHaveBeenCalledTimes(1);
    const payload = props.onSubmit.mock.calls[0][0];
    expect(payload).toEqual(
      expect.objectContaining({
        category: 'bug',
        title: 'Tabelle falsch',
        context: { page: PATH },
      }),
    );
    expect(payload.body).toContain('### Bug');
    expect(payload.body).toContain(URL);
    expect(payload.body).toContain('Tabelle geöffnet und Spieltag gewählt');
    expect(payload.body).toContain('Richtige Punkte');
    expect(payload.attachments).toEqual([]);
  });

  it('uses feature wording for a feature request', () => {
    renderWizard();

    fireEvent.click(
      screen.getByRole('radio', { name: /Ich möchte etwas Neues/ }),
    );
    next();
    fireEvent.change(screen.getByLabelText('Kurzbeschreibung'), {
      target: { value: 'Filter für Tabellen' },
    });
    next();
    next();
    expect(screen.getByLabelText('Was möchtest du tun?')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Was möchtest du tun?'), {
      target: { value: 'Nach Liga filtern' },
    });
    next();
    expect(
      screen.getByLabelText('Wie stellst du es dir vor?'),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Wie stellst du es dir vor?'), {
      target: { value: 'Filter nach Liga' },
    });
    next();
    next();
    expect(screen.getByText('Feature request')).toBeInTheDocument();
    expect(screen.getByText('Was möchtest du tun?')).toBeInTheDocument();
  });

  it('previews, submits and removes screenshots', async () => {
    const props = renderWizard();
    reachScreenshots();

    fireEvent.change(screen.getByLabelText('Screenshots auswählen'), {
      target: { files: [image()] },
    });
    expect(await screen.findByRole('img', { name: 'shot.png' })).toBeInTheDocument();

    next();
    expect(screen.getByRole('img', { name: 'shot.png' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Ticket erstellen' }));

    expect(props.onSubmit.mock.calls[0][0].attachments).toEqual([
      {
        name: 'shot.png',
        content_type: 'image/png',
        data: 'data:image/png;base64,ZmFrZQ==',
      },
    ]);
  });

  it('removes an attachment before submitting', async () => {
    const props = renderWizard();
    reachScreenshots();

    fireEvent.change(screen.getByLabelText('Screenshots auswählen'), {
      target: { files: [image()] },
    });
    await screen.findByRole('img', { name: 'shot.png' });
    fireEvent.click(
      screen.getByRole('button', { name: 'shot.png entfernen' }),
    );
    expect(screen.queryByRole('img', { name: 'shot.png' })).toBeNull();

    next();
    fireEvent.click(screen.getByRole('button', { name: 'Ticket erstellen' }));
    expect(props.onSubmit.mock.calls[0][0].attachments).toEqual([]);
  });

  it('rejects unsupported and oversized images', async () => {
    renderWizard();
    reachScreenshots();
    const input = screen.getByLabelText('Screenshots auswählen');

    fireEvent.change(input, {
      target: { files: [image('notes.txt', 'text/plain')] },
    });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Nur PNG, JPEG, WebP oder GIF.',
    );

    const big = image('big.png');
    Object.defineProperty(big, 'size', { value: MAX_ATTACHMENT_BYTES + 1 });
    fireEvent.change(input, { target: { files: [big] } });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'höchstens 5 MB',
    );
  });

  it('reports an image that cannot be read', async () => {
    class FailingFileReader {
      readAsDataURL() {
        this.onerror();
      }
    }
    vi.stubGlobal('FileReader', FailingFileReader);
    renderWizard();
    reachScreenshots();

    fireEvent.change(screen.getByLabelText('Screenshots auswählen'), {
      target: { files: [image()] },
    });

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'konnte nicht gelesen werden',
    );
  });

  it('limits the number of screenshots', async () => {
    renderWizard();
    reachScreenshots();

    fireEvent.change(screen.getByLabelText('Screenshots auswählen'), {
      target: {
        files: [image('1.png'), image('2.png'), image('3.png'), image('4.png')],
      },
    });

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Maximal 3 Screenshots.',
    );
    expect(await screen.findAllByRole('img')).toHaveLength(3);
  });

  it('cancels on the first step and goes back on a later step', () => {
    const props = renderWizard();

    fireEvent.click(screen.getByRole('button', { name: 'Abbrechen' }));
    expect(props.onCancel).toHaveBeenCalledTimes(1);

    chooseBug();
    next();
    expect(screen.getByLabelText('Kurzbeschreibung')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Zurück' }));
    expect(screen.getByText('Was möchtest du melden?')).toBeInTheDocument();
  });

  it('shows a submit error from the parent', () => {
    renderWizard({ error: 'Der Entwurf ist fehlgeschlagen.' });

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Der Entwurf ist fehlgeschlagen.',
    );
  });
});
