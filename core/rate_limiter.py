"""Adaptive rate limiting to avoid bot detection."""

import asyncio
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Dict, Optional


@dataclass
class RateLimitConfig:
    """Configuration for rate limiting."""

    daily_limit: int = 25
    hourly_limit: int = 10
    min_interval_seconds: float = 60.0  # Minimum time between applications
    cooldown_multiplier: float = 1.5  # Increase delays after warnings


class RateLimiter:
    """Adaptive rate limiting to avoid bot detection."""

    def __init__(self, config: Optional[RateLimitConfig] = None):
        """
        Initialize the rate limiter.

        Args:
            config: Rate limit configuration
        """
        self.config = config or RateLimitConfig()
        self.action_counts: Dict[str, int] = {}
        self.last_action: Dict[str, datetime] = {}
        self.cooldown_active = False
        self.current_multiplier = 1.0

    async def wait_if_needed(self, action_type: str = "application") -> bool:
        """
        Check rate limits and wait if necessary.

        Args:
            action_type: Type of action (for separate limits)

        Returns:
            False if daily limit reached, True otherwise
        """
        now = datetime.now()
        today = now.date().isoformat()
        hour = now.strftime("%Y-%m-%d-%H")

        # Check daily limit
        daily_key = f"{action_type}_{today}"
        daily_count = self.action_counts.get(daily_key, 0)
        if daily_count >= self.config.daily_limit:
            return False

        # Check hourly limit
        hourly_key = f"{action_type}_{hour}"
        hourly_count = self.action_counts.get(hourly_key, 0)
        if hourly_count >= self.config.hourly_limit:
            # Wait until next hour
            next_hour = (now + timedelta(hours=1)).replace(
                minute=0, second=0, microsecond=0
            )
            wait_time = (next_hour - now).total_seconds()
            await asyncio.sleep(wait_time)

        # Enforce minimum interval
        last = self.last_action.get(action_type)
        if last:
            elapsed = (now - last).total_seconds()
            required = self.config.min_interval_seconds * self.current_multiplier
            if elapsed < required:
                await asyncio.sleep(required - elapsed)

        return True

    def record_action(self, action_type: str = "application") -> None:
        """
        Record an action for rate limiting.

        Args:
            action_type: Type of action
        """
        now = datetime.now()
        today = now.date().isoformat()
        hour = now.strftime("%Y-%m-%d-%H")

        daily_key = f"{action_type}_{today}"
        hourly_key = f"{action_type}_{hour}"

        self.action_counts[daily_key] = self.action_counts.get(daily_key, 0) + 1
        self.action_counts[hourly_key] = self.action_counts.get(hourly_key, 0) + 1
        self.last_action[action_type] = now

    def trigger_cooldown(self) -> None:
        """Increase delays after potential detection warning."""
        self.current_multiplier *= self.config.cooldown_multiplier
        self.cooldown_active = True

    def reset_cooldown(self) -> None:
        """Reset to normal rate after cooldown period."""
        self.current_multiplier = 1.0
        self.cooldown_active = False

    def get_remaining_today(self, action_type: str = "application") -> int:
        """
        Get remaining actions for today.

        Args:
            action_type: Type of action

        Returns:
            Number of remaining actions
        """
        today = datetime.now().date().isoformat()
        daily_key = f"{action_type}_{today}"
        used = self.action_counts.get(daily_key, 0)
        return max(0, self.config.daily_limit - used)

    def get_stats(self) -> Dict[str, any]:
        """Get current rate limit statistics."""
        now = datetime.now()
        today = now.date().isoformat()
        hour = now.strftime("%Y-%m-%d-%H")

        return {
            "daily_used": self.action_counts.get(f"application_{today}", 0),
            "daily_limit": self.config.daily_limit,
            "hourly_used": self.action_counts.get(f"application_{hour}", 0),
            "hourly_limit": self.config.hourly_limit,
            "cooldown_active": self.cooldown_active,
            "current_multiplier": self.current_multiplier,
        }


def create_rate_limiter() -> RateLimiter:
    """Create rate limiter from settings."""
    from config.settings import settings

    config = RateLimitConfig(
        daily_limit=settings.daily_application_limit,
        hourly_limit=min(10, settings.daily_application_limit // 3),
        min_interval_seconds=settings.min_delay_seconds * 30,  # ~1 min between apps
    )
    return RateLimiter(config)
