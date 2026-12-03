from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class UsernameOrEmailBackend(ModelBackend):
    """Authenticate with the account username or its unique email address."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        identifier = username or kwargs.get(get_user_model().USERNAME_FIELD)
        if not identifier or password is None:
            return None

        UserModel = get_user_model()
        if "@" in identifier:
            matches = list(UserModel._default_manager.filter(email__iexact=identifier)[:2])
            if len(matches) == 1:
                user = matches[0]
                if user and user.check_password(password) and self.user_can_authenticate(user):
                    return user
                return None
            if matches:
                return None

        return super().authenticate(request, username=identifier, password=password, **kwargs)
