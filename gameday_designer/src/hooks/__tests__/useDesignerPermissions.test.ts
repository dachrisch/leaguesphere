import { renderHook, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { designerApi } from '../../api/designerApi';
import {
  NO_DESIGNER_PERMISSIONS,
  useDesignerPermissions,
} from '../useDesignerPermissions';

const ALL = {
  'template.share': true,
  'template.share_global': true,
  'team.create_mock': true,
};

describe('useDesignerPermissions', () => {
  beforeEach(() => vi.restoreAllMocks());

  it('holds nothing until the config answers', () => {
    vi.spyOn(designerApi, 'getConfig').mockReturnValue(new Promise(() => {}));
    const { result } = renderHook(() => useDesignerPermissions());
    expect(result.current).toEqual(NO_DESIGNER_PERMISSIONS);
  });

  it('returns the config permissions once they answer', async () => {
    vi.spyOn(designerApi, 'getConfig').mockResolvedValue({
      mock_teams: false,
      permissions: ALL,
      username: 'staff',
      avatar_url: null,
    });
    const { result } = renderHook(() => useDesignerPermissions());
    await waitFor(() => expect(result.current).toEqual(ALL));
  });

  it('holds nothing when the config request fails', async () => {
    vi.spyOn(designerApi, 'getConfig').mockRejectedValue(new Error('offline'));
    const { result } = renderHook(() => useDesignerPermissions());
    await waitFor(() => expect(designerApi.getConfig).toHaveBeenCalled());
    expect(result.current).toEqual(NO_DESIGNER_PERMISSIONS);
  });
});
