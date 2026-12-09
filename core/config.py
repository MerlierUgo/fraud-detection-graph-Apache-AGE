"""Settings loaded from environment variables / `.env` (see `.env.example`)."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Role(StrEnum):
    """Database roles. Each layer connects with the least-privileged role it needs."""

    ADMIN = "admin"  # DDL bootstrap, back-test against `truth`
    PIPELINE = "pipeline"  # all pipeline jobs; cannot read `truth`
    DATAGEN = "datagen"  # synthetic generator; writes stg / truth / ext


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    pg_host: str = "localhost"
    pg_port: int = 5433
    pg_db: str = "fraud"

    postgres_user: str = "fraud_admin"
    postgres_password: SecretStr = SecretStr("change-me-admin")
    pipeline_user: str = "fraud_pipeline"
    pipeline_password: SecretStr = SecretStr("change-me-pipeline")
    datagen_user: str = "fraud_datagen"
    datagen_password: SecretStr = SecretStr("change-me-datagen")

    graph_name: str = "fraud_graph"

    def credentials(self, role: Role) -> tuple[str, str]:
        match role:
            case Role.ADMIN:
                return self.postgres_user, self.postgres_password.get_secret_value()
            case Role.PIPELINE:
                return self.pipeline_user, self.pipeline_password.get_secret_value()
            case Role.DATAGEN:
                return self.datagen_user, self.datagen_password.get_secret_value()

    def conninfo(self, role: Role) -> dict[str, str | int]:
        user, password = self.credentials(role)
        return {
            "host": self.pg_host,
            "port": self.pg_port,
            "dbname": self.pg_db,
            "user": user,
            "password": password,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
