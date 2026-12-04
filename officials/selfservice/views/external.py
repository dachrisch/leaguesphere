"""External-game self-service: edit, delete and multi-add."""

from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from officials.forms_selfservice import (
    ExternalGameForm,
    ExternalGameFormSet,
    load_association_choices,
)
from officials.identity import acting_official_id
from officials.models import Official, OfficialExternalGames

from ..navigation import (
    ASSIGNMENTS_URL_NAME,
    profile_gamelist_url,
    safe_next,
    selfservice_banner_context,
)
from ..policy import SelfServiceWriteMixin, can_edit_official


class _ExternalEntryMixin(SelfServiceWriteMixin):
    """Shared lookup for the external-game write views: the owner or staff."""

    def get_entry(self, request, pk) -> OfficialExternalGames:
        entry = get_object_or_404(
            OfficialExternalGames.objects.select_related("official", "association"),
            pk=pk,
        )
        if not can_edit_official(request, entry.official_id):
            raise PermissionDenied("Dieser Eintrag gehört einer anderen Person.")
        return entry


class ExternalGameEditView(_ExternalEntryMixin, View):
    """Edit one external game. Owners see the subset of fields they may change;
    staff additionally get the official, the notification date and the
    reporter name."""

    template_name = "officials/selfservice/external_form.html"

    def get(self, request, pk):
        entry = self.get_entry(request, pk)
        return self._render(
            request,
            entry,
            ExternalGameForm(instance=entry, staff=request.user.is_staff),
        )

    def post(self, request, pk):
        entry = self.get_entry(request, pk)
        form = ExternalGameForm(
            request.POST, instance=entry, staff=request.user.is_staff
        )
        if form.is_valid():
            self._apply_staff_target(request, form)
        if form.errors:
            return self._render(request, entry, form)

        entry = form.save()
        if request.user.is_staff and form.cleaned_data.get("official_id"):
            entry.official_id = form.cleaned_data["official_id"]
            entry.save(update_fields=["official"])
        messages.success(request, "Eintrag gespeichert.")
        return redirect(profile_gamelist_url(entry.official, entry.date.year))

    @staticmethod
    def _apply_staff_target(request, form) -> None:
        posted_id = form.cleaned_data.get("official_id")
        if not posted_id:
            return
        if not Official.objects.filter(pk=posted_id).exists():
            form.add_error("official_id", "Offizielle-ID nicht gefunden.")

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
    """Hard-delete one external game (confirm first; no soft delete)."""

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
        entry.delete()
        messages.success(request, "Eintrag gelöscht.")
        return redirect(profile_gamelist_url(official, season))


class ExternalGameMultiAddView(SelfServiceWriteMixin, View):
    """Report several external games in one submission, all-or-nothing.

    "Weitere Zeile hinzufügen" is a plain submit button that rebuilds the
    formset with one more row, so the whole flow works without JavaScript.
    """

    template_name = "officials/selfservice/external_multi_form.html"

    @staticmethod
    def _formset_official_id(request):
        """Target official for duplicate checks, before the final write."""
        if request.user.is_authenticated and request.user.is_staff:
            try:
                return int((request.POST.get("official_id") or "").strip())
            except (TypeError, ValueError):
                return None
        return acting_official_id(request)

    def _formset(self, request, data=None):
        return ExternalGameFormSet(
            data,
            form_kwargs={
                "staff": request.user.is_staff,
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
            messages.error(request, "Bitte die markierten Zeilen prüfen.")
            return self._render(request, formset)

        filled = [form for form in formset if form.has_changed()]
        if not filled:
            messages.error(request, "Bitte mindestens eine Zeile ausfüllen.")
            return self._render(request, formset)

        try:
            target = self.target_official(request)
        except Official.DoesNotExist:
            messages.error(request, "Bitte eine Offizielle-ID angeben.")
            return self._render(request, formset)

        reporter = _reporter_name(request, target)
        with transaction.atomic():
            for form in filled:
                entry = form.save(commit=False)
                entry.official = target
                entry.notification_date = date.today()
                entry.reporter_name = reporter
                entry.save()
        messages.success(request, f"{len(filled)} Einträge gespeichert.")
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


def _reporter_name(request, target: Official) -> str:
    if request.user.is_authenticated and request.user.is_staff:
        return request.user.username
    return f"{target.first_name} {target.last_name}"
