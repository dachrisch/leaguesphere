from django.urls import path

from league_manager.chat_agent.tickets import (
    ticket_confirm,
    ticket_draft,
    ticket_duplicates,
    ticket_undo,
)
from league_manager.chat_agent.views import (
    close_conversation,
    config,
    conversation_detail,
    create_conversation,
    create_message,
    job_detail,
)

urlpatterns = [
    path("config/", config, name="chat-config"),
    path("conversations/", create_conversation, name="chat-conversation-list"),
    path(
        "conversations/<int:conversation_id>/",
        conversation_detail,
        name="chat-conversation-detail",
    ),
    path(
        "conversations/<int:conversation_id>/close/",
        close_conversation,
        name="chat-conversation-close",
    ),
    path(
        "conversations/<int:conversation_id>/messages/",
        create_message,
        name="chat-message-list",
    ),
    path("jobs/<int:job_id>/", job_detail, name="chat-job-detail"),
    path("ticket-drafts/", ticket_draft, name="chat-ticket-draft-list"),
    path(
        "ticket-drafts/<int:draft_id>/duplicates/",
        ticket_duplicates,
        name="chat-ticket-draft-duplicates",
    ),
    path(
        "ticket-drafts/<int:draft_id>/confirm/",
        ticket_confirm,
        name="chat-ticket-draft-confirm",
    ),
    path(
        "ticket-runs/<int:run_id>/undo/",
        ticket_undo,
        name="chat-ticket-run-undo",
    ),
]
