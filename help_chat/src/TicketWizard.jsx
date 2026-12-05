import { useRef, useState } from 'react';

const STEPS = [
  'category',
  'title',
  'where',
  'steps',
  'expected',
  'screenshots',
  'review',
];

export const MAX_ATTACHMENTS = 3;
export const MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024;
export const ALLOWED_IMAGE_TYPES = [
  'image/png',
  'image/jpeg',
  'image/webp',
  'image/gif',
];

export function buildTicketBody({
  category,
  currentUrl,
  where,
  steps,
  expected,
}) {
  const isBug = category === 'bug';
  const parts = [
    isBug ? '### Bug' : '### Feature request',
    '',
    '**Wo ist es passiert?**',
    currentUrl,
  ];
  if (where.trim()) parts.push(where.trim());
  parts.push(
    '',
    isBug ? '**Was hast du gemacht?**' : '**Was möchtest du tun?**',
    steps.trim(),
    '',
    isBug ? '**Was hast du erwartet?**' : '**Wie stellst du es dir vor?**',
    expected.trim(),
  );
  return parts.join('\n');
}

function FilePreview({ file, onRemove }) {
  return (
    <li className="ls-wizard-attachment">
      <img alt={file.name} src={file.preview} />
      <button
        aria-label={`${file.name} entfernen`}
        className="ls-wizard-attachment-remove"
        onClick={() => onRemove(file.id)}
        type="button"
      >
        <i aria-hidden="true" className="bi bi-x-lg" />
      </button>
    </li>
  );
}

