"""A processing job, over REST and `/ws/jobs`."""

from typing import List, Literal, Optional

from app.schemas.base import ApiModel

JobStatusName = Literal[
    "pending", "downloading", "processing", "completed", "failed", "cancelled"
]
JobStepName = Literal["download", "separate", "align"]


class JobData(ApiModel):
    """A job as clients see it (`Job.to_dict`)."""

    id: str
    song_id: Optional[str] = None
    status: JobStatusName
    step: Optional[JobStepName] = None
    """The pipeline step it's on, or waits for while pending."""
    progress: int = 0
    """0-100."""
    status_message: Optional[str] = None
    title: Optional[str] = None
    artist: Optional[str] = None
    owner_tag: Optional[str] = None
    """Opaque tag of the session that added it; never the join code."""
    filename: Optional[str] = None
    """Null in `job_created`, which goes out before the job has a file."""
    task_id: Optional[str] = None
    engine_type: Optional[str] = None
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    error: Optional[str] = None


class JobDetails(JobData):
    expected_completion: Optional[str] = None
    """An estimate, while processing."""


class JobListResponse(ApiModel):
    jobs: List[JobData]


class JobQueuedResponse(ApiModel):
    """A processing job was queued."""

    jobId: str
    status: Literal["pending"]


class ReprocessResponse(JobQueuedResponse):
    message: str
