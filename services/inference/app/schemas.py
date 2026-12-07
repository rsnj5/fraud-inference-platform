from pydantic import BaseModel, ConfigDict, Field



class Transaction(BaseModel):
    transaction_id: str
    time: float = Field(ge=0, description="Seconds since first transaction")
    amount: float = Field(ge=0)
    v: list[float] = Field(min_length=28, max_length=28, description="PCA features V1..V28")


class Prediction(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    transaction_id: str
    fraud_probability: float
    is_fraud: bool
    threshold: float
    model_version: str
    model_version: str
    cached: bool = False