export default function TicketWizard({
  busy = false,
  currentPath = '/',
  currentUrl,
  error = '',
  onCancel,
  onSubmit,
}) {
  const [step, setStep] = useState(0);
  const [category, setCategory] = useState('');
  const [title, setTitle] = useState('');
  const [where, setWhere] = useState('');
  const [steps, setSteps] = useState('');
  const [expected, setExpected] = useState('');
  const [attachments, setAttachments] = useState([]);
  const [attachmentError, setAttachmentError] = useState('');
  const nextAttachmentId = useRef(1);

  const isBug = category === 'bug';

  function canContinue() {
    switch (STEPS[step]) {
      case 'category':
        return category === 'bug' || category === 'feature';
      case 'title':
        return title.trim().length >= 5 && title.trim().length <= 200;
      case 'steps':
        return steps.trim().length >= 10;
      case 'expected':
        return expected.trim().length >= 5;
      default:
        return true;
    }
  }

  async function addFiles(event) {
    const selected = Array.from(event.target.files);
    event.target.value = '';
    let message = '';
    const accepted = [];
    for (const file of selected) {
      if (!ALLOWED_IMAGE_TYPES.includes(file.type)) {
        message = 'Nur PNG, JPEG, WebP oder GIF.';
        continue;
      }
      if (file.size > MAX_ATTACHMENT_BYTES) {
        message = 'Jedes Bild darf höchstens 5 MB groß sein.';
        continue;
      }
      if (attachments.length + accepted.length >= MAX_ATTACHMENTS) {
        message = 'Maximal 3 Screenshots.';
        break;
      }
      accepted.push(file);
    }

    const loaded = (
      await Promise.all(
        accepted.map(
          (file) =>
            new Promise((resolve) => {
              const reader = new FileReader();
              reader.onload = () =>
                resolve({
                  id: nextAttachmentId.current++,
                  name: file.name,
                  content_type: file.type,
                  preview: reader.result,
                });
              reader.onerror = () => resolve(null);
              reader.readAsDataURL(file);
            }),
        ),
      )
    ).filter(Boolean);

    if (loaded.length < accepted.length) {
      message = 'Ein Bild konnte nicht gelesen werden.';
    }
    setAttachments((current) => [...current, ...loaded]);
    setAttachmentError(message);
  }

  function removeAttachment(id) {
    setAttachments((current) => current.filter((file) => file.id !== id));
    setAttachmentError('');
  }

  function submit() {
    onSubmit({
      category,
      title: title.trim(),
      body: buildTicketBody({
        category,
        currentUrl,
        where,
        steps,
        expected,
      }),
      context: { page: currentPath.slice(0, 100) },
      attachments: attachments.map(({ name, content_type, preview }) => ({
        name,
        content_type,
        data: preview,
      })),
    });
  }

  function next() {
    if (step === STEPS.length - 1) submit();
    else setStep((current) => current + 1);
  }

  const key = STEPS[step];
  return (
    <div className="ls-wizard">
      <div className="ls-wizard-progress">
        Schritt {step + 1} von {STEPS.length}
      </div>

      {key === 'category' && (
        <fieldset className="ls-wizard-step">
          <legend className="ls-wizard-question">Was möchtest du melden?</legend>
          <label
            className={`ls-wizard-choice ${category === 'bug' ? 'is-selected' : ''}`}
          >
            <input
              checked={category === 'bug'}
              name="ticket-category"
              onChange={() => setCategory('bug')}
              type="radio"
              value="bug"
            />
            <span className="ls-wizard-choice-title">
              Etwas funktioniert nicht
            </span>
            <span className="ls-wizard-choice-copy">
              Ein Fehler oder unerwartetes Verhalten.
            </span>
          </label>
          <label
            className={`ls-wizard-choice ${category === 'feature' ? 'is-selected' : ''}`}
          >
            <input
              checked={category === 'feature'}
              name="ticket-category"
              onChange={() => setCategory('feature')}
              type="radio"
              value="feature"
            />
            <span className="ls-wizard-choice-title">
              Ich möchte etwas Neues
            </span>
            <span className="ls-wizard-choice-copy">
              Eine Idee oder eine fehlende Funktion.
            </span>
          </label>
        </fieldset>
      )}

      {key === 'title' && (
        <section className="ls-wizard-step">
          <label className="ls-wizard-label" htmlFor="ls-wizard-title">
            Kurzbeschreibung
          </label>
          <input
            className="form-control"
            id="ls-wizard-title"
            maxLength={200}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="z. B. Ligatabelle zeigt falsche Punkte"
            value={title}
          />
          <p className="ls-wizard-hint">
            Ein Satz, der das Problem oder den Wunsch beschreibt.
          </p>
        </section>
      )}

      {key === 'where' && (
        <section className="ls-wizard-step">
          <p className="ls-wizard-question">Wo ist es passiert?</p>
          <p className="ls-wizard-url">
            <span>Seite:</span> <code>{currentUrl}</code>
          </p>
          <label className="ls-wizard-label" htmlFor="ls-wizard-where">
            Bereich / Seite (optional)
          </label>
          <input
            className="form-control"
            id="ls-wizard-where"
            maxLength={200}
            onChange={(event) => setWhere(event.target.value)}
            placeholder="z. B. Ligatabelle der U9"
            value={where}
          />
          <p className="ls-wizard-hint">
            Die aktuelle Adresse wird automatisch mitgeschickt.
          </p>
        </section>
      )}

      {key === 'steps' && (
        <section className="ls-wizard-step">
          <label className="ls-wizard-label" htmlFor="ls-wizard-steps">
            {isBug ? 'Was hast du gemacht?' : 'Was möchtest du tun?'}
          </label>
          <textarea
            className="form-control"
            id="ls-wizard-steps"
            maxLength={1500}
            onChange={(event) => setSteps(event.target.value)}
            placeholder={
              isBug
                ? 'Welche Schritte hast du davor ausgeführt?'
                : 'Beschreibe die gewünschte Funktion.'
            }
            rows={4}
            value={steps}
          />
          <p className="ls-wizard-hint">
            {isBug
              ? 'Die Schritte davor helfen uns, den Fehler nachzustellen.'
              : 'Was soll die Funktion ermöglichen?'}
          </p>
        </section>
      )}

      {key === 'expected' && (
        <section className="ls-wizard-step">
          <label className="ls-wizard-label" htmlFor="ls-wizard-expected">
            {isBug ? 'Was hast du erwartet?' : 'Wie stellst du es dir vor?'}
          </label>
          <textarea
            className="form-control"
            id="ls-wizard-expected"
            maxLength={1500}
            onChange={(event) => setExpected(event.target.value)}
            placeholder={
              isBug
                ? 'Was sollte stattdessen passieren?'
                : 'Wie sollte die Funktion aussehen?'
            }
            rows={4}
            value={expected}
          />
        </section>
      )}

      {key === 'screenshots' && (
        <section className="ls-wizard-step">
          <p className="ls-wizard-question">Screenshots (optional)</p>
          <p className="ls-wizard-hint">
            Bilder helfen uns. Sie werden öffentlich auf GitHub sichtbar.
          </p>
          <input
            accept={ALLOWED_IMAGE_TYPES.join(',')}
            aria-label="Screenshots auswählen"
            className="form-control"
            multiple
            onChange={addFiles}
            type="file"
          />
          {attachmentError && (
            <p className="ls-wizard-error" role="alert">
              {attachmentError}
            </p>
          )}
          {attachments.length > 0 && (
            <ul className="ls-wizard-attachments">
              {attachments.map((file) => (
                <FilePreview
                  file={file}
                  key={file.id}
                  onRemove={removeAttachment}
                />
              ))}
            </ul>
          )}
        </section>
      )}

      {key === 'review' && (
        <section className="ls-wizard-step">
          <p className="ls-wizard-question">Prüfen und absenden</p>
          <dl className="ls-wizard-review">
            <dt>Art</dt>
            <dd>{isBug ? 'Bug' : 'Feature request'}</dd>
            <dt>Kurzbeschreibung</dt>
            <dd>{title.trim()}</dd>
            <dt>Seite</dt>
            <dd>
              <code>{currentUrl}</code>
            </dd>
            {where.trim() && (
              <>
                <dt>Bereich</dt>
                <dd>{where.trim()}</dd>
              </>
            )}
            <dt>{isBug ? 'Was hast du gemacht?' : 'Was möchtest du tun?'}</dt>
            <dd>{steps.trim()}</dd>
            <dt>{isBug ? 'Was hast du erwartet?' : 'Wie stellst du es dir vor?'}</dt>
            <dd>{expected.trim()}</dd>
            {attachments.length > 0 && (
              <>
                <dt>Screenshots</dt>
                <dd>
                  <ul className="ls-wizard-attachments">
                    {attachments.map((file) => (
                      <li className="ls-wizard-attachment" key={file.id}>
                        <img alt={file.name} src={file.preview} />
                      </li>
                    ))}
                  </ul>
                </dd>
              </>
            )}
          </dl>
          <p className="ls-wizard-warning">
            Der Tickettext und die Screenshots werden öffentlich auf GitHub
            sichtbar.
          </p>
        </section>
      )}

      {error && (
        <p className="ls-wizard-error" role="alert">
          {error}
        </p>
      )}

      <div className="ls-wizard-footer">
        <button
          className="btn btn-outline-secondary btn-sm"
          onClick={step === 0 ? onCancel : () => setStep((current) => current - 1)}
          type="button"
        >
          {step === 0 ? 'Abbrechen' : 'Zurück'}
        </button>
        <button
          className="btn btn-primary btn-sm"
          disabled={busy || !canContinue()}
          onClick={next}
          type="button"
        >
          {step === STEPS.length - 1
            ? busy
              ? 'Wird gesendet …'
              : 'Ticket erstellen'
            : 'Weiter'}
        </button>
      </div>
    </div>
  );
}
