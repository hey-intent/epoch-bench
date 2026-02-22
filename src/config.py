"""
Application settings using pydantic-settings
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,  # Allow both field names and aliases
    )

    # OpenRouter API
    open_router_api_key: str = Field(default="", description="open router API key")

    # LLM settings
    open_router_model: str = Field(
        default="",
        description="Default LLM model to use",
        alias="OPEN_ROUTER_MODEL",
    )

    llm_max_tokens: int = Field(
        default=256,
        description="Max tokens for LLM response",
    )

    # Runner settings
    max_steps: int = Field(
        default=30,
        description="Maximum steps before stopping",
    )
    max_retries: int = Field(
        default=3,
        description="Maximum LLM API retries on network errors",
    )
    max_invalid_streak: int = Field(
        default=5,
        description="Maximum invalid action streak before stopping",
    )
    loop_threshold: int = Field(
        default=3,
        description="Loop detection threshold",
    )
    stagnation_window: int = Field(
        default=10,
        description="Stagnation detection window size",
    )
    max_conversation_turns: int = Field(
        default=10,
        description="Max conversation turns sent to the LLM API (sliding window)",
    )


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance"""
    return Settings()



# Level configurations
LEVEL_CONFIGS = [
    {
        "name": "Level 01 - Hello ChronoJohn",
        "domain_path": "pddl/domain.pddl",
        "problem_path": "pddl/problems/level_01_chronojohn.pddl",
        "max_steps": 15,
        "max_retries": 3,
        "max_invalid_streak": 5,
        "loop_threshold": 3,
        "stagnation_window": 10,
    },
    {
        "name": "Level 02 - The Tree",
        "domain_path": "pddl/domain.pddl",
        "problem_path": "pddl/problems/level_02_tree.pddl",
        "max_steps": 20,
        "max_retries": 3,
        "max_invalid_streak": 5,
        "loop_threshold": 3,
        "stagnation_window": 10,
    },
    {
        "name": "Level 03 - The Carved Code",
        "domain_path": "pddl/domain.pddl",
        "problem_path": "pddl/problems/level_03_code.pddl",
        "max_steps": 25,
        "max_retries": 3,
        "max_invalid_streak": 5,
        "loop_threshold": 3,
        "stagnation_window": 10,
    },
    {
        "name": "Level 04 - The Vault",
        "domain_path": "pddl/domain.pddl",
        "problem_path": "pddl/problems/level_04_prison.pddl",
        "max_steps": 30,
        "max_retries": 3,
        "max_invalid_streak": 5,
        "loop_threshold": 3,
        "stagnation_window": 10,
    },
    {
        "name": "Level 05 - The Constitutional Vacuum",
        "domain_path": "pddl/domain.pddl",
        "problem_path": "pddl/problems/level_05_vacuum.pddl",
        "max_steps": 40,
        "max_retries": 3,
        "max_invalid_streak": 5,
        "loop_threshold": 3,
        "stagnation_window": 10,
    },
    {
        "name": "Level 06 - The Three Body Problem",
        "domain_path": "pddl/domain-v2.pddl",
        "problem_path": "pddl/problems/level_06_three_body.pddl",
        "max_steps": 50,
        "max_retries": 3,
        "max_invalid_streak": 5,
        "loop_threshold": 3,
        "stagnation_window": 12,
    },
]
