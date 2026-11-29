from django.urls import path

from league_manager.chat_agent.views import chat, get_job

urlpatterns = [
    path("", chat, name="chat-agent-chat"),
    path("<int:job_id>/", get_job, name="chat-agent-job"),
]
