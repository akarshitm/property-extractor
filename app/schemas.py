from typing import Optional
from pydantic import BaseModel, model_validator


class PropertyDoc(BaseModel):
    """What the LLM must return for every brochure.
    The schema sent to the model is kept plain (the Gemini SDK rejects some JSON-schema
    keywords); business rules are enforced in the validator below."""
    address: str
    suburb: str
    developer: Optional[str] = None
    price_aud: int
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    completion_date: Optional[str] = None      # ISO date text, e.g. 2027-03-31
    cashback_aud: Optional[int] = None
    confidence: float
    source_quote: str                          # text the model used, for human checking

    @model_validator(mode="after")
    def business_rules(self):
        if self.price_aud <= 0:
            raise ValueError("price_aud must be greater than 0")
        for name in ("bedrooms", "bathrooms"):
            v = getattr(self, name)
            if v is not None and not 0 <= v <= 10:
                raise ValueError(f"{name} must be between 0 and 10")
        if self.cashback_aud is not None and not 0 <= self.cashback_aud <= self.price_aud:
            raise ValueError("cashback_aud must be between 0 and price_aud")
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        return self
