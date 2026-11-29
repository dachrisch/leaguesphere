from django.urls import path

from league_manager.chat_agent.views import chat

urlpatterns = [path("", chat, name="chat-agent-chat")]
