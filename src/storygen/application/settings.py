from pathlib import Path
from typing import Literal

from pydantic import Field

from .. import paths
from ..domain import DomainModel


class AppSettings(DomainModel):
    data_dir: Path=Field(default_factory=lambda:paths.resolved("data"))
    env_file: Path=Field(default_factory=lambda:paths.resolved(".env"))
    host: Literal["127.0.0.1","localhost","::1"]="127.0.0.1"
    port: int=Field(default=8760,ge=1,le=65535)
