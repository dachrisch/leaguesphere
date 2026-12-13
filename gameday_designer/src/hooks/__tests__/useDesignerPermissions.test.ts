import { renderHook, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { designerApi } from '../../api/designerApi';
import {
  NO_DESIGNER_PERMISSIONS,
  useDesignerPermissions,
} from '../useDesignerPermissions';

const ALL_FALSE = {
  'template.share': false,
  'template.share_global': false,
  'team.create_mock': false,
};

const STAFF_OFF = {
  'template.share': true,
  'template.share_global': true,
  'team.create_mock': true,
};

const LEAGUE_ADMIN_OFF = ALL_FALSE;

describe('useDesignerPermissions', () => {
  beforeEach(() => vi.restoreAllMocks());

  it('starts with no action held before the config arrives', () => {
    vi.spyOn(designerApi, 'getConfig').mockReturnValue(new Promise(() => {}));
    const { result } = renderHook(() => useDesignerPermissions());
    expect(result.current).toEqual(ALL_FALSE);
  });

  it('reads the staff answer while every area is off', async () => {
    vi.spyOn(designerApi, 'getConfig').mockResolvedValue({
      mock_teams: false,
      permissions: STAFF_OFF,
      username: 'staff',
      avatar_url: null,
    });
    const { result } = renderHook(() => useDesignerPermissions());
    await waitFor(() => expect(result.current).toEqual(STAFF_OFF));
  });

  it('reads the non-staff answer while every area is off', async () => {
    vi.spyOn(designerApi, 'getConfig').mockResolvedValue({
      mock_teams: false,
      permissions: ALL_FALSE,
      username: 'regular',
      avatar_url: null,
    });
    const { result } = renderHook(() => useDesignerPermissions());
    await waitFor(() => expect(result.current).toEqual(ALL_FALSE));
  });

  it('an LA without staff holds nothing while every area is off', async () => {
    vi.spyOn(designerApi, 'getConfig').mockResolvedValue({
      mock_teams: false,
      permissions: LEAGUE_ADMIN_OFF,
      username: 'la',
      avatar_url: null,
    });
    const { result } = renderHook(() => useDesignerPermissions());
    await waitFor(() => expect(result.current).toEqual(LEAGUE_ADMIN_OFF));
  });

  it('falls back to no action when the config request fails', async () => {
    vi.spyOn(designerApi, 'getConfig').mockRejectedValue(new Error('network'));
    const { result } = renderHook(() => useDesignerPermissions());
    await waitFor(() => expect(designerApi.getConfig).toHaveBeenCalled());
    expect(result.current).toEqual(NO_DESIGNER_PERMISSIONS);
  });
});
