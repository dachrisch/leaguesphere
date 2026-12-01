from django.urls import path

from league_manager.chat_agent.views import (
    chat,
    close_conversation,
    get_conversation,
    get_job,
    ticket_confirm,
    ticket_draft,
    ticket_undo,
)

urlpatterns = [
    path("", chat, name="chat-agent-chat"),
    path("<int:job_id>/", get_job, name="chat-agent-job"),
    path(
        "conversations/<int:conversation_id>/",
        get_conversation,
        name="chat-agent-conversation",
    ),
    path(
        "conversations/<int:conversation_id>/close/",
        close_conversation,
        name="chat-agent-conversation-close",
    ),
    path("tickets/draft/", ticket_draft, name="chat-agent-ticket-draft"),
    path(
        "tickets/<int:draft_id>/confirm/",
        ticket_confirm,
        name="chat-agent-ticket-confirm",
    ),
    path("tickets/<int:draft_id>/undo/", ticket_undo, name="chat-agent-ticket-undo"),
]
