"""Fencepost ML scoring trainer (shadow mode only; see docs/adr/0003-ml-scoring.md)."""

SYNTHETIC_WARNING = (
    "SYNTHETIC/LAB DATA: this model was trained on simulated traffic whose bots are the "
    "simulator's own hand-written profiles, labelled by the rules' own high-confidence "
    "outcomes. Its metrics prove the pipeline runs end to end; they say nothing about "
    "real-world detection quality. Shadow mode only."
)
WEAK_LABEL_WARNING = (
    "Weak labels derived from rule evidence: agreement with them measures how well the "
    "model reproduces the rules, not detection accuracy. Shadow mode only."
)
