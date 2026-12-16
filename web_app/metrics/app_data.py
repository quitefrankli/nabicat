from datetime import datetime
from typing import * # type: ignore
from pydantic import AliasChoices, BaseModel, Field


class DataPoint(BaseModel):
    date: datetime
    value: float
    # Empty means the metric's main subplot. "plot" is the field's former on-disk name.
    subplot: str = Field("", validation_alias=AliasChoices("subplot", "plot"))
    note: str = ""

class Metric(BaseModel):
    id: int
    name: str
    data: List[DataPoint]
    unit: str
    description: str = ""
    creation_date: datetime = datetime.now()
    last_modified: datetime = datetime.now()

    @property
    def subplot_names(self) -> List[str]:
        """Named subplots in order of first appearance in `data`."""
        return list(dict.fromkeys(point.subplot for point in self.data if point.subplot))

    def indexed_points_newest_first(self) -> List[Tuple[int, DataPoint]]:
        """Data points paired with their index in `data`, most recent first."""
        return sorted(enumerate(self.data), key=lambda item: item[1].date, reverse=True)


class Metrics(BaseModel):
    metrics: Dict[int, Metric] = {}
