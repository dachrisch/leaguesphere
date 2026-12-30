"""django-webtest's header login with the unread count already annotated.

django-webtest authenticates its ``WEBTEST_USER`` header through a separate
backend inserted in front of the project backends; it would otherwise load a
bare user, and the header bell would query the count again. Only tests import
this module (via ``WEBTEST_AUTHENTICATION_BACKEND`` in dev settings).
"""

from django.contrib.auth import get_user_model
from django_webtest.backends import WebtestUserBackend

from notifications.auth_backends import NotificationsBackend, annotate_unread_count


class NotificationsWebtestUserBackend(WebtestUserBackend):
    def get_user(self, user_id):
        # Session requests consult the first backend's ``get_user``, which
        # would otherwise drop the annotation for every request after login.
        return NotificationsBackend().get_user(user_id)

    def authenticate(self, request, django_webtest_user):
        if not django_webtest_user:
            return None
        username = self.clean_username(django_webtest_user)
        UserModel = get_user_model()
        users = annotate_unread_count(UserModel._default_manager)
        user = users.filter(**{UserModel.USERNAME_FIELD: username}).first()
        created = False
        if user is None:
            user = UserModel._default_manager.create_user(username=username)
            user = users.get(pk=user.pk)
            created = True
        user = self.configure_user(request, user, created=created)
        return user if self.user_can_authenticate(user) else None
