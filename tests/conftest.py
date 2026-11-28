import os

from hypothesis import HealthCheck, settings

# Reproduzierbar in CI (derandomize), gründlicher lokal mit HYPOTHESIS_PROFILE=deep
settings.register_profile(
    "ci", max_examples=200, derandomize=True, deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("deep", max_examples=5000, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
