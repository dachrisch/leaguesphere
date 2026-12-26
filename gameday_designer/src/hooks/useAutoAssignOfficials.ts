import { useCallback, useState } from 'react';
import { useTypedTranslation } from '../i18n/useTypedTranslation';
import type { DesignerActionsApi } from './api/useDesignerActions';
import type { NotificationType } from '../types/designer';

interface AutoAssignOfficialsOptions {
  id: string | undefined;
  designerActions: Pick<DesignerActionsApi, 'autoAssignOfficials'>;
  /** Send the current canvas to the server. */
  save: () => Promise<void>;
  /** Replace the canvas with the server's. */
  load: () => Promise<void>;
  addNotification: (message: string, type?: NotificationType, title?: string) => void;
}

/** The "assign officials" action, reporting what was and was not assigned. */
export function useAutoAssignOfficials({
  id, designerActions, save, load, addNotification,
}: AutoAssignOfficialsOptions) {
  const { t } = useTypedTranslation(['ui']);
  const [isAutoAssigning, setIsAutoAssigning] = useState(false);

  const handleAutoAssignOfficials = useCallback(async () => {
    if (!id) return;
    setIsAutoAssigning(true);
    try {
      // The server works on its stored canvas and load() replaces ours, so
      // edits the auto-save has not sent yet must get there first.
      await save();
      const { assigned_count: assigned, open_count: open } =
        await designerActions.autoAssignOfficials(parseInt(id));
      const messages: string[] = [];
      if (assigned > 0) messages.push(t('ui:notification.officialsAssigned', { count: assigned }));
      if (open > 0) messages.push(t('ui:notification.officialsOpen', { count: open }));
      addNotification(
        messages.join('. ') || t('ui:notification.officialsUnchanged'),
        open > 0 ? 'warning' : 'success',
        open > 0 ? t('ui:notification.title.warning') : t('ui:notification.title.success')
      );
      load();
    } catch {
      addNotification(t('ui:notification.officialsAssignFailed'), 'danger', t('ui:notification.title.error'));
    } finally {
      setIsAutoAssigning(false);
    }
  }, [id, designerActions, save, load, addNotification, t]);

  return { isAutoAssigning, handleAutoAssignOfficials };
}
