"""Model inputs and labels computed from the warehouse, shared by learning and prediction."""

from baseball.features.labels import create_pitching_change_label

__all__ = ["create_pitching_change_label"]
