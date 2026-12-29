import { useCallback } from 'react';
import { EventData, Joyride, STATUS, Step } from 'react-joyride';
import { trackEvent } from '../trackEvent';
import { useTypedTranslation } from '../i18n/useTypedTranslation';

interface DesignerTourProps {
  tourId: string;
  steps: Step[];
  run: boolean;
  onFinish: () => void;
  requireRealAction?: boolean;
}

function DesignerTour({ tourId, steps, run, onFinish, requireRealAction = false }: DesignerTourProps) {
  const { t } = useTypedTranslation(['ui']);

  const handleJoyrideEvent = useCallback(
    (data: EventData) => {
      const { status, type, index } = data;

      if (status === STATUS.FINISHED || status === STATUS.SKIPPED) {
        const eventName =
          status === STATUS.FINISHED
            ? `gd_tour_${tourId}_completed`
            : `gd_tour_${tourId}_skipped`;
        trackEvent(eventName, { step_index: index });
        onFinish();
        return;
      }

      if (type === 'step:after') {
        trackEvent(`gd_tour_${tourId}_step_completed`, {
          step_id: steps[index]?.target ?? '',
          step_index: index,
        });
      }
    },
    [tourId, steps, onFinish]
  );

  return (
    <Joyride
      steps={steps}
      run={run}
      onEvent={handleJoyrideEvent}
      continuous
      options={{
        buttons: requireRealAction ? ['back', 'close', 'skip'] : ['back', 'close', 'skip', 'primary'],
        showProgress: true,
        // A beacon marker sits on top of its target; on the compact toolbar
        // buttons and field headers it covered their labels. Show the tooltip
        // (which points at the target) directly instead. Without the dark
        // overlay the tour stays non-modal: an opened tooltip does not block
        // clicks on the toolbar and schedule the user still has to work with.
        skipBeacon: true,
        hideOverlay: true,
        // With the overlay gone the tooltip stays open while the user keeps
        // working, so it must neither trap focus, swallow clicks meant for
        // controls underneath it, nor pull the editor back to the step's
        // target whenever the schedule is scrolled. Only its own buttons stay
        // clickable.
        disableFocusTrap: true,
        skipScroll: true,
        // The Django site header is sticky at z-index 1035; a tooltip for the
        // toolbar right below it, e.g. the Templates button, would otherwise
        // render underneath it.
        zIndex: 1040,
      }}
      styles={{
        floater: { pointerEvents: 'none' },
        tooltip: { pointerEvents: 'none' },
        buttonBack: { pointerEvents: 'auto' },
        buttonClose: { pointerEvents: 'auto' },
        buttonPrimary: { pointerEvents: 'auto' },
        buttonSkip: { pointerEvents: 'auto' },
      }}
      locale={{
        back: t('ui:tour.controls.back'),
        next: t('ui:tour.controls.next'),
        nextWithProgress: t('ui:tour.controls.nextWithProgress'),
        skip: t('ui:tour.controls.skip'),
        last: t('ui:tour.controls.last'),
      }}
    />
  );
}

export default DesignerTour;
