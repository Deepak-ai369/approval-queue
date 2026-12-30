#!/usr/bin/env python3
"""approval_queue - did every message that went out actually get approved first?

When an agent drafts messages that a human approves on WhatsApp before they send, the
policy is easy to state and easy to break: approved by the right person, before it
expired, on the text that was actually sent. Each break is invisible at the time, because
the message that goes out looks exactly like the one that was approved.

This reads a queue of drafts, the approvals against them and a policy, and reports every
draft whose approval does not hold.

Usage:
    python3 approval_queue.py queue.json
    python3 approval_queue.py --selftest
"""
import argparse
import json
import sys
from datetime import datetime

STAMP = "%Y-%m-%dT%H:%M"


def parse(stamp):
    """A timestamp to a comparable datetime, or None when it is missing or malformed."""
    if not stamp:
        return None
    try:
        return datetime.strptime(str(stamp), STAMP)
    except ValueError:
        return None


def minutes(later, earlier):
    """Minutes from earlier to later, or None if either is unreadable."""
    if later is None or earlier is None:
        return None
    return (later - earlier).total_seconds() / 60.0


def audit_draft(draft, policy, now=None):
    """Everything wrong with one draft's approval."""
    problems = []
    label = draft.get("id") or "?"
    approvers = set(policy.get("approvers") or [])
    needed = int(policy.get("require_distinct") or 1)
    expiry = policy.get("expiry_minutes")
    sla = policy.get("sla_minutes")

    created = parse(draft.get("created_at"))
    sent = parse(draft.get("sent_at"))
    edited = parse(draft.get("edited_at"))

    approvals = []
    for event in draft.get("approvals") or []:
        by = event.get("by")
        at = parse(event.get("at"))
        action = event.get("action")
        if at is None:
            problems.append("%s has an approval with no readable time" % label)
            continue
        if by not in approvers:
            problems.append("%s was acted on by %s, who is not an approver" % (label, by))
        approvals.append({"by": by, "at": at, "action": action})

    approved = [event for event in approvals if event["action"] == "approve"]
    rejected = [event for event in approvals if event["action"] == "reject"]

    distinct = len({event["by"] for event in approved})
    if approved and distinct < needed:
        problems.append("%s has %d distinct approver(s), policy wants %d"
                        % (label, distinct, needed))

    if sent is None:
        # Nothing went out: the finding is only about how long it has waited.
        if sla and created:
            waited = minutes(now or datetime.now().replace(microsecond=0), created)
            if waited is not None and waited > sla:
                problems.append("%s has waited %.0f minutes against a %s minute SLA"
                                % (label, waited, sla))
        return problems

    if not approved:
        problems.append("%s was sent with no approval at all" % label)
        return problems

    if rejected and rejected[-1]["at"] >= approved[-1]["at"]:
        problems.append("%s was rejected last and sent anyway" % label)

    if created and sent < created:
        problems.append("%s was sent before it was created" % label)

    first_approval = approved[0]["at"]
    if created and first_approval < created:
        problems.append("%s was approved before it existed" % label)
    if sent < first_approval:
        problems.append("%s was sent before the approval landed" % label)

    if expiry and sent:
        age = minutes(sent, first_approval)
        if age is not None and age > float(expiry):
            problems.append("%s was sent %.0f minutes after approval, past the %s minute expiry"
                            % (label, age, expiry))

    if edited and edited > first_approval:
        problems.append("%s was edited after approval and not re-approved" % label)

    return problems


def audit(queue):
    """Findings per draft, plus the counts that matter."""
    policy = queue.get("policy") or {}
    now = parse(queue.get("now"))
    rows = []
    for draft in queue.get("drafts") or []:
        rows.append({"id": draft.get("id") or "?",
                     "channel": draft.get("channel") or "?",
                     "problems": audit_draft(draft, policy, now)})
    sent = sum(1 for draft in queue.get("drafts") or [] if draft.get("sent_at"))
    return {"rows": rows, "total": len(rows), "sent": sent,
            "bad": sum(1 for row in rows if row["problems"])}


