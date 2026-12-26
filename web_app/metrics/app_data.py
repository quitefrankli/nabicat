from datetime import datetime
from typing import * # type: ignore
from pydantic import AliasChoices, BaseModel, Field, model_validator


class MetricInputError(ValueError):
    """A user's metric change was rejected; `reason` is a stable code for logging."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


class DataPoint(BaseModel):
    date: datetime
    value: float
    # Empty means the metric's main line. "plot" is the field's former on-disk name.
    subplot: str = Field("", validation_alias=AliasChoices("subplot", "plot"))
    note: str = ""

    @property
    def display_value(self) -> str:
        return f"{self.value:.10g}"

class Metric(BaseModel):
    id: int
    name: str
    data: List[DataPoint]
    unit: str
    description: str = ""
    creation_date: datetime = datetime.now()
    last_modified: datetime = datetime.now()
    subplots: List[str] = []

    @model_validator(mode='after')
    def _include_logged_subplots(self) -> 'Metric':
        """Subplots logged before they were defined on the metric become defined ones."""
        for point in self.data:
            if point.subplot and point.subplot not in self.subplots:
                self.subplots.append(point.subplot)
        return self

    @property
    def has_main_points(self) -> bool:
        return any(not point.subplot for point in self.data)

    def series(self) -> Dict[str, List[DataPoint]]:
        """Data points oldest first for each line that has any; the main line's key is empty."""
        ordered = sorted(self.data, key=lambda point: point.date)
        lines = {name: [point for point in ordered if point.subplot == name] for name in ["", *self.subplots]}
        return {name: points for name, points in lines.items() if points}

    @property
    def latest_date(self) -> Optional[datetime]:
        return max((point.date for point in self.data), default=None)

    def indexed_points_newest_first(self) -> List[Tuple[int, DataPoint]]:
        """Data points paired with their index in `data`, most recent first."""
        return sorted(enumerate(self.data), key=lambda item: item[1].date, reverse=True)

    def update_subplots(self, rows: List[Tuple[str, str]], deleted: Set[str], max_name_length: int) -> None:
        """Apply the edit form's subplot rows: (original name, new name) pairs in display
        order, with an empty original for an added subplot. Deleting a subplot deletes
        its data points."""
        if {original for original, _ in rows if original} != set(self.subplots):
            raise MetricInputError("stale_subplots", "Subplots changed; please try again")

        subplots: List[str] = []
        renames: Dict[str, str] = {}
        for original, name in rows:
            if original in deleted or not (original or name):
                continue
            if not name or len(name) > max_name_length:
                raise MetricInputError("invalid_subplot_name", "Subplot names must be 1 to "
                                       f"{max_name_length} characters")
            subplots.append(name)
            if original:
                renames[original] = name
        if len(set(subplots)) != len(subplots):
            raise MetricInputError("duplicate_subplot_name", "Subplot names must be unique")

        self.data = [point for point in self.data if point.subplot not in deleted]
        for point in self.data:
            point.subplot = renames.get(point.subplot, point.subplot)
        self.subplots = subplots


class Metrics(BaseModel):
    metrics: Dict[int, Metric] = {}
