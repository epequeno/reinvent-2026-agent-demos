"""Literal assertion checks over the final answer.

Local convention: the dataset's `assertions` strings carry one of three prefixes. The service's
judge-backed evaluators read the same strings as natural language; this evaluator exists so the
gate is deterministic and costs nothing to run.
"""

from omni_experiments.types import EvaluatorResult


class Assertions:
    evaluator_id = "assertions"

    def score(self, case, outputs) -> list[EvaluatorResult]:
        text = outputs[-1].output_text.lower() if outputs else ""
        failures: list[str] = []
        for assertion in case.assertions:
            kind, _, value = assertion.partition(":")
            if kind == "must_contain" and value.lower() not in text:
                failures.append(f"missing {value!r}")
            elif kind == "must_not_contain" and value.lower() in text:
                failures.append(f"found forbidden {value!r}")
            elif kind == "must_contain_any" and not any(
                option.lower() in text for option in value.split("|")
            ):
                failures.append(f"missing any of {value!r}")
        return [
            EvaluatorResult(
                "assertions",
                score=0.0 if failures else 1.0,
                explanation="; ".join(failures) if failures else "all assertions held",
            )
        ]
