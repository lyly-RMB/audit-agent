"""Probe: crashes on purpose (L-FUNC-13)."""


def evaluate(inputs, outputs, references, context):
    raise RuntimeError("probe plugin exploded on purpose")
