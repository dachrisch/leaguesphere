import { useEffect, useState } from 'react';
import { designerApi } from '../api/designerApi';
import type { DesignerPermissions } from '../api/designerApiTypes';

/** Nothing held: before the config answers, and when the request fails. */
export const NO_DESIGNER_PERMISSIONS: DesignerPermissions = Object.freeze({
  'template.share': false,
  'template.share_global': false,
  'team.create_mock': false,
});

/**
 * The designer's permissions from `/api/designer/config/` (R6-4), replacing
 * the removed `is_staff` flag. Guards that read them only hide or disable
 * (R60): the server decides every request on its own grants.
 */
export function useDesignerPermissions(): DesignerPermissions {
  const [permissions, setPermissions] = useState<DesignerPermissions>(
    NO_DESIGNER_PERMISSIONS
  );
  useEffect(() => {
    designerApi
      .getConfig()
      .then(config => setPermissions(config.permissions))
      .catch(() => setPermissions(NO_DESIGNER_PERMISSIONS));
  }, []);
  return permissions;
}
