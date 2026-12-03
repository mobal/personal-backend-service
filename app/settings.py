from functools import cached_property
from typing import Self
from urllib.parse import urlsplit

from aws_lambda_powertools.utilities import parameters
from dotenv import load_dotenv
from pydantic import Field, computed_field, model_validator
from pydantic_settings import BaseSettings

load_dotenv()


class Settings(BaseSettings):
    cognito_issuer: str
    cognito_jwks_url: str
    cognito_client_id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    cognito_resource_audience: str | None = None
    debug: bool = False
    app_name: str
    attachments_bucket_name: str
    aws_region: str = Field(alias="AWS_DEFAULT_REGION")
    blog_description: str = "Published articles"
    blog_title: str = "Personal Backend Service"
    blog_url: str | None = None
    ssh_host: str | None = None
    ssh_known_hosts: str | None = None
    ssh_password_ssm_param_name: str | None = None
    ssh_root_path: str | None = None
    ssh_username: str | None = None
    stage: str

    @model_validator(mode="after")
    def require_production_host_key(self) -> Self:
        if (
            self.ssh_host
            and self.stage.lower() in {"prod", "production"}
            and not (self.ssh_known_hosts or "").strip()
        ):
            raise ValueError("SSH_KNOWN_HOSTS is required in production")
        return self

    @model_validator(mode="after")
    def validate_identity_endpoints(self) -> Self:
        for value in (self.cognito_issuer, self.cognito_jwks_url):
            url = urlsplit(value)
            local_http = (
                self.stage in {"local", "test", "e2e"}
                and url.hostname in {"localhost", "127.0.0.1", "::1"}
                and url.scheme == "http"
            )
            if (
                any(char.isspace() for char in value)
                or not url.hostname
                or url.username is not None
                or url.password is not None
                or url.fragment
                or url.query
                or (url.scheme != "https" and not local_http)
            ):
                raise ValueError("Invalid Cognito identity endpoint")
            _ = url.port  # Validate the configured port during startup.
        return self

    @property
    def cognito_audience(self) -> str | None:
        if (
            self.cognito_resource_audience is None
            and self.stage == "e2e"
            and urlsplit(self.cognito_issuer).hostname
            in {"localhost", "127.0.0.1", "::1"}
            and self.cognito_jwks_url == f"{self.cognito_issuer}/.well-known/jwks.json"
        ):
            # shortcut: local SDK tokens lack aud, remove once the emulator supports resource binding.
            return None
        return self.cognito_resource_audience or self.jwt_audience

    @computed_field
    @cached_property
    def jwt_audience(self) -> str:
        return f"https://{self.stage}-{self.app_name}"

    @property
    def _ssh_password_parameter_name(self) -> str:
        return self.ssh_password_ssm_param_name or (
            f"/{self.stage}/{self.app_name}/ssh/password"
        )

    @property
    def ssh_password(self) -> str:
        return parameters.get_parameter(
            self._ssh_password_parameter_name, decrypt=True, max_age=60
        )
