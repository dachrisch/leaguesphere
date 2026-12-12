import { useTranslation } from 'react-i18next';

import type { Namespace } from './createI18n';

export function useTypedTranslation<N extends Namespace>(namespace?: N | N[]) {
  return useTranslation(namespace);
}
