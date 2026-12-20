from django import template

from gamedays.service.team_application_panel import panel_context

register = template.Library()


@register.inclusion_tag(
    "gamedays/partials/team_application_panel.html", takes_context=True
)
def team_application_panel(context, gameday):
    """The application panel of a gameday detail page (#3251)."""
    return panel_context(context.get("request"), gameday)
