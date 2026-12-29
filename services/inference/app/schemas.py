from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

MAX_AMOUNT = 1_000_000

# A real number: JSON ints are fine, but no numeric strings, booleans, NaN or Infinity.
Finite = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class Transaction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: str = Field(min_length=1, max_length=64)
    time: Finite = Field(ge=0, description="Seconds since first transaction")
    amount: Finite = Field(ge=0, le=MAX_AMOUNT)
    v: list[Finite] = Field(min_length=28, max_length=28, description="PCA features V1..V28")


class Prediction(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    transaction_id: str
    fraud_probability: float
    is_fraud: bool
    threshold: float
    review_threshold: float
    model_version: str
    cached: bool = False