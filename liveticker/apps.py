from django.apps import AppConfig


class LivetickerConfig(AppConfig):
    name = "liveticker"

    def ready(self):
        from liveticker import checks  # noqa: F401 -- registers the deploy checks
        from liveticker.service import push_outbox
        from liveticker.service.gamedays_hooks import register

        register()
        push_outbox.connect()
