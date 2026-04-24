from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = Field(
        default="postgresql+psycopg://scamscope:scamscope@db:5432/scamscope",
        alias="DATABASE_URL",
    )
    meili_url: str = Field(default="http://meilisearch:7700", alias="MEILI_URL")
    meili_master_key: str | None = Field(default=None, alias="MEILI_MASTER_KEY")
    settings_master_key: str | None = Field(default=None, alias="SETTINGS_MASTER_KEY")
    ui_origins: str | None = Field(default=None, alias="UI_ORIGINS")
    admin_api_token: str | None = Field(default=None, alias="ADMIN_API_TOKEN")
    internal_api_token: str | None = Field(default=None, alias="INTERNAL_API_TOKEN")
    skip_db_init: bool = Field(default=False, alias="SKIP_DB_INIT")

    model_config = SettingsConfigDict(
        env_prefix="",
        case_sensitive=False,
        protected_namespaces=("model_",),
    )


settings = Settings()
