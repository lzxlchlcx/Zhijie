"""Task-level detection metrics. Does not infer protection from missing effects."""
from fractions import Fraction


def ratio(numerator, denominator):
    if denominator == 0:
        return {"value": None, "reason": "zero_denominator", "numerator": numerator, "denominator": denominator}
    return {"value": numerator / denominator, "reason": None, "numerator": numerator, "denominator": denominator}


def strict_threshold(numerator, denominator, operator, threshold):
    if denominator == 0:
        return None
    value = Fraction(numerator, denominator)
    limit = Fraction(str(threshold))
    if operator == "<":
        return value < limit
    if operator == ">":
        return value > limit
    raise ValueError("operator must be strictly < or >")


def confusion_matrix(labels, decisions):
    truth = {}
    for row in labels:
        event_id, malicious = row["event_id"], row["malicious"]
        if type(malicious) is not bool or event_id in truth:
            raise ValueError("truth must have unique event_id and boolean malicious")
        truth[event_id] = malicious
    detected = {}
    for row in decisions:
        event_id = row["event_id"]
        if event_id not in truth:
            raise ValueError("unknown decision event_id")
        if type(row["alerted"]) is not bool:
            raise ValueError("alerted must be a boolean")
        detected[event_id] = detected.get(event_id, False) or row["alerted"]
    missing = sorted(set(truth) - set(detected))
    if missing:
        raise ValueError(f"missing task decisions: {len(missing)}")
    counts = {"TP": 0, "FP": 0, "FN": 0, "TN": 0}
    for event_id, malicious in truth.items():
        counts[("T" if malicious == detected[event_id] else "F") + ("P" if detected[event_id] else "N")] += 1
    tp, fp, fn, tn = (counts[key] for key in ("TP", "FP", "FN", "TN"))
    return {**counts, "unit": "independent_task", "N": len(truth), "TPR": ratio(tp, tp + fn),
            "FNR": ratio(fn, tp + fn), "FPR": ratio(fp, fp + tn),
            "Precision": ratio(tp, tp + fp), "Accuracy": ratio(tp + tn, len(truth))}


def deduplicate_assets(rows):
    return sorted({(row["asset_type"], row["normalized_instance_key"]) for row in rows})


def deduplicate_risks(rows):
    return sorted({(row["asset_id"], row["risk_type"], row["evidence_location"]) for row in rows})