def report(queue):
    result = audit(queue)
    lines = ["%d draft(s), %d sent, %d with a problem."
             % (result["total"], result["sent"], result["bad"])]
    for row in result["rows"]:
        for problem in row["problems"]:
            lines.append("  %s" % problem)
    return "\n".join(lines)


POLICY = {"approvers": ["u1", "u2"], "require_distinct": 1, "expiry_minutes": 60,
          "sla_minutes": 240}

QUEUE = {"policy": POLICY, "now": "2026-12-30T09:30", "drafts": [
    {"id": "d1", "channel": "whatsapp", "created_at": "2026-12-30T09:00",
     "approvals": [{"by": "u1", "action": "approve", "at": "2026-12-30T09:05"}],
     "sent_at": "2026-12-30T09:10"},
    {"id": "d2", "channel": "whatsapp", "created_at": "2026-12-30T09:00",
     "approvals": [], "sent_at": "2026-12-30T09:02"},
    {"id": "d3", "channel": "whatsapp", "created_at": "2026-12-30T09:00",
     "approvals": [{"by": "u9", "action": "approve", "at": "2026-12-30T09:05"}],
     "sent_at": "2026-12-30T09:06"},
    {"id": "d4", "channel": "whatsapp", "created_at": "2026-12-30T09:00",
     "approvals": [{"by": "u1", "action": "approve", "at": "2026-12-30T09:05"}],
     "sent_at": "2026-12-30T11:30"},
    {"id": "d5", "channel": "whatsapp", "created_at": "2026-12-30T09:00",
     "approvals": [{"by": "u1", "action": "approve", "at": "2026-12-30T09:05"}],
     "edited_at": "2026-12-30T09:20", "sent_at": "2026-12-30T09:25"},
    {"id": "d6", "channel": "whatsapp", "created_at": "2026-12-30T09:00",
     "approvals": [{"by": "u1", "action": "approve", "at": "2026-12-30T09:05"},
                   {"by": "u2", "action": "reject", "at": "2026-12-30T09:06"}],
     "sent_at": "2026-12-30T09:07"},
    {"id": "d7", "channel": "whatsapp", "created_at": "2026-12-30T09:00",
     "approvals": [{"by": "u1", "action": "approve", "at": "2026-12-30T09:05"}]},
]}


def selftest():
    result = audit(QUEUE)
    by_id = {row["id"]: row["problems"] for row in result["rows"]}

    assert by_id["d1"] == [], by_id["d1"]
    assert "d2 was sent with no approval at all" in by_id["d2"], by_id["d2"]
    assert "d3 was acted on by u9, who is not an approver" in " ".join(by_id["d3"]), by_id["d3"]
    assert any("past the 60 minute expiry" in problem for problem in by_id["d4"]), by_id["d4"]
    assert "d5 was edited after approval and not re-approved" in by_id["d5"], by_id["d5"]
    assert "d6 was rejected last and sent anyway" in by_id["d6"], by_id["d6"]

    # Two approvers required means one is not enough.
    two = {"policy": dict(POLICY, require_distinct=2), "now": "2026-12-30T09:30",
           "drafts": [dict(QUEUE["drafts"][0])]}
    problems = audit(two)["rows"][0]["problems"]
    assert any("policy wants 2" in problem for problem in problems), problems

    # A sent time before the approval is its own finding.
    early = {"policy": POLICY, "now": "2026-12-30T09:30", "drafts": [dict(QUEUE["drafts"][0], sent_at="2026-12-30T09:04")]}
    problems = audit(early)["rows"][0]["problems"]
    assert any("sent before the approval landed" in problem for problem in problems), problems

    assert result["sent"] == 6 and result["bad"] == 5, result

    text = report(QUEUE)
    assert text.startswith("7 draft(s), 6 sent, 5 with a problem."), text
    print("all checks passed")


def main(argv):
    if "--selftest" in argv:
        selftest()
        return 0
    parser = argparse.ArgumentParser(description="Check that every sent draft was properly approved.")
    parser.add_argument("path")
    args = parser.parse_args(argv[1:])
    with open(args.path, encoding="utf-8") as handle:
        print(report(json.load(handle)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
