import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { MarkdownBlock, MarkdownText } from '../markdown.jsx';

describe('MarkdownText', () => {
  it('renders bold and italic markers without the raw asterisks', () => {
    const { container } = render(
      <MarkdownText
        text={'Öffne **Team → Scorecard** und wähle *Scorecard*.'}
      />,
    );

    expect(screen.getByText('Team → Scorecard').tagName).toBe('STRONG');
    expect(screen.getByText('Scorecard').tagName).toBe('EM');
    expect(container.textContent).not.toContain('**');
    expect(container.textContent).not.toContain('*Scorecard*');
  });

  it('leaves unmatched markers as literal text', () => {
    const { container } = render(
      <MarkdownText text={'1 * 2 ist ** kein Format'} />,
    );

    expect(container.textContent).toBe('1 * 2 ist ** kein Format');
    expect(container.querySelector('strong')).toBeNull();
    expect(container.querySelector('em')).toBeNull();
  });

  it('renders inline code and keeps line breaks', () => {
    const { container } = render(<MarkdownText text={'Erste Zeile\n`zweite`'} />);

    expect(screen.getByText('zweite').tagName).toBe('CODE');
    expect(container.textContent).toContain('\n');
  });

  it('formats a reply that starts and ends with a marker', () => {
    const { container } = render(<MarkdownText text={'**fett**'} />);

    expect(container.querySelector('strong').textContent).toBe('fett');
    expect(container.textContent).toBe('fett');
  });

  it('renders nothing when the reply text is missing', () => {
    const { container } = render(<MarkdownText text={null} />);

    expect(container.textContent).toBe('');
  });

  it('renders headings and bold without raw markers', () => {
    const { container } = render(
      <MarkdownBlock text={'### Bug\n\n**Wo?**\nHier'} />,
    );

    expect(container.textContent).not.toContain('###');
    expect(container.textContent).not.toContain('**');
    expect(container.textContent).toContain('Bug');
    expect(container.textContent).toContain('Wo?');
    expect(container.textContent).toContain('\n');
  });

  it('renders a missing body as nothing', () => {
    const { container } = render(<MarkdownBlock text={null} />);

    expect(container.textContent).toBe('');
  });

  it('never turns model text into HTML or links', () => {
    const { container } = render(
      <MarkdownText
        text={'<img src=x onerror="alert(1)"> [Klick](https://evil.example)'}
      />,
    );

    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('a')).toBeNull();
    expect(container.textContent).toContain('<img src=x onerror="alert(1)">');
    expect(container.textContent).toContain('[Klick](https://evil.example)');
  });
});
