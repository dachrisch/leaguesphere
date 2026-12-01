from django.urls import path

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
]
