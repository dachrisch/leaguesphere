import { beforeEach, describe, expect, it } from 'vitest';
import {
  DEFAULT_POLL_BASE_DELAY_MS,
  DEFAULT_POLL_MAX_ATTEMPTS,
  DEFAULT_POLL_MAX_DELAY_MS,
  fillTemplate,
  readWidgetConfig,
} from '../config.js';

function mountConfig(overrides = {}) {
  const data = {
    conversationsUrl: '/api/chat/conversations/',
    conversationUrlTemplate: '/api/chat/conversations/0/',
    messageUrlTemplate: '/api/chat/conversations/0/messages/',
    closeUrlTemplate: '/api/chat/conversations/0/close/',
    jobUrlTemplate: '/api/chat/jobs/0/',
    authenticated: '1',
    ...overrides,
  };
  document.body.innerHTML = '<div id="help-chat"></div>';
  const root = document.getElementById('help-chat');
  Object.entries(data).forEach(([key, value]) => {
    root.dataset[key] = value;
  });
  return root;
}

describe('readWidgetConfig', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
  });

  it('reads the Django-owned endpoint templates and defaults', () => {
    mountConfig();

    const config = readWidgetConfig(document);

    expect(config.conversationsUrl).toBe('/api/chat/conversations/');
    expect(config.messageUrlTemplate).toBe(
      '/api/chat/conversations/0/messages/',
    );
    expect(config.authenticated).toBe(true);
    expect(config.pollMaxAttempts).toBe(DEFAULT_POLL_MAX_ATTEMPTS);
    expect(config.pollBaseDelayMs).toBe(DEFAULT_POLL_BASE_DELAY_MS);
    expect(config.pollMaxDelayMs).toBe(DEFAULT_POLL_MAX_DELAY_MS);
  });

  it('accepts test-friendly overrides and anonymous state', () => {
    mountConfig({
      authenticated: '0',
      pollMaxAttempts: '3',
      pollBaseDelayMs: '5',
      pollMaxDelayMs: '9',
    });

    const config = readWidgetConfig(document);

    expect(config.authenticated).toBe(false);
    expect(config.pollMaxAttempts).toBe(3);
    expect(config.pollBaseDelayMs).toBe(5);
    expect(config.pollMaxDelayMs).toBe(9);
  });

  it('returns null when the mount or an endpoint is missing', () => {
    expect(readWidgetConfig(document)).toBeNull();

    mountConfig();
    delete document.getElementById('help-chat').dataset.jobUrlTemplate;

    expect(readWidgetConfig(document)).toBeNull();
  });

  it('fills a Django URL template once', () => {
    expect(fillTemplate('/api/chat/jobs/0/', 12)).toBe('/api/chat/jobs/12/');
    expect(fillTemplate('/api/chat/jobs/0', 12)).toBe('/api/chat/jobs/12');
    expect(fillTemplate('', 12)).toBe('');
  });
});
