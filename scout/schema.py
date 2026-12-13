import math
from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
)

Link = Annotated[str, AfterValidator(lambda value: str(HttpUrl(value)))]
Seniority = Literal["Any level", "Entry", "Junior", "Mid", "Senior", "Lead", "Director", "Executive"]
Workplace = Literal["Any type", "Remote", "Hybrid", "On-site"]
CURRENCY_CODES = {
    "INR",
    "USD",
    "GBP",
    "EUR",
    "CAD",
    "AUD",
    "SGD",
    "NZD",
    "KRW",
    "SAR",
    "BRL",
    "CHF",
    "PLN",
    "ZAR",
    "MXN",
    "JPY",
    "CNY",
    "SEK",
    "NOK",
    "DKK",
}


class Model(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Geography(Model):
    original: str
    name: str
    display_name: str
    country_code: str = ""
    country: str = ""
    region: str = ""
    region_code: str = ""
    kind: Literal["city", "region", "country", "continent", "worldwide", "locality", "unknown"]
    aliases: list[str] = []
    source: str = "GeoNames"
    geoname_id: str = ""
    remote_only: bool = False
    note: str = ""


class Request(Model):
    role: str = Field(max_length=120)
    location: str = Field(max_length=100)
    seniority: Seniority = "Any level"
    workplace: Workplace = "Any type"
    currency: str = Field(default="USD", pattern="^[A-Z]{3}$")
    review: bool = False
    mode: Literal["snapshot", "live"] = "snapshot"

    @field_validator("seniority", mode="before")
    @classmethod
    def normalize_seniority(cls, value):
        return {"Any": "Any level", "Entry Level": "Entry", "Mid-Level": "Mid"}.get(value, value)

    @field_validator("workplace", mode="before")
    @classmethod
    def normalize_workplace(cls, value):
        return "Any type" if value == "Any" else value

    @field_validator("currency")
    @classmethod
    def supported_currency(cls, value):
        if value not in CURRENCY_CODES:
            raise ValueError("Choose a supported currency.")
        return value


class Plan(Model):
    titles: list[str] = Field(min_length=1, max_length=5)
    location: str = Field(min_length=1, max_length=100)
    days: int = Field(ge=1, le=365)
    target: int = Field(ge=1, le=300)
    seniority: str = "Any level"
    workplace: str = "Any type"
    currency: str = "USD"
    start_date: str = ""
    end_date: str = ""
    resolved_location: Geography | None = None


class Posting(Model):
    url: Link | None = None
    source: str = ""
    source_id: str = ""
    title: str = Field(min_length=1)
    employer: str
    location: str
    published: str = ""
    workplace: str = ""
    description: str = ""
    skills: list[str] = []
    low: float | None = None
    high: float | None = None
    currency: str = ""
    period: str = ""

    @field_validator("low", "high", mode="before")
    @classmethod
    def valid_pay(cls, value):
        try:
            value = float(value)
            return value if math.isfinite(value) and value > 0 else None
        except (TypeError, ValueError):
            return None

    @field_validator("published", mode="before")
    @classmethod
    def valid_date(cls, value):
        try:
            return date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError:
            return ""


class Evidence(Model):
    url: Link | None = None
    source: str = ""
    source_id: str = ""
    title: str
    employer: str
    location: str
    published: str
    salary: str | None
    annual_midpoint: float | None
    skills: list[str]
    salary_currency: str = ""
    original_low: float | None = None
    original_high: float | None = None
    original_period: str = ""
    annual_base_midpoint: float | None = None
    location_match: str = "Exact requested area"


class Insight(Model):
    dimension: Literal["Demand", "Compensation", "Skills"]
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    postings: int
    evidence: list[Evidence] = []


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
    retrieved: int = 0
    unique: int = 0
    retries: int = 0
    limitations: list[str] = []
    resolved: Request | None = None
    resolved_location: Geography | None = None
    generated_at: str = ""
    geographic_expansions: list[str] = []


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
    pay_by_currency: dict[str, Pay] = {}
