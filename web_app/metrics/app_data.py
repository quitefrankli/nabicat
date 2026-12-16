from datetime import datetime
from typing import * # type: ignore
from pydantic import BaseModel


class DataPoint(BaseModel):
    date: datetime
    value: float
    plot: str = ""  # empty means the metric's default plot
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
    def plot_names(self) -> List[str]:
        """Named plots in order of first appearance in `data`."""
        return list(dict.fromkeys(point.plot for point in self.data if point.plot))


class Metrics(BaseModel):
    metrics: Dict[int, Metric] = {}
