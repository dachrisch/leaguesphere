import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAutoAssignOfficials } from '../useAutoAssignOfficials';
import i18n from '../../i18n/testConfig';

const run = async (assigned_count: number, open_count: number, id: string | undefined = '7') => {
  const calls: string[] = [];
  const autoAssignOfficials = vi.fn(async () => {
    calls.push('assign');
    if (assigned_count < 0) throw new Error('refused');
    return { assigned_count, open_count, assignments: {} };
  });
  const addNotification = vi.fn();
  const { result } = renderHook(() => useAutoAssignOfficials({
    id: id || undefined,
    designerActions: { autoAssignOfficials },
    save: async () => { calls.push('save'); },
    load: async () => { calls.push('load'); },
    addNotification,
  }));
  await act(() => result.current.handleAutoAssignOfficials());
  expect(result.current.isAutoAssigning).toBe(false);
  return { calls, addNotification };
};

describe('useAutoAssignOfficials', () => {
  beforeEach(async () => { await i18n.changeLanguage('de'); });

  it('saves local edits before the server assigns and reloads afterwards', async () => {
    const { calls } = await run(6, 0);
    expect(calls).toEqual(['save', 'assign', 'load']);
  });

  it.each([
    [6, 0, 'Schiedsrichter für 6 Spiele zugewiesen', 'success', 'Erfolg'],
    [6, 1, 'Schiedsrichter für 6 Spiele zugewiesen. Für 1 Spiel wurde kein freies Schiedsrichter-Team gefunden', 'warning', 'Achtung'],
    [0, 2, 'Für 2 Spiele wurde kein freies Schiedsrichter-Team gefunden', 'warning', 'Achtung'],
    [0, 0, 'Alle Spiele haben bereits passende Schiedsrichter', 'success', 'Erfolg'],
  ])('reports %i assigned and %i open games', async (assigned, open, message, type, title) => {
    const { addNotification } = await run(assigned, open);
    expect(addNotification.mock.calls).toEqual([[message, type, title]]);
  });

  it('reports a failure', async () => {
    const { calls, addNotification } = await run(-1, 0);
    expect(addNotification).toHaveBeenCalledWith('Schiedsrichter-Zuweisung fehlgeschlagen', 'danger', 'Fehler');
    expect(calls).not.toContain('load');
  });

  it('does nothing without a gameday', async () => {
    const { calls } = await run(1, 0, '');
    expect(calls).toEqual([]);
  });
});
