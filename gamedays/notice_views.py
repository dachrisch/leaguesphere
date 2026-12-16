"""The gameday notice section of the staff edit page (F5.1).

Kept out of ``gamedays/views.py`` (already at the source-size budget) as a
small mixin: the notice rides on the existing gameday update page, so it is
covered by the same ``gameday.edit`` permission and the same audited write as
everything else there.
"""

from gamedays.forms import GamedayNoticeForm
from gamedays.service.gameday_notice import save_notice

#: The notice form's field names in the POST body (prefix "notice").
NOTICE_FIELDS = ("notice-kind", "notice-message")


class GamedayNoticeFormMixin:
    def get_notice_form(self, data=None):
        """The bound or initial notice form; ``None`` when the section is absent."""
        if data is not None and not any(field in data for field in NOTICE_FIELDS):
            # An ordinary gameday edit (or an old client) posts none of the
            # notice fields and must not clear the notice.
            return None
        return GamedayNoticeForm(
            data,
            instance=getattr(self.object, "notice", None),
            prefix="notice",
        )

    def notice_form_is_valid(self, notice_form) -> bool:
        return notice_form is None or notice_form.is_valid()

    def save_notice_form(self, notice_form) -> None:
        if notice_form is not None:
            data = notice_form.cleaned_data
            save_notice(
                self.object,
                kind=data["kind"],
                message=data["message"],
                user=self.request.user,
                clear=data.get("clear", False),
            )
