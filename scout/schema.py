from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl

Link = Annotated[str, AfterValidator(lambda value: str(HttpUrl(value)))]


class Model(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Request(Model):
    role: str = Field(max_length=120)
    location: str = Field(max_length=100)
    seniority: Literal["Any level", "Entry", "Mid", "Senior", "Lead"] = "Any level"
    workplace: Literal["Any type", "Remote", "Hybrid", "On-site"] = "Any type"
    currency: str = Field(default="USD", pattern="^[A-Z]{3}$")
    review: bool = False
    mode: Literal["snapshot", "live"] = "snapshot"


class Plan(Model):
    titles: list[str] = Field(min_length=1, max_length=5)
    location: str = Field(min_length=1, max_length=100)
    days: int = Field(ge=1, le=365)
    target: int = Field(ge=1, le=300)


class Posting(Model):
    url: Link
    title: str = Field(min_length=1)
    employer: str
    location: str
    published: str
    workplace: str = ""
    description: str = ""
    skills: list[str] = []
    low: float | None = None
    high: float | None = None
    currency: str = ""
    period: str = ""


class Evidence(Model):
    url: Link
    title: str
    employer: str
    location: str
    published: str
    salary: str | None
    annual_midpoint: float | None
    skills: list[str]


class Insight(Model):
    dimension: Literal["Demand", "Compensation", "Skills"]
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    postings: int


class Pay(Model):
    currency: str
    period: Literal["year"] = "year"
    disclosed: int
    disclosure_pct: float | None
    comparable: int
    p25: int | None
    median: int | None
    p75: int | None


class Recommendations(Model):
    title: str
    salary_band: str | None
    skills: list[str]


class Outlook(Model):
    rating: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str


class RunNotes(Model):
    original: Request
    questions: list[dict[str, str]]
    plan: Plan
    searches: list[dict]
    source: str
    as_of: str
    analysed: int
    assumptions: list[str]


class Brief(Model):
    role: str
    location: str
    summary: str
    insights: list[Insight]
    employers: dict[str, int]
    posted_last_7_days: int
    pay: Pay
    skills: dict[str, int]
    recommendations: Recommendations
    outlook: Outlook
    run_notes: RunNotes
    evidence: list[Evidence]
