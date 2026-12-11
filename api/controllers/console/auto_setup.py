"""Automatic admin setup and login endpoints for classroom/demo deployments.

Invariant: both endpoints are inert unless ``AUTO_SETUP_ENABLED`` is set. The flag is a
deployment-level opt-in that trades authentication for zero-friction access, so it must
never be enabled on deployments reachable by untrusted users.
"""

from http import HTTPStatus

from flask import Response, make_response, request
from flask_restx import Resource

from configs import dify_config
from controllers.common.schema import register_response_schema_models
from libs.helper import dump_response, extract_remote_ip
from libs.token import (
    set_access_token_to_cookie,
    set_csrf_token_to_cookie,
    set_refresh_token_to_cookie,
)
from models.account import Account
from services.account_service import AccountService, TokenPair

from . import console_ns
from .error import AlreadySetupError, AutoSetupAccountNotFoundError, AutoSetupDisabledError
from .setup import SetupRequestPayload, SetupResponse, initialize_system
from .wraps import only_edition_self_hosted, setup_required

register_response_schema_models(console_ns, SetupResponse)


def _ensure_auto_setup_enabled() -> None:
    """Require the deployment-level opt-in before serving either endpoint.

    Preconditions: none.
    Postconditions: returns normally only when AUTO_SETUP_ENABLED is true; raises
    AutoSetupDisabledError otherwise. Has no side effects.
    """
    if not dify_config.AUTO_SETUP_ENABLED:
        raise AutoSetupDisabledError()


def _resolve_auto_login_account() -> Account | None:
    """Pick the account automatic login enters as.

    Preconditions: none.
    Postconditions: returns the account matching AUTO_SETUP_ADMIN_EMAIL when present,
    otherwise the account holding the earliest owner membership, otherwise None when
    setup has not created any account yet. Has no side effects.
    """
    account = AccountService.get_account_by_email_with_case_fallback(dify_config.AUTO_SETUP_ADMIN_EMAIL)
    return account if account is not None else AccountService.get_first_owner_account()


def _session_response(tokens: TokenPair) -> Response:
    """Build the cookie-bearing success response, mirroring the password login flow.

    Preconditions: tokens were freshly issued by the account session gateway.
    Postconditions: the returned response carries CSRF, access, and refresh cookies.
    """
    # response-contract:ignore cookie-bearing Flask response
    response = make_response(dump_response(SetupResponse, {"result": "success"}))
    set_csrf_token_to_cookie(request, response, tokens.csrf_token)
    set_access_token_to_cookie(request, response, tokens.access_token)
    set_refresh_token_to_cookie(request, response, tokens.refresh_token)
    return response


@console_ns.route("/auto-install")
class AutoInstallApi(Resource):
    @console_ns.doc("auto_install")
    @console_ns.doc(description="Run first-time setup automatically with deployment-configured admin credentials")
    @console_ns.response(201, "Success", console_ns.models[SetupResponse.__name__])
    @only_edition_self_hosted
    def post(self):
        """Initialize the system with the configured admin account.

        Idempotent by design: an already-completed setup is reported as success so the
        caller can proceed to automatic login without special-casing retries.

        Preconditions: AUTO_SETUP_ENABLED; self-hosted edition.
        Postconditions: on success the admin account, its owner workspace, and the setup
        marker exist; on an already-completed setup no state changes. Raises
        AutoSetupDisabledError when the feature is off.
        """
        _ensure_auto_setup_enabled()
        try:
            initialize_system(
                SetupRequestPayload(
                    email=dify_config.AUTO_SETUP_ADMIN_EMAIL,
                    name=dify_config.AUTO_SETUP_ADMIN_NAME,
                    password=dify_config.AUTO_SETUP_ADMIN_PASSWORD,
                ),
                automatic=True,
            )
        except AlreadySetupError:
            pass
        return dump_response(SetupResponse, {"result": "success"}), HTTPStatus.CREATED


@console_ns.route("/auto-login")
class AutoLoginApi(Resource):
    @console_ns.doc("auto_login")
    @console_ns.doc(description="Issue a console session for the auto-setup admin account without credentials")
    @console_ns.response(200, "Success", console_ns.models[SetupResponse.__name__])
    @setup_required
    @only_edition_self_hosted
    def post(self):
        """Log in as the auto-setup admin and return the session via cookies.

        Preconditions: AUTO_SETUP_ENABLED; setup completed.
        Postconditions: on success the response carries access, refresh, and CSRF cookies
        for the resolved account. Raises AutoSetupAccountNotFoundError when no account
        exists yet, and AutoSetupDisabledError when the feature is off.
        """
        _ensure_auto_setup_enabled()
        account = _resolve_auto_login_account()
        if account is None:
            raise AutoSetupAccountNotFoundError()
        tokens = AccountService.login(account, ip_address=extract_remote_ip(request))
        return _session_response(tokens)
