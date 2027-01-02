# Contract: working together and replying

**Requirements**: FR-1617…FR-1632, FR-1640…FR-1651 · **Decisions**: D-CM-84, D-CM-88, D-CM-97…D-CM-100, D-CM-104, D-CM-107, D-CM-110

What happens in the database and in the services. The words are in [the page](inbox-page.md).

## H — Who has a conversation

- **H1** One definition, the view `conversation_holder`. The list, the page and every act read it. Nothing reads `assignee_user_id` for a decision.
- **H2** Nobody has a conversation that is resolved, or whose person has left the organisation, is suspended, or may no longer reply. Nothing is written for that; it follows from what is stored.
- **H3** A person **may act** in a conversation if it is theirs, if it is nobody's, or if they hold `inbox.assign`. Acting means: reply, note, label, state, cancel, record a stop. Marking a document is the one exception: whoever may reply may mark
  in any conversation (FR-1636).
  **Settled (2027-01-02, D-CM-136):** cancelling is the second. The author may cancel their own waiting reply, also after the conversation was given to somebody else (C1, FR-1630).
- **H4** A super admin is treated like somebody with all six permissions (017). What they take is theirs.

## S — How every act runs

- **S1** One service method, one transaction, in this order: lock the conversation of this organisation (`FOR UPDATE`), read the person's permissions again (`capabilitiesNow()`), read H, act through the SQL function, write the history.
- **S2** Whatever comes from the browser is a number that is looked up again in the open organisation. One that is not there gives "not found", whether it exists elsewhere or not.
- **S3** A refusal of the database is a code. `InboxRefused` gives it a sentence (page W5). No error text of the database reaches a person or a log.

  **Added (2027-01-01, F195):** that holds for the whole panel, also for an error that nobody caught (`DatabaseError`, D-CM-118). Whoever has a conversation and was never a member here is "Platform" (D-CM-119).

## T — Taking and replying

- **T1 Take** calls `take_conversation`. If somebody else has it: `already_assigned`, and the page says who.
  **Settled (2027-01-02):** the page offers it while nobody has the conversation and it is not resolved. A super admin who is no member may take too (H4).
- **T2 Reply** calls `reply_to_conversation`, which does this in one step, in this order:
  1. lock the conversation;
  2. **the same request again** (same ID, same person, same conversation) gives the reply that is stored, and changes nothing;
  3. somebody else has it, and `for_others` is false: `already_assigned`;
  4. the message that is answered is not one of this conversation: `message_not_here`;
  5. it is resolved: open it. If the customer has a newer open one: `another_conversation_open`;
  6. it was resolved or nobody's: assign it to the person;
  7. `enqueue_outbound` stores the reply.

  An error at any point leaves nothing behind, neither the reply nor the assignment.
- **T3** `for_others` is "holds `inbox.assign`", read in the same transaction. Such a reply does not move the conversation.
- **T4** The request ID is made in the browser when a text is begun, and kept until the server has said yes. So a second press, a repeated call and a late answer are all the same request (FR-1624).
  **Settled (2027-01-01, D-CM-133):** if the first answer got lost and the text, or the message it answers, was changed before the second press, the stored reply is the first text. `InboxService` then refuses with `sent_before`,
  the changed text stays in the field, and the next press is a request of its own.
- **T5** After `another_conversation_open` the page opens that conversation, and the text comes along.
  **Settled (2027-01-01):** below a text that is there already. Opening a former conversation by its state leads there too.
- **T6 What a reply may be:** a text of 1 to 4,096 characters; a file of 023 FR-1537 with a caption of up to 1,024; an approved template with all its values. `ReplyService` builds it, for the inbox and for the test message alike. The rules
  are asked by the sender as before.
- **T7 Templates that are offered:** those of 023 A8, and those for offers only if `contact_consent_state` says `opt_in` for offers. The service asks again.
  **Settled (2027-01-02, D-CM-141):** and only what the sender's rules would let leave now: none after a stop of everything, and no offers from a number whose quality is red.

## G — Giving

- **G1** With `inbox.assign`: to any active member who has `inbox.reply`, or to nobody. The list shows names of members only; a super admin who is no member is not in it.
- **G2** `assign_conversation`, as before. Who is chosen is checked in the same step.
  **Settled (2027-01-02):** against the same list that the page shows. Somebody who left meanwhile, or may no longer reply, is refused with `cannot_have_it`.

## Z — States

- **Z1** `set_conversation_status` as in 020. The page gives the number of the last message **that it has drawn**, not the latest one: `newer_message` protects from resolving what nobody saw.
- **Z2** Open, pending customer and resolved can each be set from the other two.

