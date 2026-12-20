"""External-game self-service: edit, delete and multi-add."""

from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _, ngettext
from django.views import View

from officials.forms_selfservice import (
    ExternalGameForm,
    ExternalGameFormSet,
    load_association_choices,
)
from officials.identity import acting_official_id
from officials.models import Official, OfficialExternalGames

from ..events import (
    ACTION_EXTERNAL_ADD,
    ACTION_EXTERNAL_DELETE,
    ACTION_EXTERNAL_EDIT,
    OUTCOME_SUCCESS,
    record_request_event,
)
from ..navigation import (
    ASSIGNMENTS_URL_NAME,
    profile_gamelist_url,
    safe_next,
    selfservice_banner_context,
)
from ..policy import SelfServiceWriteMixin, can_edit_official


class _ExternalEntryMixin(SelfServiceWriteMixin):
    """Shared lookup for the external-game write views: the owner or staff.

    Self-service (D54): an official edits or deletes only their own external
    games; ownership is checked in ``get_entry`` (``can_edit_official``).
    Someone else's entry is ``officials.manage``.
    """

    # R3-1 view check: an official changes only their own external games.
    self_service = True

    def get_entry(self, request, pk) -> OfficialExternalGames:
        entry = get_object_or_404(
            OfficialExternalGames.objects.select_related("official", "association"),
            pk=pk,
        )
        if not can_edit_official(request, entry.official_id):
            raise PermissionDenied(_("officials.selfservice.not_owner"))
        return entry


class ExternalGameEditView(_ExternalEntryMixin, View):
    """Edit one external game. Owners see the subset of fields they may change;
    staff additionally get the official, the notification date and the
    reporter name.

    Self-service (D54): the owner's own entry, checked in ``get_entry``.
    """

    template_name = "officials/selfservice/external_form.html"

    def get(self, request, pk):
        entry = self.get_entry(request, pk)
        return self._render(
            request,
            entry,
            ExternalGameForm(instance=entry, staff=self.acts_for_others(request)),
        )

    def post(self, request, pk):
        entry = self.get_entry(request, pk)
        form = ExternalGameForm(
            request.POST, instance=entry, staff=self.acts_for_others(request)
        )
        if form.is_valid():
            self._apply_staff_target(request, form)
        if form.errors:
            return self._render(request, entry, form)

        entry = form.save()
        if self.acts_for_others(request) and form.cleaned_data.get("official_id"):
            entry.official_id = form.cleaned_data["official_id"]
            entry.save(update_fields=["official"])
        record_request_event(
            request,
            official=entry.official_id,
            action=ACTION_EXTERNAL_EDIT,
            outcome=OUTCOME_SUCCESS,
        )
        messages.success(request, _("officials.external.saved"))
        return redirect(profile_gamelist_url(entry.official, entry.date.year))

    @staticmethod
    def _apply_staff_target(request, form) -> None:
        posted_id = form.cleaned_data.get("official_id")
        if not posted_id:
            return
        if not Official.objects.filter(pk=posted_id).exists():
            form.add_error("official_id", _("officials.external.official_not_found"))

    def _render(self, request, entry, form):
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "entry": entry,
                **selfservice_banner_context(request),
            },
        )


class ExternalGameDeleteView(_ExternalEntryMixin, View):
    """Hard-delete one external game (confirm first; no soft delete).

    Self-service (D54): the owner's own entry, checked in ``get_entry``.
    """

    template_name = "officials/selfservice/delete_confirm.html"

    def get(self, request, pk):
        entry = self.get_entry(request, pk)
        return render(
            request,
            self.template_name,
            {"entry": entry, **selfservice_banner_context(request)},
        )

    def post(self, request, pk):
        entry = self.get_entry(request, pk)
        official = entry.official
        season = entry.date.year
        official_id = entry.official_id
        entry.delete()
        record_request_event(
            request,
            official=official_id,
            action=ACTION_EXTERNAL_DELETE,
            outcome=OUTCOME_SUCCESS,
        )
        messages.success(request, _("officials.external.deleted"))
        return redirect(profile_gamelist_url(official, season))


class ExternalGameMultiAddView(SelfServiceWriteMixin, View):
    """Report several external games in one submission, all-or-nothing.

    "Weitere Zeile hinzufügen" is a plain submit button that rebuilds the
    formset with one more row, so the whole flow works without JavaScript.

    Self-service (D54): an official reports games for themselves only;
    ``target_official`` pins the write to ``acting_official_id``. Reporting
    for someone else is ``officials.manage``.
    """

    # R3-1 view check: an official reports only their own external games.
    self_service = True

    template_name = "officials/selfservice/external_multi_form.html"

    def _formset_official_id(self, request):
        """Target official for duplicate checks, before the final write."""
        if self.acts_for_others(request):
            try:
                return int((request.POST.get("official_id") or "").strip())
            except (TypeError, ValueError):
                return None
        return acting_official_id(request)

    def _formset(self, request, data=None):
        return ExternalGameFormSet(
            data,
            form_kwargs={
                "staff": self.acts_for_others(request),
                "associations": load_association_choices(),
            },
            official_id=self._formset_official_id(request),
        )

    def get(self, request):
        return self._render(request, self._formset(request))

    def post(self, request):
        data = request.POST
        if "add_row" in request.POST:
            data = request.POST.copy()
            try:
                total = int(data.get("form-TOTAL_FORMS") or 1)
            except (TypeError, ValueError):
                total = 1
            data["form-TOTAL_FORMS"] = str(total + 1)
            return self._render(request, self._formset(request, data), adding_row=True)

        formset = self._formset(request, data)
        if not formset.is_valid():
            messages.error(request, _("officials.external.check_marked_rows"))
            return self._render(request, formset)

        filled = [form for form in formset if form.has_changed()]
        if not filled:
            messages.error(request, _("officials.external.fill_one_row"))
            return self._render(request, formset)

        try:
            target = self.target_official(request)
        except Official.DoesNotExist:
            messages.error(request, _("officials.selfservice.official_id_required"))
            return self._render(request, formset)

        reporter = _reporter_name(request, target, self.acts_for_others(request))
        with transaction.atomic():
            for form in filled:
                entry = form.save(commit=False)
                entry.official = target
                entry.notification_date = date.today()
                entry.reporter_name = reporter
                entry.save()
        count = len(filled)
        record_request_event(
            request,
            official=target,
            action=ACTION_EXTERNAL_ADD,
            outcome=OUTCOME_SUCCESS,
            metadata={"rows": count},
        )
        messages.success(
            request,
            ngettext(
                "officials.external.entries_saved_one",
                "officials.external.entries_saved_other",
                count,
            )
            % {"count": count},
        )
        return redirect(profile_gamelist_url(target, date.today().year))

    def _render(self, request, formset, adding_row=False):
        return render(
            request,
            self.template_name,
            {
                "formset": formset,
                "adding_row": adding_row,
                "next_url": safe_next(request, default=reverse(ASSIGNMENTS_URL_NAME)),
                **selfservice_banner_context(request),
            },
        )


def _reporter_name(request, target: Official, for_others: bool) -> str:
    """Who reported: the acting account's name, or the official's own."""
    if for_others and request.user.is_authenticated:
        return request.user.username
    return f"{target.first_name} {target.last_name}"
