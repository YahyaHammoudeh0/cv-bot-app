"""Human-like delay utilities for anti-bot detection."""

import random
import asyncio
from typing import Tuple, Optional


class HumanDelay:
    """Implement human-like delays between actions."""

    def __init__(
        self,
        min_delay: float = 2.0,
        max_delay: float = 8.0,
        typing_speed: Tuple[float, float] = (0.05, 0.15),
    ):
        """
        Initialize delay manager.

        Args:
            min_delay: Minimum delay between actions (seconds)
            max_delay: Maximum delay between actions (seconds)
            typing_speed: (min, max) delay per character when typing
        """
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.typing_speed = typing_speed

    async def random_delay(self, multiplier: float = 1.0) -> float:
        """
        Wait a random human-like duration.

        Args:
            multiplier: Scale the delay (e.g., 2.0 for double)

        Returns:
            Actual delay in seconds
        """
        base_delay = random.uniform(self.min_delay, self.max_delay)
        # Add slight gaussian noise for more natural variation
        noise = random.gauss(0, base_delay * 0.1)
        delay = max(self.min_delay, (base_delay + noise) * multiplier)

        await asyncio.sleep(delay)
        return delay

    async def short_delay(self) -> float:
        """Quick delay for minor actions (clicking, scrolling)."""
        delay = random.uniform(0.3, 1.5)
        await asyncio.sleep(delay)
        return delay

    async def medium_delay(self) -> float:
        """Medium delay for page transitions."""
        delay = random.uniform(1.5, 4.0)
        await asyncio.sleep(delay)
        return delay

    async def long_delay(self) -> float:
        """Longer delay for reading/thinking actions."""
        delay = random.uniform(4.0, 10.0)
        await asyncio.sleep(delay)
        return delay

    async def typing_delay(self, text: str) -> float:
        """
        Simulate human typing speed.

        Args:
            text: Text being "typed"

        Returns:
            Total delay in seconds
        """
        total_delay = 0
        for char in text:
            delay = random.uniform(*self.typing_speed)
            # Longer pauses for punctuation
            if char in ".,!?;:":
                delay += random.uniform(0.1, 0.3)
            # Occasional longer pause (thinking)
            if random.random() < 0.05:
                delay += random.uniform(0.3, 0.8)
            total_delay += delay
            await asyncio.sleep(delay)
        return total_delay

    async def reading_delay(self, content_length: int) -> float:
        """
        Simulate reading time based on content length.

        Args:
            content_length: Length of content in characters

        Returns:
            Delay in seconds
        """
        # Average reading speed: 200-300 words per minute
        # Assuming ~5 chars per word
        words = content_length / 5
        words_per_second = random.uniform(3, 5)
        delay = words / words_per_second
        # Cap at reasonable max
        delay = min(delay, 30)
        await asyncio.sleep(delay)
        return delay

    async def maybe_break(self, probability: float = 0.1) -> Optional[float]:
        """
        Occasionally take a longer break.

        Args:
            probability: Chance of taking a break (0-1)

        Returns:
            Break duration if taken, None otherwise
        """
        if random.random() < probability:
            break_duration = random.uniform(30, 120)  # 30s to 2min
            await asyncio.sleep(break_duration)
            return break_duration
        return None

    def sync_random_delay(self, multiplier: float = 1.0) -> float:
        """Synchronous version of random_delay."""
        import time

        base_delay = random.uniform(self.min_delay, self.max_delay)
        noise = random.gauss(0, base_delay * 0.1)
        delay = max(self.min_delay, (base_delay + noise) * multiplier)
        time.sleep(delay)
        return delay


def create_human_delay() -> HumanDelay:
    """Create HumanDelay from settings."""
    from config.settings import settings

    return HumanDelay(
        min_delay=settings.min_delay_seconds,
        max_delay=settings.max_delay_seconds,
    )
