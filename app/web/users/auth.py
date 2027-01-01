from web.profiles.models import Profile
from functools import wraps
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.shortcuts import resolve_url
from django.core.exceptions import SuspiciousOperation
from mozilla_django_oidc.auth import (
    OIDCAuthenticationBackend as MozillaOIDCAuthenticationBackend,
)
from mozilla_django_oidc.utils import absolutify
import logging
from web.organizations.models import Federation
from django.contrib.sites.shortcuts import get_current_site
from web.core.mail import send_template_mail
from django.urls import reverse

LOGGER = logging.getLogger(__name__)


def user_passes_test(
    test_func, login_url=None, redirect_field_name=REDIRECT_FIELD_NAME, user_type=None
):
    """
    Decorator for views that checks that the user passes the given test,
    redirecting to the log-in page if necessary. The test should be a callable
    that takes the user object and returns True if the user passes.
    """

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if test_func(request.user, user_type):
                return view_func(request, *args, **kwargs)
            path = request.build_absolute_uri()
            resolved_login_url = resolve_url(login_url or settings.LOGIN_URL)
            # If the login url is the same scheme and net location then just
            # use the path as the "next" url.
            login_scheme, login_netloc = urlparse(resolved_login_url)[:2]
            current_scheme, current_netloc = urlparse(path)[:2]
            if (not login_scheme or login_scheme == current_scheme) and (
                not login_netloc or login_netloc == current_netloc
            ):
                path = request.get_full_path()
            from django.contrib.auth.views import redirect_to_login

            return redirect_to_login(path, resolved_login_url, redirect_field_name)

        return _wrapped_view

    return decorator


def auth_test(user, user_type):
    if not hasattr(user, "profile"):
        return False
    if isinstance(user_type, list):
        return hasattr(user, "user_type_values") and any(
            role in user.user_type_values for role in user_type
        )
    return hasattr(user, "user_type_values") and user_type in user.user_type_values


class OIDCAuthenticationBackend(MozillaOIDCAuthenticationBackend):
    def get_user(self, user_id):
        # Called on every request: ends running sessions of deactivated users
        user = super().get_user(user_id)
        return user if user and user.is_active else None

    def get_userinfo(self, access_token, id_token, payload):
        userinfo = super().get_userinfo(access_token, id_token, payload)
        userinfo.update(
            {settings.OIDC_FEDERATION_KEY: payload.get(settings.OIDC_FEDERATION_KEY)}
        )
        return userinfo

    def create_user(self, claims):
        user = super().create_user(claims)
        user.first_name = claims.get("given_name", "")
        user.last_name = claims.get("family_name", "")
        user.meta = {
            "claims": claims,
        }
        user = self.update_user_federation(user, claims)
        user.save()

        profile = Profile()
        profile.user = user
        profile.save()

        beheerder_recipient_list = list(
            self.UserModel.objects.beheerders().values_list("username", flat=True)
        )
        federation = Federation.objects.filter(
            federation_id=claims.get(settings.OIDC_FEDERATION_KEY)
        ).first()
        if (
            federation
            and federation.organization
            and federation.organization.federation_type
        ):
            federatie_beheerder_recipient_list = list(
                self.UserModel.objects.federation_beheerders_by_federation(
                    federation, federation.organization.federation_type
                ).values_list("username", flat=True)
            )
            if federatie_beheerder_recipient_list:
                beheerder_recipient_list = federatie_beheerder_recipient_list

        if settings.EMAIL_HOST_USER and beheerder_recipient_list:
            current_site = get_current_site(self.request)
            send_template_mail(
                "Omslagroute - gebruiker aangemaakt",
                "users/mail/gebruikers_beheerders_new_user.txt",
                {},
                beheerder_recipient_list,
                link_text="Geef deze gebruiker een rol",
                link_url="https://%s%s"
                % (current_site.domain, reverse("update_user", kwargs={"pk": user.id})),
            )

        return user

    def update_user_federation(self, user, claims):
        federation_id = claims.get(
            settings.OIDC_FEDERATION_KEY, settings.OIDC_FEDERATION_DEFAULT
        )
        user.federation, created = Federation.objects.get_or_create(
            federation_id=federation_id,
            defaults={"name": federation_id},
        )
        return user

    def update_user(self, user, claims):
        user = super().update_user(user, claims)
        user.first_name = claims.get("given_name", "")
        user.last_name = claims.get("family_name", "")
        user.meta = {
            "claims": claims,
        }
        user.save()
        return user

    def get_or_create_user(self, access_token, id_token, payload):

        user = super().get_or_create_user(access_token, id_token, payload)
        user.meta.update(
            {
                "payload": payload,
            }
        )
        user.save()
        return user

    def authenticate(self, request, **kwargs):
        """Authenticates a user based on the OIDC code flow."""

        self.request = request
        if not self.request:
            return None

        state = self.request.GET.get("state")
        code = self.request.GET.get("code")
        nonce = kwargs.pop("nonce", None)

        if not code or not state:
            return None

        reverse_url = self.get_settings(
            "OIDC_AUTHENTICATION_CALLBACK_URL", "oidc_authentication_callback"
        )

        token_payload = {
            "client_id": self.OIDC_RP_CLIENT_ID,
            "client_secret": self.OIDC_RP_CLIENT_SECRET,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": absolutify(self.request, reverse(reverse_url)),
            # 'redirect_uri': 'https://acc.omslagroute.amsterdam.nl%s' % reverse(reverse_url),
        }

        # Get the token
        token_info = self.get_token(token_payload)
        id_token = token_info.get("id_token")
        access_token = token_info.get("access_token")

        # Validate the token
        payload = self.verify_token(id_token, nonce=nonce)

        if payload:
            self.store_tokens(access_token, id_token)
            try:
                return self.get_or_create_user(access_token, id_token, payload)
            except SuspiciousOperation as exc:
                LOGGER.warning("failed to get or create user: %s", exc)
                return None

        return None
