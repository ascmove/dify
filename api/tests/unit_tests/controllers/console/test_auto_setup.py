"""Console automatic setup and login in self-hosted deployments."""

from inspect import unwrap
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask
from werkzeug.exceptions import NotFound

from configs import dify_config
from controllers.console import auto_setup, setup, wraps
from controllers.console.error import (
    AutoSetupAccountNotFoundError,
    AutoSetupDisabledError,
    CredentialChangeDisabledError,
    NotInitValidateError,
    NotSetupError,
)
from controllers.console.workspace.account import AccountPasswordApi
from services.account_service import TokenPair
from services.feature_service import FeatureService


@pytest.fixture(autouse=True)
def classroom(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dify_config, "EDITION", "SELF_HOSTED")
    monkeypatch.setattr(dify_config, "AUTO_SETUP_ENABLED", True)
    monkeypatch.setattr(dify_config, "AUTO_SETUP_ADMIN_EMAIL", "Root@example.com")
    monkeypatch.setattr(dify_config, "AUTO_SETUP_ADMIN_NAME", "Root")
    monkeypatch.setattr(dify_config, "AUTO_SETUP_ADMIN_PASSWORD", "Passw0rd1")
    monkeypatch.setattr(wraps, "db", MagicMock())


@pytest.mark.parametrize("enabled", [False, True])
def test_feature_flags(monkeypatch: pytest.MonkeyPatch, enabled: bool) -> None:
    monkeypatch.setattr(dify_config, "AUTO_SETUP_ENABLED", enabled)
    monkeypatch.setattr(dify_config, "ENTERPRISE_ENABLED", False)
    features = FeatureService.get_system_features()
    assert features.enable_auto_setup is enabled
    assert features.enable_change_email is not enabled


def test_password_change_rejected_before_validation() -> None:
    with pytest.raises(CredentialChangeDisabledError):
        unwrap(AccountPasswordApi.post)(AccountPasswordApi())


@pytest.mark.parametrize("resource", [auto_setup.AutoInstallApi, auto_setup.AutoLoginApi])
def test_requires_feature_flag(
    monkeypatch: pytest.MonkeyPatch, resource: type[auto_setup.AutoInstallApi | auto_setup.AutoLoginApi]
) -> None:
    monkeypatch.setattr(dify_config, "AUTO_SETUP_ENABLED", False)
    with pytest.raises(AutoSetupDisabledError):
        resource().post()


@pytest.mark.parametrize("resource", [auto_setup.AutoInstallApi, auto_setup.AutoLoginApi])
def test_requires_self_hosted(
    monkeypatch: pytest.MonkeyPatch, resource: type[auto_setup.AutoInstallApi | auto_setup.AutoLoginApi]
) -> None:
    monkeypatch.setattr(dify_config, "EDITION", "CLOUD")
    with pytest.raises(NotFound):
        resource().post()


def test_auto_install_provisions_admin_once(app: Flask) -> None:
    with (
        app.test_request_context("/auto-install", method="POST"),
        patch.object(setup, "get_setup_status", side_effect=[None, True]),
        patch.object(setup.TenantService, "get_tenant_count", return_value=0),
        patch.object(setup, "extract_remote_ip", return_value="127.0.0.1"),
        patch.object(setup.RegisterService, "setup") as register,
    ):
        for _ in range(2):
            body, status = auto_setup.AutoInstallApi().post()
            assert status == 201
            assert body == {"result": "success"}
    register.assert_called_once_with(
        email="root@example.com", name="Root", password="Passw0rd1", ip_address="127.0.0.1", language=None
    )


def test_manual_setup_still_requires_init_validation() -> None:
    payload = setup.SetupRequestPayload(email="root@example.com", name="Root", password="Passw0rd1")
    with (
        patch.object(setup, "get_setup_status", return_value=None),
        patch.object(setup.TenantService, "get_tenant_count", return_value=0),
        patch.object(setup, "get_init_validate_status", return_value=False),
        pytest.raises(NotInitValidateError),
    ):
        setup.setup_system(payload)


def test_auto_login_requires_completed_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INIT_PASSWORD", raising=False)
    db = MagicMock()
    db.session.scalar.return_value = None
    monkeypatch.setattr(wraps, "db", db)
    with pytest.raises(NotSetupError):
        auto_setup.AutoLoginApi().post()


@pytest.mark.parametrize("fallback", [False, True])
def test_auto_login_issues_session_for_configured_account_or_first_owner(app: Flask, fallback: bool) -> None:
    with app.test_request_context("/auto-login", method="POST"), patch.object(auto_setup, "AccountService") as accounts:
        account = MagicMock()
        accounts.get_account_by_email_with_case_fallback.return_value = None if fallback else account
        accounts.get_first_owner_account.return_value = account
        accounts.login.return_value = TokenPair(access_token="access", refresh_token="refresh", csrf_token="csrf")
        response = auto_setup.AutoLoginApi().post()

    accounts.get_account_by_email_with_case_fallback.assert_called_once_with("Root@example.com")
    assert accounts.get_first_owner_account.called is fallback
    assert accounts.login.call_args.args == (account,)
    assert response.json == {"result": "success"}
    cookies = response.headers.getlist("Set-Cookie")
    for name in ("access_token", "refresh_token", "csrf_token"):
        assert any(f"{name}=" in cookie for cookie in cookies)


def test_auto_login_without_any_account_raises_not_found() -> None:
    with patch.object(auto_setup, "AccountService") as accounts:
        accounts.get_account_by_email_with_case_fallback.return_value = None
        accounts.get_first_owner_account.return_value = None
        with pytest.raises(AutoSetupAccountNotFoundError):
            auto_setup.AutoLoginApi().post()
        accounts.login.assert_not_called()
