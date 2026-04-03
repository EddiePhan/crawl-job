from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional


@dataclass
class Job:
    """Represents a job listing from any platform."""
    title: str
    company: str
    location: str
    platform: str
    url: str
    salary: Optional[str] = None
    description: Optional[str] = None
    requirements: Optional[str] = None
    benefits: Optional[str] = None
    job_type: Optional[str] = None
    experience: Optional[str] = None
    posted_date: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    crawled_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        return asdict(self)
