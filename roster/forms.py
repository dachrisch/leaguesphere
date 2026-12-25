"""Roster and transfer forms (moved out of passcheck in Phase R2).

Same fields and same German labels as before: the pages moved, the form contract
did not. The only import that changed is the model module.
"""

from datetime import datetime

from dal import autocomplete
from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from gamedays.models import Person, Team
from roster.models import (
    LEFT_REASON_CHOICES,
    PassNumberChangeRequest,
    Player,
    PlayerBan,
    Playerlist,
    PlayerlistTransfer,
)
from roster.service.roster_season_service import RosterSeasonService
from roster.service.transfer_deadline_service import TransferDeadlineService
from roster.service.transfer_service import TransferService

# ``Player.pass_number`` holds 20 characters.
MAX_PASS_NUMBER = 10**20 - 1


class PlayerlistLeaveForm(forms.Form):
    reason = forms.ChoiceField(choices=LEFT_REASON_CHOICES, label=_("Grund"))


class PlayerlistCreateForm(forms.ModelForm):
    # The transfer form edits no roster field (all disabled): it must not
    # re-require the jersey of the row it moves.
    jersey_required_for_players = True
    first_name = forms.CharField(label="Vorname", max_length=50)
    last_name = forms.CharField(label="Nachname", max_length=50)
    year_of_birth = forms.IntegerField(
        label="Geburtsjahr", min_value=1900, max_value=2100
    )
    sex = forms.TypedChoiceField(
        label="Geschlecht", choices=Person.SEX_CHOICES, coerce=int
    )
    pass_number = forms.IntegerField(
        label="Passnummer", min_value=0, max_value=MAX_PASS_NUMBER
    )
    foreigner_marker = forms.BooleanField(
        required=False, label=_("A – Ausländerkennzeichnung")
    )
    has_youth_pass = forms.BooleanField(required=False, label=_("J – Jugendpass"))

    class Meta:
        model = Playerlist
        fields = ["team", "jersey_number", "sideline_role"]
        labels = {
            "team": "Team",
            "jersey_number": "Trikotnummer",
            "sideline_role": _("Sideline-Rolle (Trainer, Physio, ...)"),
        }
        widgets = {"team": autocomplete.ModelSelect2(url="/dal/team")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.user = kwargs.get("initial", {}).get("user")
        # A sideline entry has no jersey; a player still needs one (the model
        # allows NULL, the form enforces the number for players in ``clean``).
        self.fields["jersey_number"].required = False
        current_year = datetime.today().year
        self.fields["year_of_birth"].widget.attrs["min"] = current_year - 70
        self.fields["year_of_birth"].widget.attrs["max"] = current_year - 5

        initial_team = self.initial.get("team")
        if initial_team is None:
            from gamedays.service.team_name_history import find_team_by_short_name

            try:
                initial_team = find_team_by_short_name(self.user.username)
            except AttributeError:
                initial_team = None
        if initial_team is not None:
            self.fields["team"].initial = initial_team
            self.fields["team"].label_from_instance = lambda obj: obj.description

        if self.user and self.user.is_staff:
            self.fields["team"].queryset = Team.objects.all()
        else:
            self.fields["team"].widget = forms.HiddenInput()

        if self.instance and self.instance.pk:
            self.fields["first_name"].initial = self.instance.player.person.first_name
            self.fields["last_name"].initial = self.instance.player.person.last_name
            self.fields["pass_number"].initial = self.instance.player.pass_number
            self.fields["year_of_birth"].initial = (
                self.instance.player.person.year_of_birth
            )
            self.fields["sex"].initial = self.instance.player.person.sex
            self.fields["foreigner_marker"].initial = (
                self.instance.player.foreigner_marker
            )
            self.fields["has_youth_pass"].initial = self.instance.player.has_youth_pass

    def clean(self):
        cleaned = super().clean()
        # A sideline entry (Trainer, Physio, ...) wears no jersey: the role
        # replaces the number instead of coexisting with it.
        if cleaned.get("sideline_role") is not None:
            cleaned["jersey_number"] = None
        elif self.jersey_required_for_players and cleaned.get("jersey_number") is None:
            self.add_error("jersey_number", _("Dieses Feld darf nicht leer sein."))
        elif self.jersey_required_for_players and self._jersey_is_taken(cleaned):
            self.add_error(
                "jersey_number",
                _("Diese Trikotnummer ist in diesem Team bereits vergeben."),
            )
        return cleaned

    def _jersey_is_taken(self, cleaned) -> bool:
        """Whether another active player of the team wears the number.

        MariaDB does not enforce the model's conditional unique constraint, so
        the form does. Rows of another season may repeat a number (a carried
        over roster); an unchanged number is never refused, so a player whose
        number is already double stays editable.
        """
        team, number = cleaned.get("team"), cleaned.get("jersey_number")
        if team is None or number is None:
            return False
        if self.instance.pk and not {"team", "jersey_number"} & set(self.changed_data):
            return False
        season_id = self.instance.season_id
        if season_id is None:
            season = RosterSeasonService.current_season(team)
            season_id = season.pk if season is not None else None
        return (
            Playerlist.objects.filter(
                Q(season_id=season_id) | Q(season_id__isnull=True),
                team=team,
                jersey_number=number,
                left_on__isnull=True,
            )
            .exclude(pk=self.instance.pk)
            .exists()
        )

    def save(self, commit=True):
        person = Person(
            first_name=self.cleaned_data.get("first_name"),
            last_name=self.cleaned_data.get("last_name"),
            year_of_birth=self.cleaned_data.get("year_of_birth"),
            sex=self.cleaned_data.get("sex"),
        )
        player = Player(
            person=person,
            pass_number=self.cleaned_data.get("pass_number"),
            foreigner_marker=bool(self.cleaned_data.get("foreigner_marker")),
            has_youth_pass=bool(self.cleaned_data.get("has_youth_pass")),
        )
        playerlist = super().save(commit=False)
        playerlist.player = player

        if commit:
            person.save()
            player.save()
            playerlist.save()
            self.save_m2m()

        return playerlist


class PlayerlistUpdateForm(PlayerlistCreateForm):
    change_note = forms.CharField(
        required=False,
        label=_("Begründung für die Liga"),
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, can_edit_markers=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.can_edit_markers = can_edit_markers
        if can_edit_markers:
            self.fields.pop("change_note", None)
        else:
            self.fields["change_note"].help_text = _(
                "Optional: kurze Begründung für die Änderung an Passnummer oder "
                "Kennzeichnungen."
            )
        if self.instance and self.instance.pk:
            player = self.instance.player
            self._original = {
                "pass_number": str(player.pass_number),
                "jersey_number": self.instance.jersey_number,
                "foreigner_marker": bool(player.foreigner_marker),
                "has_youth_pass": bool(player.has_youth_pass),
            }
        else:
            self._original = {
                "pass_number": str(self.initial.get("pass_number", "") or ""),
                "jersey_number": self.initial.get("jersey_number"),
                "foreigner_marker": bool(self.initial.get("foreigner_marker")),
                "has_youth_pass": bool(self.initial.get("has_youth_pass")),
            }

    def restricted_changes(self) -> dict:
        """The pass/jersey-number and marker changes a team asks the league to approve."""
        if self.can_edit_markers or not hasattr(self, "_original"):
            return {}
        changes = {}
        number = self.cleaned_data.get("pass_number")
        if number is not None and str(number) != self._original["pass_number"]:
            changes["pass_number"] = str(number)
        jersey = self.cleaned_data.get("jersey_number")
        if jersey is not None and jersey != self._original["jersey_number"]:
            changes["jersey_number"] = jersey
        for field in ("foreigner_marker", "has_youth_pass"):
            value = bool(self.cleaned_data.get(field))
            if value != self._original[field]:
                changes[field] = value
        return changes

    def clean(self):
        cleaned = super().clean()
        if (
            not self.can_edit_markers
            and self.instance.pk
            and self.restricted_changes()
            and PassNumberChangeRequest.objects.filter(
                player_id=self.instance.player_id, status="pending"
            ).exists()
        ):
            self.add_error(
                None,
                _("Für diesen Spieler ist bereits ein Änderungsantrag offen."),
            )
        return cleaned

    def save(self, commit=True):
        # Deliberately not super(): that is PlayerlistCreateForm.save, which
        # creates a new Person/Player. An update must keep the existing identity.
        playerlist = forms.ModelForm.save(self, commit=False)
        person = playerlist.player.person
        person.first_name = self.cleaned_data.get("first_name")
        person.last_name = self.cleaned_data.get("last_name")
        person.year_of_birth = self.cleaned_data.get("year_of_birth")
        person.sex = self.cleaned_data.get("sex")
        player = playerlist.player
        if not self.can_edit_markers:
            # A team's changes to pass/jersey number/markers become a league
            # request; the view creates it from ``restricted_changes`` after
            # the save.
            player.pass_number = self._original["pass_number"]
            if self.cleaned_data.get("sideline_role") is not None:
                playerlist.jersey_number = None
            else:
                playerlist.jersey_number = self._original["jersey_number"]
            player.foreigner_marker = self._original["foreigner_marker"]
            player.has_youth_pass = self._original["has_youth_pass"]
        else:
            player.pass_number = str(self.cleaned_data["pass_number"])
            player.foreigner_marker = bool(self.cleaned_data.get("foreigner_marker"))
            player.has_youth_pass = bool(self.cleaned_data.get("has_youth_pass"))

        if commit:
            person.save(
                update_fields=["first_name", "last_name", "year_of_birth", "sex"]
            )
            if self.can_edit_markers:
                player.save(
                    update_fields=[
                        "pass_number",
                        "foreigner_marker",
                        "has_youth_pass",
                    ]
                )
            playerlist.save()
            self.save_m2m()

        return playerlist


class PlayerlistTransferForm(PlayerlistCreateForm):
    jersey_required_for_players = False
    new_team = forms.ModelChoiceField(
        queryset=Team.objects.all(),
        label="Neues Team",
        widget=autocomplete.ModelSelect2(url="/dal/team"),
        required=True,
    )
    note = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 5}),
        required=False,
        label="Notiz für Grund Genehmigung/Ablehnung",
    )
    hardship_note = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
        label=_("Härtefall-Begründung (§60b)"),
        help_text=_(
            "Nach dem Wechselschluss erforderlich, um den Transfer zu genehmigen."
        ),
    )
    confirm_landesverband = forms.BooleanField(
        required=False,
        label=_(
            "Hiermit bestätige ich, dass mein Landesverband über den Transfer "
            "informiert ist"
        ),
    )

    def __init__(self, *args, action_type=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Markers belong to the player form, not the transfer decision form.
        self.fields.pop("foreigner_marker", None)
        self.fields.pop("has_youth_pass", None)
        self.action_type = action_type

        fields_order = ["new_team", "note", "hardship_note", "confirm_landesverband"]
        exclude_fields_for_disabled = [
            "new_team",
            "note",
            "hardship_note",
            "confirm_landesverband",
        ]
        for field_name in self.fields:
            if field_name not in exclude_fields_for_disabled:
                self.fields[field_name].disabled = True
                self.fields[field_name].required = False
                fields_order = fields_order + [field_name]
        self.pending_transfer: PlayerlistTransfer | None = (
            PlayerlistTransfer.objects.filter(
                current_team=self.instance, status="pending"
            )
            .order_by("-pk")
            .first()
        )
        # §60b: the hardship reason is only asked for (and only required) once
        # the season's Wechselschluss has passed.
        self.deadline_verdict = (
            TransferDeadlineService(self.pending_transfer).verdict()
            if self.pending_transfer is not None
            else None
        )
        if self.deadline_verdict is None or not self.deadline_verdict.passed:
            self.fields.pop("hardship_note", None)
        self.order_fields(fields_order)
        if self.pending_transfer:
            # Released already: the row's transfer is the authority, the
            # receiving team is not re-picked and there is nothing to release.
            self.fields["new_team"].initial = self.pending_transfer.new_team
            self.fields["new_team"].disabled = True
            self.fields["new_team"].label_from_instance = lambda obj: obj.description
            self.fields.pop("confirm_landesverband")

    def clean(self):
        cleaned = super().clean()
        if self.instance.left_on is not None:
            self.add_error(
                None,
                _("Dieser Spieler hat das Team bereits verlassen."),
            )
        if self.action_type == "pending":
            if self.pending_transfer is not None:
                self.add_error(None, _("Es ist bereits ein Transfer offen."))
            elif not cleaned.get("confirm_landesverband"):
                self.add_error(
                    "confirm_landesverband",
                    _("Bitte bestätige, dass der Landesverband informiert ist."),
                )
        elif self.action_type in ("league_approve", "approved", "rejected"):
            if self.pending_transfer is None:
                self.add_error(None, _("Es ist kein offener Transfer vorhanden."))
            elif (
                self.action_type in ("league_approve", "approved")
                and self.deadline_verdict is not None
                and self.deadline_verdict.passed
                and not cleaned.get("hardship_note")
            ):
                self.add_error(
                    "hardship_note",
                    _(
                        "Nach dem Wechselschluss ist eine Härtefall-Begründung "
                        "erforderlich (§60b)."
                    ),
                )
        return cleaned

    def save(self, commit=True):
        # The form edits no Playerlist field (they are all disabled): saving
        # means releasing/deciding a transfer, so commit=False must not touch
        # the database.
        if not commit:
            return self.instance
        new_team = self.cleaned_data.get("new_team")
        note = self.cleaned_data.get("note")
        transfer_service = TransferService(self.instance, new_team, self.user, note)
        transfer_service.handle_transfer(
            self.action_type,
            confirmed=bool(self.cleaned_data.get("confirm_landesverband")),
            hardship_note=self.cleaned_data.get("hardship_note") or "",
        )

        return self.instance


class BanOverrideForm(forms.ModelForm):
    """Staff override of a Wechselsperre: a new end date and a mandatory note.

    The end date is required here even though the model allows an empty one
    (empty = derived from the schedule): an override must say *when* the ban
    ends, and the note says why. Both are shown in the quote and the history.
    """

    end_date = forms.DateField(
        label=_("Sperre bis"),
        required=True,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    note = forms.CharField(
        label=_("Begründung (erforderlich)"),
        required=True,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    class Meta:
        model = PlayerBan
        fields = ["end_date", "note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ban = self.instance
        if ban is not None and ban.pk:
            self.fields["end_date"].initial = ban.end_date
            self.fields["note"].initial = ban.note


class PlayerBanForm(forms.ModelForm):
    """Staff-set disciplinary ban: a period, an optional rule and a reason.

    ``ban_type`` and the player are set by the view (a manual ban is always a
    disciplinary one on the row the staff opened). The end date is required
    even though the model allows an empty one: a ban without an end never
    expires by itself, and the staff can still lift it early.
    """

    start_date = forms.DateField(
        label=_("Sperre ab"),
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    end_date = forms.DateField(
        label=_("Sperre bis"),
        required=True,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    rule_reference = forms.CharField(
        label=_("Regelbezug"),
        required=False,
        help_text=_("Optional, z. B. §147."),
    )
    note = forms.CharField(
        label=_("Begründung (erforderlich)"),
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    class Meta:
        model = PlayerBan
        fields = ["start_date", "end_date", "rule_reference", "note"]

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start is not None and end is not None and end < start:
            self.add_error(
                "end_date", _("Die Sperre kann nicht vor ihrem Beginn enden.")
            )
        return cleaned


class PassNumberForm(forms.Form):
    """A team asks for a pass-number or marker change - or the Liga edits it.

    The same form serves both paths (plan Phase 9): ``direct=True`` is the
    privileged edit, which needs no reason; a request must justify itself,
    because the league decides on that text. A request may change the pass
    number, either sheet marker, or both; at least one must change.
    """

    new_number = forms.IntegerField(
        label=_("Neue Passnummer"),
        min_value=1,
        max_value=MAX_PASS_NUMBER,
        required=False,
    )
    foreigner_marker = forms.BooleanField(
        required=False, label=_("A – Ausländerkennzeichnung")
    )
    has_youth_pass = forms.BooleanField(required=False, label=_("J – Jugendpass"))
    note = forms.CharField(
        label=_("Begründung (erforderlich)"),
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, direct=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.direct = direct
        if direct:
            self.fields["new_number"].label = _("Passnummer")
            self.fields["note"].required = False
            self.fields["note"].label = _("Notiz")

    def clean(self):
        cleaned = super().clean()
        if not self.direct and not cleaned.get("new_number"):
            markers_changed = bool(cleaned.get("foreigner_marker")) != bool(
                self.initial.get("foreigner_marker")
            ) or bool(cleaned.get("has_youth_pass")) != bool(
                self.initial.get("has_youth_pass")
            )
            if not markers_changed:
                self.add_error(
                    None,
                    _("Bitte eine neue Passnummer oder eine Kennzeichnung ändern."),
                )
        return cleaned


class PassNumberDecisionForm(forms.Form):
    """Approve or reject one pending pass-number request."""

    decision = forms.ChoiceField(
        choices=(("approve", _("Genehmigen")), ("reject", _("Ablehnen"))),
        widget=forms.HiddenInput,
    )
    note = forms.CharField(
        label=_("Notiz"),
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
