# approval_queue

Did every message that went out actually get approved first?

When an agent drafts messages that a person approves on WhatsApp before they send, the
policy is easy to state and easy to break: approved, by the right person, before it
expired, on the text that was actually sent. Each break is invisible at the time, because
the message that goes out looks exactly like the one that was approved.

## Run it

```bash
python3 approval_queue.py queue.json
python3 approval_queue.py --selftest
```

Input shape:

```json
{"now": "2026-12-30T09:30",
 "policy": {"approvers": ["u1", "u2"], "require_distinct": 1,
            "expiry_minutes": 60, "sla_minutes": 240},
 "drafts": [{"id": "d1", "channel": "whatsapp", "created_at": "2026-12-30T09:00",
             "approvals": [{"by": "u1", "action": "approve", "at": "2026-12-30T09:05"}],
             "sent_at": "2026-12-30T09:10"}]}
```

`now` is passed in rather than read from the clock, so the same queue always produces the
same report and a test can assert on it.

## What it flags

- a draft sent with no approval at all
- an approval from someone who is not on the approver list
- fewer distinct approvers than the policy asks for, so one person cannot wave through
  what two are meant to check
- sent before the approval landed, or before the draft existed
- sent after the approval expired
- edited after approval and sent without being re-approved, which is the failure that
  looks most like success
- rejected last and sent anyway
- a draft still waiting past its SLA, so a queue that quietly stops moving shows up

## Limits

It reads a queue and an audit trail, so it is only as good as the trail: a system that
does not record edits cannot prove an approved text was the text sent. It judges the
process, not the message, and it cannot know that the approver was the right person for
that particular conversation, only that they were on the list.

Python 3 standard library only.

Deepak Adhikari - https://deepak-ai369.github.io
