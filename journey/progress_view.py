from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView


class GameProgressPageView(LoginRequiredMixin, TemplateView):
    """
    Serves the game progress dashboard React application.

    Requires a signed-in user (journey dashboard pages are not public).
    """

    template_name = "journey_dashboard/index.html"
    login_url = "login"
