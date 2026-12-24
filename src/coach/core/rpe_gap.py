"""The one RPE gap the engine reads as effort well off the authored RPE: the session gate's slack,
a logged set's effort off, and a line too light or too heavy (docs/spec/week.md, "The session
gate"; docs/spec/prescription.md, "A line too light" and "A line too heavy")."""

# rn:deloads.11 gives the session gate's 1.5; reading it as "too light" or "too heavy" is opinion.
RPE_GAP = 1.5
