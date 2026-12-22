import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';
import { useClubMetrics } from '../hooks/useClubMetrics';
import { progressApi } from '../../../api/progressApi';
import type { ClubMetricsResponse } from '../../../types/progressTypes';

vi.mock('../../../api/progressApi');

const response: ClubMetricsResponse = {
  window: { start: '2026-12-15', end: '2027-01-05' },
  clubs: [{ id: 1, name: 'Club One', display_name: 'Club One', slug: 'club-one' }],
  club: null,
};

describe('useClubMetrics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('loads the club list and refetches when the selected club changes', async () => {
    vi.mocked(progressApi.getClubMetrics).mockResolvedValue(response);
    const { result, rerender } = renderHook(
      ({ club }: { club?: string }) => useClubMetrics(club),
      { initialProps: { club: undefined as string | undefined } },
    );

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.data).toEqual(response);
    expect(progressApi.getClubMetrics).toHaveBeenCalledWith(undefined);

    rerender({ club: 'club-one' });
    await waitFor(() =>
      expect(progressApi.getClubMetrics).toHaveBeenLastCalledWith('club-one'),
    );
  });

  it('exposes the original Error when the request rejects with one', async () => {
    vi.mocked(progressApi.getClubMetrics).mockRejectedValue(new Error('offline'));
    const { result } = renderHook(() => useClubMetrics('club-one'));

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.error?.message).toBe('offline');
    expect(result.current.data).toBeNull();
  });

  it('exposes an error when the request rejects with a non-Error value', async () => {
    vi.mocked(progressApi.getClubMetrics).mockRejectedValue('offline');
    const { result } = renderHook(() => useClubMetrics('club-one'));

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.error?.message).toBe('Unknown error');
    expect(result.current.data).toBeNull();
  });

  it('does not update state after unmounting while the request resolves', async () => {
    let resolveRequest: (value: ClubMetricsResponse) => void = () => {};
    vi.mocked(progressApi.getClubMetrics).mockReturnValue(
      new Promise((resolve) => {
        resolveRequest = resolve;
      }),
    );
    const { result, unmount } = renderHook(() => useClubMetrics('club-one'));
    const initial = result.current;
    unmount();
    resolveRequest(response);
    await Promise.resolve();
    await Promise.resolve();
    expect(result.current).toEqual(initial);
    expect(result.current.data).toBeNull();
    expect(result.current.loading).toBe(true);
  });

  it('does not update state after unmounting while the request rejects', async () => {
    let rejectRequest: (reason?: unknown) => void = () => {};
    vi.mocked(progressApi.getClubMetrics).mockReturnValue(
      new Promise((_resolve, reject) => {
        rejectRequest = reject;
      }),
    );
    const { result, unmount } = renderHook(() => useClubMetrics('club-one'));
    const initial = result.current;
    unmount();
    rejectRequest(new Error('offline'));
    await Promise.resolve();
    await Promise.resolve();
    expect(result.current).toEqual(initial);
    expect(result.current.error).toBeNull();
    expect(result.current.loading).toBe(true);
  });

  it('ignores an older club response that arrives after a newer selection', async () => {
    let resolveFirst: (value: ClubMetricsResponse) => void = () => {};
    let resolveSecond: (value: ClubMetricsResponse) => void = () => {};
    vi.mocked(progressApi.getClubMetrics)
      .mockReturnValueOnce(
        new Promise((resolve) => {
          resolveFirst = resolve;
        }),
      )
      .mockReturnValueOnce(
        new Promise((resolve) => {
          resolveSecond = resolve;
        }),
      );
    const { result, rerender } = renderHook(
      ({ club }: { club?: string }) => useClubMetrics(club),
      { initialProps: { club: 'club-one' as string | undefined } },
    );
    rerender({ club: 'club-two' });
    const second = { ...response, clubs: [{ id: 2, name: 'Club Two', display_name: 'Club Two', slug: 'club-two' }] };
    resolveSecond(second);
    await waitFor(() => expect(result.current.data).toEqual(second));
    resolveFirst(response);
    await Promise.resolve();
    await Promise.resolve();
    expect(result.current.data).toEqual(second);
  });
});
