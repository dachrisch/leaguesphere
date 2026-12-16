import { useEffect, useState } from 'react';
import { designerApi } from '../api/designerApi';
import type { DesignerPermissions } from '../api/designerApiTypes';

/**
 * What a guard answers before the config arrives, and after a failed one: no
 * action held. With every area off the server's answer is today's staff rule
 * anyway (D56), so a slow or failed config only ever hides a button.
 */
export const NO_DESIGNER_PERMISSIONS: DesignerPermissions = Object.freeze({
  'template.share': false,
  'template.share_global': false,
  'team.create_mock': false,
});

/**
 * The designer actions the signed-in user holds (R3-8, R60, R63), read once
 * from `/api/designer/config/` — the only backend source of this answer for
 * the SPA (C18). This replaces the old staff-flag hook: while every area is
 * off the server decides each action with the legacy staff rule, so a staff
 * user keeps exactly today's buttons.
 */
export function useDesignerPermissions(): DesignerPermissions {
  const [permissions, setPermissions] = useState(NO_DESIGNER_PERMISSIONS);

  useEffect(() => {
    designerApi
      .getConfig()
      .then(config => setPermissions(config.permissions))
      .catch(() => setPermissions(NO_DESIGNER_PERMISSIONS));
  }, []);

  return permissions;
}
