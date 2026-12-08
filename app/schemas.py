from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import re

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class JobInput(StrictModel):
    title: str = Field(min_length=3, max_length=180)
    text: str = Field(min_length=40, max_length=12000)
    platform: Literal['Other', 'Upwork', 'Freelancer', 'Direct'] = 'Other'

class Analysis(StrictModel):
    core_problem: str = Field(min_length=10, max_length=500)
    client_intent: str = Field(min_length=10, max_length=500)
    key_requirements: list[str] = Field(min_length=1, max_length=10)
    budget_signals: list[str] = Field(min_length=1, max_length=5)
    category: str = Field(min_length=2, max_length=80)
    evidence: list[str] = Field(min_length=1, max_length=5)

    @field_validator('key_requirements', 'budget_signals', 'evidence')
    @classmethod
    def bounded_items(cls, values):
        if any(not v.strip() or len(v) > 500 for v in values):
            raise ValueError('Items must be nonempty and at most 500 characters.')
        return values

class Customization(StrictModel):
    tone: Literal['direct', 'warm', 'consultative'] = 'direct'
    niche: str = Field(min_length=2, max_length=80)
    service: str = Field(min_length=2, max_length=80)

class ProposalText(StrictModel):
    hook: str = Field(min_length=10, max_length=400)
    solution: str = Field(min_length=20, max_length=1000)
    cta: str = Field(min_length=5, max_length=180)

    @model_validator(mode='after')
    def structure(self):
        fields = [self.hook, self.solution, self.cta]
        text = ' '.join(fields)
        words = len(text.split())
        if not 35 <= words <= 150:
            raise ValueError('Proposal must contain 35–150 words.')
        if any('\n' in v or '\r' in v for v in fields):
            raise ValueError('Each section must be one paragraph.')
        if len(self.hook.split()) > 45 or len(self.solution.split()) > 95 or len(self.cta.split()) > 20:
            raise ValueError('Sections exceed hook/solution/CTA word limits (45/95/20).')
        if not self.cta.endswith('?') or self.cta.count('?') != 1 or '?' in self.hook + self.solution:
            raise ValueError('End with exactly one CTA question.')
        if re.search(r'\b(dear (sir|madam|hiring)|i am (excited|thrilled)|perfect fit|extensive experience|leverage my expertise|guaranteed results)\b', text, re.I):
            raise ValueError('Generic or unsupported promotional language detected.')
        if re.search(r"\b(i have|i've|we have|we've)\b.{0,60}\b(years|built|delivered|helped|worked|clients)\b", text, re.I):
            raise ValueError('Remove unverifiable credentials or past-work claims.')
        return self

class Outcome(StrictModel):
    status: Literal['draft', 'sent', 'responded', 'won']

class PatternInput(StrictModel):
    name: str = Field(min_length=3, max_length=100)
    niche: str = Field(min_length=2, max_length=80)
    service: str = Field(min_length=2, max_length=80)
    template: str = Field(min_length=30, max_length=1500)
    confirmed_winner: Literal[True]
    proposal_id: int | None = None

    @field_validator('template')
    @classmethod
    def check_template(cls, value):
        variables = re.findall(r'\{([^{}]+)\}', value)
        if not variables or set(variables) - {'problem', 'outcome', 'question', 'requirement'}:
            raise ValueError('Use only {problem}, {outcome}, {question}, {requirement} variables; at least one is required.')
        if value.count('{') != len(variables) or value.count('}') != len(variables):
            raise ValueError('Unbalanced template variables.')
        return value

class Login(StrictModel):
    key: str = Field(min_length=1, max_length=512)
