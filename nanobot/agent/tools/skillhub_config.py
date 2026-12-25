from pydantic import Field

from nanobot.config_base import Base


class SkillHubConfig(Base):
    """The organization's own SkillHub server; empty means none."""

    url: str = ""
    token: str = Field(default="", repr=False)
