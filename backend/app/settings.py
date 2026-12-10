from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .validation import RosterText


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=('../.env', '.env'), extra='ignore')

    database_url: str
    public_origin: str
    teacher_username: RosterText = 'teacher'
    teacher_password_hash: SecretStr
    app_secret: SecretStr
    auto_create_demo_student: bool = False

    @field_validator('app_secret')
    @classmethod
    def secret_length(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode()) < 32:
            raise ValueError('APP_SECRET должен содержать не менее 32 байт')
        return value
