import { useEffect, useState } from 'react';
import { designerApi } from '../api/designerApi';

/**
 * The designer's own config payload (`/api/designer/config/`): a username and
 * an avatar URL. It is not the `User` serializer (`{id, username, email}`), so
 * it stays a local type rather than a generated alias (Phase 8, C3a finding).
 */
// eslint-disable-next-line no-restricted-syntax -- C3a contract finding (#2749): the config payload, not the `User` serializer.
export interface CurrentUser {
  username: string;
  avatarUrl: string | null;
}

const DEFAULT_CURRENT_USER: CurrentUser = { username: '', avatarUrl: null };

export function useCurrentUser(): CurrentUser {
  const [currentUser, setCurrentUser] = useState<CurrentUser>(DEFAULT_CURRENT_USER);

  useEffect(() => {
    designerApi.getConfig()
      .then(config => setCurrentUser({ username: config.username, avatarUrl: config.avatar_url }))
      .catch(() => setCurrentUser(DEFAULT_CURRENT_USER));
  }, []);

  return currentUser;
}
