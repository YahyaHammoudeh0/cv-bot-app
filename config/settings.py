"""Central configuration management using Pydantic Settings."""

from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List
from pathlib import Path
from dotenv import load_dotenv

# Force load .env file before settings are initialized
load_dotenv(override=True)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # OpenRouter API
    openrouter_api_key: str = Field(..., alias="OPENROUTER_API_KEY")
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1", alias="OPENROUTER_BASE_URL"
    )
    llm_model: str = Field(default="deepseek/deepseek-v3.2", alias="LLM_MODEL")

    # User Profile
    user_name: str = Field(..., alias="USER_NAME")
    user_email: str = Field(..., alias="USER_EMAIL")
    user_phone: str = Field(..., alias="USER_PHONE")
    user_linkedin: str = Field(default="", alias="USER_LINKEDIN")
    user_address: str = Field(default="", alias="USER_ADDRESS")
    requires_sponsorship: bool = Field(default=True, alias="REQUIRES_SPONSORSHIP")

    # Job Search
    target_roles: str = Field(
        default="Software Engineer,Backend Developer,Full Stack Developer",
        alias="TARGET_ROLES",
    )
    target_locations: str = Field(default="Remote,USA,Europe", alias="TARGET_LOCATIONS")
    daily_application_limit: int = Field(default=25, alias="DAILY_APPLICATION_LIMIT")

    # Bouncer Settings
    bouncer_conservative: bool = Field(default=True, alias="BOUNCER_CONSERVATIVE")
    bouncer_confidence_threshold: float = Field(
        default=0.7, alias="BOUNCER_CONFIDENCE_THRESHOLD"
    )

    # Rate Limiting
    min_delay_seconds: float = Field(default=2.0, alias="MIN_DELAY_SECONDS")
    max_delay_seconds: float = Field(default=8.0, alias="MAX_DELAY_SECONDS")

    # Browser Settings
    headless_mode: bool = Field(default=False, alias="HEADLESS_MODE")
    browser_profile_dir: str = Field(
        default="./data/browser_profile", alias="BROWSER_PROFILE_DIR"
    )

    # Database
    database_url: str = Field(
        default="sqlite:///database/cv_bot.db", alias="DATABASE_URL"
    )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    @property
    def target_roles_list(self) -> List[str]:
        """Get target roles as a list."""
        return [role.strip() for role in self.target_roles.split(",")]

    @property
    def target_locations_list(self) -> List[str]:
        """Get target locations as a list."""
        return [loc.strip() for loc in self.target_locations.split(",")]

    @property
    def applicant_data(self) -> dict:
        """Get applicant data for form filling."""
        return {
            "name": self.user_name,
            "email": self.user_email,
            "phone": self.user_phone,
            "linkedin": self.user_linkedin,
            "address": self.user_address,
            "requires_sponsorship": self.requires_sponsorship,
            "work_authorization": "Require sponsorship"
            if self.requires_sponsorship
            else "Authorized to work",
        }


# Global settings instance
settings = Settings()