## C — Cancelling a reply

- **C1** `cancel_outbound`, for the author and for who holds `inbox.assign`, while the reply is `queued`.
- **C2** The sender takes a reply with "from `queued` to `sending`", and the panel cancels with "from `queued` to `cancelled`". Postgres lets one of them win. Whoever loses finds nothing to change.
- **C3** Afterwards the next reply of the conversation is due at once. The file of a cancelled reply stays where it is, and is removed by the daily tidying if it was not in the media store yet.
- **C4** Only the page's own replies are cancelled so. The system's questions are the worker's (020 K11).
- **C5** *Added on 2027-01-02 (D-CM-136).* Who may cancel is decided in `cancel_outbound` itself: who holds `inbox.assign`, or the author while they hold `inbox.reply`. Anybody else gets `not_allowed`. In the panel only `InboxService` calls it, and
  nothing there changes `outbound_messages` directly; check 6 (B11) holds both.

## Q — Notes, labels, quick replies

- **Q1** `add_note`, 1 to 4,000 characters. No sender and no template reads `conversation_notes`; a test looks for its name in the code that sends.
- **Q2** `apply_label`, `remove_label`. An archived label stays where it is and cannot be put on (`label_not_found`).
- **Q3** `InboxLabelService` and `QuickReplyService` make, change, archive and bring back, for `inbox.manage`. A label's name is unique, also among archived ones; the page then offers to bring that one back.
- **Q4** The page loads the quick replies in use with the conversation (up to 200), and the browser looks through them. Nothing is sent by choosing one.

## O — Stops and agreements

- **O1** What counts is `contact_consent_state` of the contact and the number, and nothing else (023 Receive S5). "Everything stopped": `service` is `opt_out`. "Offers stopped": only `marketing` is.
- **O2 Record a stop** (`inbox.reply`), on a customer's message of this conversation: `record_consent` with source `agent`, proof `message:<id>`, the time **of the message**, and the person. Offers: `marketing`. Everything: `service`, `utility` and
  `marketing`. All in one step.
- **O3** If the customer agreed again after that message, nothing is stored, and the page says so.
- **O4 Take a stop back** (`inbox.agreements`), on a customer's message:

  | The message is | Then | What is written |
  |---|---|---|
  | later than the stop | the customer asked for messages again | `opt_in` for `service` and `utility`, at the time of the message. Offers stay stopped, as after the word "start" (020 EC-4) |
  | the one that a **colleague's** stop names | the stop was a mistake | `cleared` for each purpose that was stopped with this message, now |
  | anything else | refused, `not_after_the_stop` | nothing |

  A stop that the customer wrote, pressed or set in WhatsApp can only be ended by a later message of theirs.

  **Amended (2027-01-01, D-CM-115, F192):** `cleared` has the time of the message, not of today, so a stop that the customer wrote meanwhile and that arrives later still holds. A purpose that another stop holds as well is left as it is; if that
  is so for all of them, the answer is `not_after_the_stop`. If only offers are stopped, a later message gives `no_stop`: for offers there is O5.
- **O5 Record an agreement to offers** (`inbox.agreements`), on a message that is later than the last stop: `opt_in` for `marketing`, at the time of the message. Refused while everything is stopped.
- **O6** `cleared` counts as "nothing was said" in the rules: a reply is free within 24 hours, and offers need an agreement. `policy_v2` does not change; it only asks for `opt_in` and `opt_out`.

## R — What was shown

- **R1** `mark_conversation_read` runs inside "anything new?" (news Q2), and only when the page says that the conversation is open and the tab is visible.
- **R2** It writes one row of the person's own. No event, no reply, no question to Meta.

## N — Never

- **N1** No change of a conversation, reply, note, mark or stop but through a function of the database.
- **N2** No reply that leaves by another way than `enqueue_outbound` and the one sender. In the panel only `ReplyService` stores one (check 6, B11).
- **N3** No button and no function that sends a reply again that is "not confirmed".
- **N4** No text, name, number or file name in an event, a history entry, an error or a log. Check 6 reads the log calls of the panel (B13).
- **N5** No permission that is only checked by hiding a button.

## L — Limitations

- **L1** Two agents who read the same free conversation do not see each other. The first who answers has it.
- **L2** Somebody who may assign can answer in a colleague's conversation while the colleague is typing. Both answers leave. The page shows whose it is.
- **L3** A former agreement to offers is not brought back when a mistaken stop is cleared. It has to be recorded again.
