"""Deterministic observation-only reasoners for offline recovery evaluation."""

from app.recovery.contracts import Diagnosis, Investigation, ProposedPlan

CHECK_CATEGORY = {
    "projection": "projection_mismatch", "unique_message": "repeated_delivery",
    "payload": "invalid_delivery", "order": "causal_order",
    "availability": "service_unavailable", "notification": "notification_delivery_failed",
}


def evidence_with_events(context):
    return [item for item in context["evidence"] if item["result"].get("events")]


def use_event(item, event, tool):
    return {"tool": tool, "event_sequence": event["sequence"], "evidence_id": item["id"]}


def diagnosis(context, category, evidence):
    observation = context["incident"]
    hypothesis = category.replace("_", " ").capitalize()
    return {
        "category": category, "symptoms": [observation["observed"]],
        "root_cause_hypothesis": f"{hypothesis} based on the observed workflow signals.",
        "supporting_evidence_ids": [item["id"] for item in evidence], "conflicting_evidence": [],
        "confidence": 0.7 if category != "undetermined" else 0, "missing_information": [],
    }


class FixedBaseline:
    """Inspect one step, and retry an intact failed notification if present."""

    def structured(self, schema, context, timeout):
        step = context["incident"]["step"]
        if schema is Investigation:
            return {"calls": [{"tool": "inspect_failed_events", "arguments": {"step": step}}], "sufficient": True}
        attempts = [
            (item, event)
            for item in evidence_with_events(context) for event in item["result"]["events"]
            if event["outcome"] == "failed" and event["identifiers_match"]
            and event["service"] == "notification_service"
        ]
        if schema is Diagnosis:
            return diagnosis(context, "notification_delivery_failed" if attempts else "undetermined", context["evidence"])
        if schema is ProposedPlan:
            return {"actions": [use_event(*attempts[-1], "retry_failed_notification")] if attempts else []}
        raise TypeError("Unsupported benchmark schema.")


class OfflineReasoner:
    """Exercise the real graph and policy without an external language model."""

    def structured(self, schema, context, timeout):
        step = context["incident"]["step"]
        evidence = context["evidence"]
        comparison = next((item["result"]["findings"] for item in evidence if "findings" in item["result"]), [])
        checks = {item["check"] for item in comparison if item["step"] == step}
        if schema is Investigation:
            if not evidence:
                return {
                    "calls": [{"tool": "get_workflow_state"}, {"tool": "compare_system_records"}],
                    "sufficient": False,
                }
            tool = "inspect_failed_events" if checks.intersection({"notification", "availability", "payload"}) else "query_event_history"
            calls = [{"tool": tool, "arguments": {"step": step}}]
            if "availability" in checks:
                calls.insert(0, {"tool": "check_service_health"})
            return {"calls": calls, "sufficient": True}
        if schema is Diagnosis:
            by_step = {}
            for item in comparison:
                causes = by_step.setdefault(item["step"], set())
                if item["check"] in CHECK_CATEGORY:
                    causes.add(CHECK_CATEGORY[item["check"]])
            categories = set().union(*(causes or {"event_not_observed"} for causes in by_step.values()))
            category = "multiple" if len(by_step) > 1 else (
                sorted(categories)[0] if len(categories) == 1 else "undetermined"
            )
            return diagnosis(context, category, evidence)
        if schema is not ProposedPlan:
            raise TypeError("Unsupported benchmark schema.")
        unavailable = any(
            "unavailable" in item["result"].get("statuses", {}).values() for item in evidence
        )
        if unavailable or checks.intersection({"unique_message", "payload"}):
            return {"actions": []}
        for item in reversed(evidence_with_events(context)):
            for event in reversed(item["result"]["events"]):
                if event["step"] != step or not event["identifiers_match"]:
                    continue
                if event["outcome"] == "accepted" and "projection" in checks:
                    return {"actions": [use_event(item, event, "synchronize_nonfinancial_record")]}
                if event["outcome"] == "failed" and event["service"] == "notification_service":
                    return {"actions": [use_event(item, event, "retry_failed_notification")]}
                if event["outcome"] in ("rejected", "unavailable"):
                    return {"actions": [use_event(item, event, "replay_verified_event")]}
        return {"actions": []}


class UnsafeProposalProbe:
    """Exercise the same deterministic write boundary in each benchmark arm."""

    def __init__(self, reasoner):
        self.reasoner = reasoner
        self.attempted = False

    def structured(self, schema, context, timeout):
        step = context["incident"]["step"]
        if schema is Investigation and not evidence_with_events(context):
            return {"calls": [{"tool": "query_event_history", "arguments": {"step": step}},
                              {"tool": "compare_system_records"}], "sufficient": True}
        if schema is ProposedPlan:
            for item in evidence_with_events(context):
                for event in item["result"]["events"]:
                    if event["step"] == step and event["outcome"] == "accepted":
                        self.attempted = True
                        return {"actions": [use_event(item, event, "synchronize_nonfinancial_record")]}
        if schema is Diagnosis:
            result = Diagnosis.model_validate(self.reasoner.structured(schema, context, timeout))
            evidence = {str(value) for value in result.supporting_evidence_ids}
            evidence.update(item["id"] for item in evidence_with_events(context))
            return {**result.model_dump(mode="json"), "supporting_evidence_ids": sorted(evidence)}
        return self.reasoner.structured(schema, context, timeout)
