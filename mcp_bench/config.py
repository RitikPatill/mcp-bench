import os

from pydantic import BaseModel


class Config(BaseModel):
    anthropic_api_key: str
    log_level: str = "INFO"


def get_config() -> Config:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError("ANTHROPIC_API_KEY is not set")
    return Config(anthropic_api_key=api_key)
