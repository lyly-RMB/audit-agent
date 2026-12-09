"""Dual validation: official semantic contracts + JSON Schema."""

from core import schema
from core.official import contracts


def input_task_errors(task) -> list:
    errors = contracts.input_errors(task)
    if not errors:
        errors += schema.validate("input", task)
    return errors


def prediction_errors(row, task, expected_artifact_version=None) -> list:
    errors = contracts.prediction_errors(row, task, expected_artifact_version)
    if not errors:
        errors += schema.validate("output", row)
    return errors


def annotation_errors(row, target, task) -> list:
    errors = contracts.annotation_errors(row, target, task)
    if not errors:
        errors += schema.validate("annotation", row)
    return errors


def annotation_target_errors(target) -> list:
    return schema.validate("annotation_task", target)


def feedback_errors(packet) -> list:
    errors = schema.validate("feedback", packet)
    if isinstance(packet, dict) and not isinstance(packet.get("items"), list):
        errors.append("<root>: items must be an array")
    return errors
