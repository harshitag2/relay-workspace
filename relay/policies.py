"""Versioned business policy, separate from extraction and prioritisation."""
from pydantic import BaseModel, ConfigDict, Field, model_validator

SERVICE_NAMES = {"Ecommerce", "Automation", "Website", "AI assistant", "SEO"}
DEFAULT_POLICY = {
    "name": "Agency qualification", "revision": 1,
    "weights": {"service": 30, "budget": 30, "contact": 20, "timeline": 20},
    "below_budget_points": 10, "high_threshold": 80, "medium_threshold": 50,
    "minimums": {"Ecommerce": 40000, "Automation": 25000, "Website": 20000, "AI assistant": 30000, "SEO": 15000},
}


class PolicySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    weights: dict[str, int]
    below_budget_points: int = Field(ge=0, le=100)
    high_threshold: int = Field(ge=1, le=100)
    medium_threshold: int = Field(ge=0, le=99)
    minimums: dict[str, int]

    @model_validator(mode="after")
    def coherent(self):
        if set(self.weights) != {"service", "budget", "contact", "timeline"}:
            raise ValueError("Provide service, budget, contact, and timeline weights.")
        if any(n < 0 or n > 100 for n in self.weights.values()) or sum(self.weights.values()) != 100:
            raise ValueError("Non-negative scoring weights must sum to 100.")
        if self.below_budget_points > self.weights["budget"]:
            raise ValueError("Below-minimum points cannot exceed the full budget weight.")
        if self.medium_threshold >= self.high_threshold:
            raise ValueError("Medium threshold must be lower than High.")
        if set(self.minimums) != SERVICE_NAMES or any(n < 1 or n > 100000000 for n in self.minimums.values()):
            raise ValueError("Provide a positive INR minimum for all five services.")
        if not self.name.strip():
            raise ValueError("Policy name cannot be blank.")
        return self


def rule_version(policy):
    return "agency-v1" if policy.get("revision", 1) == 1 else f"policy-v{policy['revision']}"
