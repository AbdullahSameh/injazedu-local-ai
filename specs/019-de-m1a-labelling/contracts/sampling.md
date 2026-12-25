# Contract: rounds and sampling (DE-M1a)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **The screens**:
[labelling.md](labelling.md)

The labels (R, F, S, A, C, J, N, L) are local to this contract. "Moderator" means `telegram_messages.is_from_moderator`,
TG-M2's fact written when the message arrived. "Team at t" means `moderation_team_intervals` (012 T3).

## R — A round

- **R1** One group, one period of 1 to 4 whole weeks in Riyadh days, two sizes, and how many of each half are labelled twice.
- **R2** `last_day` is at most the day before yesterday. The panel checks it on the server, not only in the form.
- **R3** One round per organisation is `requested` or `ready`. `uq_label_round_open` has the last word; the panel turns its
  refusal into the sentence of [labelling.md](labelling.md) L.
- **R4** `number` counts from 1 per organisation and is never reused.
- **R5** After the draw, nothing of a round changes except its closing.

## F — The frame: which bursts exist

- **F1** One ordered read of the group's messages from one day before the period to two days after it, with a sender
  (`telegram_user_id`), sorted by sender, thread, `sent_at`, `message_id`. A new burst starts where sender or thread changes, or
  the gap is greater than `MODERATION_BURST_GAP_S`. This is TG-M3's B1, and a test compares it with `assemble_burst` for every
  message of a planted group.
- **F2** A burst belongs to the period, and to one of its weeks, by the Riyadh day of its first message.
- **F3** Left out without a count: a burst with a moderator's, a bot's or a service message. Messages of the group itself or its
  linked channel have no `telegram_user_id`, so they never enter.
- **F4** Left out and counted: `without_text`, no member has text now; `acknowledgements`, all present texts are acknowledgements
  (`is_acknowledgement`) and none replies to a moderator.
- **F5** `subject_id` is the `id` of the first message. An item anchors on the latest edited member instead (006 B2), so DE-M1b
  joins an item through the burst's messages, not through `subject_id`.

## S — Strata, first match wins

`opens` = `evaluate(texts, mentions_moderator, replies_to_moderator)` of rule set v1, with the two facts resolved as
`open_item` resolves them: any row of `moderators`, by @username; any reply to a moderator's message.

| # | Code | When |
|---|---|---|
| S1 | `open_mention` | `opens`, and an @username in the burst is of a moderator on the group's team at the burst's first message |
| S2 | `open_exchange` | `opens`, and the burst replies to a message of a moderator on the team when it was sent, which itself replied to a message of this sender |
| S3 | `open_reply` | `opens`, and the burst replies to any other moderator's message |
| S4 | `open_rest` | `opens` |
| S5 | `declined_ack` | all present texts are acknowledgements, and the burst replies to a moderator |
| S6 | `declined_replied` | a moderator's message replies directly to a member of the burst, sent within 24 hours after the burst's first message |
| S7 | `declined_rest` | otherwise |

- **S8** Every burst that F keeps is in exactly one stratum. `stratum_of()` is a pure function of stored facts.

## A — Sharing and drawing

- **A1** Shares: `open_mention` 20%, `open_exchange` 20%, `open_reply` 20%; `declined_ack` 10%, `declined_replied` 50%. Each is
  rounded down. `open_rest` and `declined_rest` get the half's size minus the others (F57).
- **A2** `spread(quota, room per week)`: give each week with room the same number, then again with what is left, until the quota or
  the room ends. A remainder smaller than the number of weeks goes to the earliest ones.
- **A3** What a stratum could not use is spread over the half's `_rest`, then over its other strata in the order of S.
- **A4** Therefore, for each half: the drawn bursts are min(size, population), and `n > 0` in every cell with `N > 0`.
- **A5** In a cell, the bursts are sorted by SHA-256 of `"{seed}:{subject_id}"`, and the first n are drawn.
- **A6** In each half, the drawn bursts are sorted by SHA-256 of `"{seed}:twice:{subject_id}"`, and the first `twice_each` need two
  labels.
- **A7** The weight of a drawn burst is its cell's N/n. It is never stored as a number of its own.

## C — What will be shown

- **C1** `message_ids`: the burst's members in order.
- **C2** `replied_to_ids`: the stored messages that a member replies to, outside the burst, without service messages (a reply in a
  forum topic points to the topic's own service message).
- **C3** `earlier_ids`: the newest five messages of the same group and thread in the ten minutes before the first member, without
  service messages, the burst itself and C2. This is `tg_ctx_v1`'s rule (decision plan §6.3).
- **C4** No message later than the burst's last member is ever chosen. A moderator's message written between two members of the
  burst is not shown.

## J — The job

- **J1** `JobSpec("label_rounds", 60)` sends `draw_label_rounds(1)` to the `default` queue. With no `requested` round the actor
  makes one query and ends.
- **J2** One transaction, in the organisation's context: lock the round with `FOR UPDATE SKIP LOCKED`, read, write strata and
  samples, set `ready`. Sent twice, the second finds nothing to do.
- **J3** Nothing to draw in both halves: `failed`, `nothing_to_label`.
- **J4** Any other error: everything is rolled back, then a second transaction sets `failed`, `error`. The log has the round's id
  and the kind of error. If that fails too, the round stays `requested`, and the next minute tries again.
- **J5** The actor does not retry by itself.
- **J6** `drawn_at` is set only with `ready`. A round with nothing to label keeps the rule version, the gap and the two counts of F4.

## N — Never

- **N1** The sampler never writes to a moderation table, and never locks a row of one.
- **N2** It never reads `attention_items`, `moderation_incidents`, `moderation_actions`, a classification or a judgement.
- **N3** It never logs or stores a text, a title, a name or a username.
- **N4** It never calls a model or Telegram.
- **N5** PHP never decides a stratum, a share or a burst.

## L — Limitations

- **L1** Strata describe rule set v1 on the present text and today's moderators, not what happened on the day.
- **L2** A mention without a username is not seen (F55).
- **L3** S6 sees direct replies only. A moderator who answers without replying leaves the burst in `declined_rest`.
- **L4** A burst can be drawn in two rounds if their periods overlap. Its labels stay separate.
- **L5** Weights are right for one group and period. Joining rounds is DE-M1b's work.
