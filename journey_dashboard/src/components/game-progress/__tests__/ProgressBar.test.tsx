import '@testing-library/jest-dom/vitest';
import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import ProgressBar from '../ProgressBar';
import styles from '../styles.module.css';

describe('ProgressBar', () => {
  it('should use gray color for played games when not finished', () => {
    const { container } = render(<ProgressBar total={10} played={5} live={2} />);
    const playedSegment = container.querySelector<HTMLElement>(`.${styles.progressSegment}`);
    expect(playedSegment?.style.backgroundColor).toBe('var(--ls-field-line, #76849A)');
  });

  it('should use green color for played games when finished', () => {
    const { container } = render(<ProgressBar total={10} played={10} live={0} />);
    const playedSegment = container.querySelector<HTMLElement>(`.${styles.progressSegment}`);
    expect(playedSegment?.style.backgroundColor).toBe('var(--bs-success)');
  });

  it('should not render played segment if played is 0', () => {
    const { container } = render(<ProgressBar total={10} played={0} live={2} />);
    // The first segment will be live (green)
    const playedSegment = container.querySelector(`[style*="--ls-field-line"]`);
    expect(playedSegment).toBeNull();
  });
});
