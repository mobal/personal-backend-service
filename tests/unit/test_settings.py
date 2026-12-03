import pytest
from pydantic import ValidationError

from app.settings import Settings


class TestSettings:
    def test_production_settings_load_without_sftp(self, monkeypatch):
        monkeypatch.setenv("STAGE", "production")
        for name in ("SSH_HOST", "SSH_USERNAME", "SSH_ROOT_PATH", "SSH_KNOWN_HOSTS"):
            monkeypatch.delenv(name, raising=False)

        settings = Settings()

        assert settings.ssh_host is None
        assert settings.ssh_username is None
        assert settings.ssh_root_path is None

    @pytest.mark.parametrize("stage", ["prod", "Production"])
    @pytest.mark.parametrize("known_hosts", [None, "", "  "])
    def test_production_requires_ssh_known_hosts(
        self, monkeypatch: pytest.MonkeyPatch, stage: str, known_hosts: str | None
    ):
        monkeypatch.setenv("STAGE", stage)
        if known_hosts is None:
            monkeypatch.delenv("SSH_KNOWN_HOSTS", raising=False)
        else:
            monkeypatch.setenv("SSH_KNOWN_HOSTS", known_hosts)

        with pytest.raises(ValidationError, match="SSH_KNOWN_HOSTS"):
            Settings()

    def test_ssh_password_parameter_name_is_read_from_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("SSH_PASSWORD_SSM_PARAM_NAME", "/custom/ssh/password")

        assert Settings()._ssh_password_parameter_name == "/custom/ssh/password"

    def test_ssh_password_parameter_name_defaults_to_stage_and_app_name(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.delenv("SSH_PASSWORD_SSM_PARAM_NAME")
        settings = Settings()

        assert settings._ssh_password_parameter_name == (
            f"/{settings.stage}/{settings.app_name}/ssh/password"
        )

    def test_secrets_are_not_part_of_the_serialized_settings(self, settings: Settings):
        ssh_password = settings.ssh_password

        serialized = settings.model_dump()

        assert "ssh_password" not in serialized
        assert "aws_secret_access_key" not in serialized
        assert ssh_password not in repr(settings)

    def test_settings_do_not_require_static_aws_credentials(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.delenv("AWS_ACCESS_KEY_ID")
        monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")

        assert Settings().aws_region == "eu-central-1"

    def test_feed_settings_default_to_the_api_feed(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        for name in ("BLOG_URL", "BLOG_TITLE", "BLOG_DESCRIPTION"):
            monkeypatch.delenv(name, raising=False)
        settings = Settings()

        assert settings.blog_url is None
        assert settings.blog_title == "Personal Backend Service"
        assert settings.blog_description == "Published articles"

    def test_feed_settings_are_read_from_the_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("BLOG_URL", "https://blog.example.com/")
        monkeypatch.setenv("BLOG_TITLE", "My blog")
        monkeypatch.setenv("BLOG_DESCRIPTION", "Notes")
        settings = Settings()

        assert settings.blog_url == "https://blog.example.com/"
        assert settings.blog_title == "My blog"
        assert settings.blog_description == "Notes"

    def test_settings_do_not_require_a_default_timezone(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        # The application never read it; only Terraform and the docs still
        # carried it around.
        monkeypatch.delenv("DEFAULT_TIMEZONE", raising=False)

        assert Settings().app_name


@pytest.mark.parametrize("endpoint", ["COGNITO_ISSUER", "COGNITO_JWKS_URL"])
def test_identity_endpoints_require_https_outside_local_tests(monkeypatch, endpoint):
    monkeypatch.setenv("STAGE", "dev")
    monkeypatch.setenv(endpoint, "http://localhost:9229/pool")
    with pytest.raises(ValueError, match="Invalid Cognito"):
        Settings()
    monkeypatch.setenv("STAGE", "test")
    Settings()


@pytest.mark.parametrize(
    "endpoint", ["https://bad host/pool", " https://issuer.example.test/pool"]
)
def test_identity_endpoints_reject_whitespace(monkeypatch, endpoint):
    monkeypatch.setenv("COGNITO_ISSUER", endpoint)
    with pytest.raises(ValueError, match="Invalid Cognito"):
        Settings()


@pytest.mark.parametrize(
    "endpoint", ["https://127.0.0.1:9297", "https://localhost:10397"]
)
def test_unbound_sdk_tokens_are_limited_to_the_loopback_e2e_emulator(
    monkeypatch, endpoint
):
    issuer = f"{endpoint}/eu-central-1_fixture"
    monkeypatch.setenv("COGNITO_ISSUER", issuer)
    monkeypatch.setenv("COGNITO_JWKS_URL", f"{issuer}/.well-known/jwks.json")
    monkeypatch.setenv("STAGE", "dev")
    assert Settings().cognito_audience == Settings().jwt_audience

    monkeypatch.setenv("STAGE", "e2e")
    assert Settings().cognito_audience is None

    monkeypatch.setenv("COGNITO_JWKS_URL", "https://other.example.test/jwks.json")
    assert Settings().cognito_audience == Settings().jwt_audience
