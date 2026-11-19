"""
What a model provider returns.

`predict()` never raises past the provider boundary. A provider that cannot
answer returns a Prediction with `available=False` and a reason; the service
then continues without the model and marks the scan PARTIAL.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


class ProviderStatus(str):
    OK = "OK"
    UNAVAILABLE = "UNAVAILABLE"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"


@dataclass
class Prediction:
    """
    Uniform return value for every model provider.

    `available=False` is a normal, expected outcome -- not an error. It is the
    value every provider returns while its artifact has not been registered,
    and the value the services are written to handle.
    """

    available: bool
    status: str = ProviderStatus.OK
    #: Class label -> probability. Empty when unavailable.
    probabilities: Dict[str, float] = field(default_factory=dict)
    #: Highest-probability label, or None.
    label: Optional[str] = None
    #: Probability of `label`, or None.
    confidence: Optional[float] = None
    #: Free-form extra output (embeddings, per-head scores, token counts).
    raw: Dict[str, Any] = field(default_factory=dict)
    #: Human-readable reason, always set when available=False.
    reason: Optional[str] = None
    latency_ms: float = 0.0
    model_name: str = "unknown"
    model_version: str = "0.0.0"

    @classmethod
    def unavailable(
        cls,
        model_name: str,
        model_version: str,
        reason: str,
        status: str = ProviderStatus.UNAVAILABLE,
        latency_ms: float = 0.0,
    ) -> "Prediction":
        return cls(
            available=False,
            status=status,
            reason=reason,
            model_name=model_name,
            model_version=model_version,
            latency_ms=latency_ms,
        )

    def to_model_run(self) -> Dict[str, Any]:
        """Shape accepted by `modelruns.record_model_run`."""
        return {
            "model_name": self.model_name,
            "model_version": self.model_version,
            "status": self.status,
            "latency_ms": round(self.latency_ms, 2),
            "raw_output": {
                "label": self.label,
                "confidence": self.confidence,
                "probabilities": self.probabilities,
                **({"raw": self.raw} if self.raw else {}),
            }
            if self.available
            else None,
            "error_message": self.reason,
        }
