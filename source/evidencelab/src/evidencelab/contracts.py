"""Machine contract for the shared experiment-evidence/v1 semantics."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Artifact(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    role: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sha256: str | None = Field(pattern=r'^[0-9a-f]{64}$')
    locator_kind: Literal['json_pointer', 'line/frame', 'line', 'frame']
    format: str | None = None
    size_bytes: int | None = Field(default=None, ge=0)


class Integrity(BaseModel):
    model_config = ConfigDict(extra='allow', strict=True)
    state: Literal['complete', 'partial', 'unknown']
    missing: list[str]
    dropped_samples: int | None = Field(ge=0)


class Execution(BaseModel):
    model_config = ConfigDict(extra='allow', strict=True)
    outcome: Literal['succeeded', 'failed', 'cancelled', 'timed_out', 'blocked',
                     'interrupted', 'unknown']
    exit_code: int | None
    error_code: str | None


class Manifest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    schema_version: Literal['experiment-evidence/v1']
    record_kind: Literal['synthetic_example', 'historical_adaptation', 'production']
    project_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    experiment_id: str = Field(min_length=1)
    parent_run_id: str | None
    source: dict
    environment: dict
    inputs: dict
    timing: dict
    execution: Execution
    artifacts: list[Artifact] = Field(min_length=1, max_length=128)
    integrity: Integrity
    metrics: list[dict]
    lifecycle: dict
    adapter: dict | None = None

    @model_validator(mode='after')
    def unique_artifacts(self):
        paths = [a.path.casefold().replace('\\', '/') for a in self.artifacts]
        if len(paths) != len(set(paths)):
            raise ValueError('duplicate_artifact')
        return self
