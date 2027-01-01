# Contract: sorting deliveries (PF-M4b)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) §4, §5 · **Extends**:
`specs/020-cm-m1-messaging-core/contracts/messaging-core.md`

The labels (P, F, D, C, T, U, N, L) are local to this contract. **What is not named here stays as 020 says:** how a message, a reaction or a status
is applied (C, S, K there), the outbox (O) and the sending rules. 020's D2, P3, P4 and L4 are replaced by the clauses below, each with a dated note
there.

**Clarified on 2026-12-28** with the approval of the plan (`research.md` §9): a part is one **place** of a delivery, not one organisation's share
of it; a place that one organisation has received is never given to another (D4, C3, N4); what belongs to nobody is kept after 7 days and can be
looked at again by hand (U5–U7).

**After the independent review of 2026-12-28** (`research.md` §8.4): D1, D2 and D9–D11, F9, N4, N5, U4 and U6. Whoever has a Meta app can sign what
they like, so no organisation's deliveries may stop or slow down another's.

**Amended on 2026-12-28, later** (D-PF-161, approved by the operator): a confirmed account belongs to its organisation for ever, and can only be
suspended. So the rule about an earlier owner is gone (F9, the reason `earlier_owner`, L6), and F1, D4, C3, U4, U7, N4 and L4 are simpler.

## P — Where a part of a delivery belongs

- **P1** A place is a pair: `Place(business_account: str | None, account: str | None)`. For WhatsApp the first is the ID of the WhatsApp account
  (`entry[].id`), the second the phone number ID.
- **P2** Each event of an adapter carries `account` as before and, new, `business_account`. `OtherEvent.account` may be empty: news about a template
  or an account names no number (F102).
- **P3** The adapter's `accounts(body)` becomes `places(body) -> frozenset[Place]`: every place that the delivery names, also those without an event.
- **P4** The contract tests of CM-M1 hold for both, so CM-M2's adapter gets them.

## F — Whose is it?

`resolve_delivery_part(provider, app, business account, number)`. One row, first match wins:

| | Condition | Answer |
|---|---|---|
| **F1** | no confirmed WhatsApp account has this ID, or it is suspended | nobody: `unknown_account` |
| **F2** | that account has no open connection to **the app that signed the delivery**, or its organisation's access to the app has ended | nobody: `not_connected` |
| **F3** | the part names no number | the account's organisation, without a number |
| **F4** | the account's **organisation** has no confirmed number with this ID, or it is disconnected | nobody: `unknown_number` |
| **F5** | otherwise | the organisation and the number |

- **F6** F4 asks the organisation, not the account: Meta lets one number stand under two accounts (F92), and both may be the organisation's.
- **F7** A paused number receives (FR-1410). A suspended organisation receives. "Channels" switched off receives. None of them is asked.
- **F9 One owner for ever** (D-PF-161). The database refuses, for every login, to change the organisation, the ID or the confirmation of a confirmed
  account, and to delete it. So F gives one organisation for an account, or nobody, whenever it is asked. *(Until 2026-12-28 a confirmation could be taken
  back and given to another organisation, and this clause compared times to find the former one.)*
- **F8** A delivery without an app, or a channel other than WhatsApp, gets `unknown_account` until its milestone.

## D — Splitting

The dispatcher's pass, every 5 seconds:

- **D1** It takes at most 100 deliveries. **The apps take turns,** and within one app the new ones come first, then those that are tried again,
  then those that belong to nobody:
  - `pending`, not looked at or last looked at over 60 seconds ago, unless all its parts are there: then it only waits for them;
  - `unroutable`, last looked at over an hour ago and received in the last 7 days (D-PF-145). A `failed` one too, if a place of it has no owner;
  - of any age, if somebody asked for its address after it was last looked at (U6). A `failed` one too that could not be sorted at all (`error`).
- **D9 Each delivery is a step of its own** (D-PF-157), so its fault or its size is nobody else's. First its try is counted and committed, then its
  body is read, so one that ends the worker does not come back for ever. After 5 tries a new one is `failed`, `error`; one that belonged to nobody stays
  as it is until the next hour or the next request. A look that ends well sets the count to 0.
- **D10** A delivery with more than 1,000 places is `failed`, `bad_body`. Meta puts at most 1,000 changes into one.
- **D11** Only the numbers of the deliveries are read for the whole pass. A body is read when its turn comes.
- **D2** A body that the adapter cannot read: the delivery is `failed`, `bad_body`. A fault of the adapter: `failed`, `error`. As today.
- **D3** Otherwise it asks F for each place **that has no part yet**, and writes on the delivery: the number of places with an owner
  (`parts_expected`: those found now, and those that already have a part), the reasons of the unowned places, and the time. It commits.
- **D4** Then, for each organisation, in that organisation's own transaction: it adds a part for each of its places. A place of a delivery has one
  part in the whole system (`uq_inbound_event_part`). Only a part that was given back (C3) makes room for another, of the same organisation.
- **D5** `settle_inbound_event` (T) runs in the step of D3. So a delivery without an owner has its state at once, and one with parts stays
  `pending` until they are processed (C6).
- **D6** Then, for every organisation, suspended ones included: its parts that are `pending` and were not handed out in the last 60 seconds are
  handed out, `process_inbound_part(tenant_id, part_id)`: at most 100 of each organisation in one pass.
  *Amended by CM-M2 (2026-12-30), 023 Receive X6: at most two of an organisation at a time, and who finishes one hands out the next.*
- **D7** After that the due replies, of active organisations only, as today.
- **D8** A stop at any point loses nothing: the next pass does the missing steps, and doing one twice changes nothing. One organisation's trouble
  holds up nobody else (020 D6).

## C — Processing a part

- **C1** `process_inbound_part(tenant_id, part_id)`, on the queue `channel_inbound`. It loads the part by organisation and id, and refuses a pair
  that does not fit (MTD-19).
- **C2** A try is counted on the part, before it starts. After 5 the part is `failed`, `error`.
- **C3** It locks this organisation's number first, then asks F again. If the place does not belong to this organisation **now**, nothing is
  applied and the part is given back (`released`; so is one whose number was not there when the worker locked it): the delivery is `pending` again, and the next look finds a reason, or this organisation again once its
  account is resumed. Suspending an account changes the same row, so it waits for a message that is being stored, and after it nothing more
  is (D-PF-155).
- **C4** An event without a number (F3) is recognised and not applied until a later milestone. So the part is not completely parsed.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/receiving.md` W: news about an account, a number or a template is applied. It only makes us ask Meta.*
- **C5** The part is `processed`, with `parse_complete` true only if the adapter knew everything in the delivery and every event of this
  place was applied and found what it needed.
- **C6** In the same transaction: `settle_inbound_event`.
- **C7** A failure of one organisation's part changes nothing in another's. A `failed` delivery with a place that has no owner is still looked at (D1),
  is `pending` again when one is found, and is `failed` again when that part is done.

## T — The state of a delivery

`settle_inbound_event` locks the delivery (`FOR NO KEY UPDATE`, so that a part may be added meanwhile), counts its parts without the released ones, and writes, first match wins:

| Condition | State | `process_error` |
|---|---|---|
| it is `failed` with `bad_body`, or without any part with `error` | stays | stays |
| fewer parts than `parts_expected`, or one is `pending` | `pending` | — |
| a part is `failed` | `failed` | the part's |
| there are unowned reasons, or nothing was named at all | `unroutable` | the first of `unknown_account`, `unknown_number`, `not_connected` |
| otherwise | `processed`; `parse_complete` if it is true for every part | — |

- **T1** So the clean-up of PF-M6a keeps a delivery until every part of it is done and understood (FR-1433). `retention_dry_run` needs no change.
- **T2** It never looks at what a part contains.

## U — What belongs to nobody

- **U1** The delivery stays, with every reason that occurred. A super admin sees three numbers per address, for the last 7 days
  ([channels-panel.md](channels-panel.md) P2).
- **U2** Nothing of it is shown: no text, no number, no account ID.
- **U3** Once the account is confirmed, resumed or connected, or the number added, the next look (D1) finds its owner. The panel asks for that look itself, in the
  same step, so it comes within seconds and for messages of any age (panel A18). One of them may be a customer's "stop", and the next reply must know it. A
  message keeps the time the customer sent it.
- **U4** System health counts the deliveries with unowned parts, and the failed ones, of the last 7 days, not of all time as today (020 H2). On a shared app such parts
  are normal now and then, and a warning that never goes away would hide the next one.
- **U5 After 7 days** the delivery is kept, whole and unchanged. It is only not looked at by itself any more. The retention class
  `inbound_event_bodies` (30 days) never counts it as due: its verdict is `unroutable`, and only a delivery that is processed and fully read can
  be. So it stays until it has an owner, or until the operator approves a rule for such deliveries (PF-M6a, multi-tenant §10.3).
- **U6 By hand:** a super admin presses **Look for the owner again** beside an address. It asks for every unowned delivery of that address, of
  any age. The panel writes only the time of the request; the dispatcher does the rest, 100 every 5 seconds, new deliveries first. The act is in the
  history. Pressing it twice changes nothing.
- **U7** Beside the three numbers the page says how many such deliveries are kept in all, of any age: the failed ones that D1 looks at included.

## N — Never

- **N1** No organisation learns that a delivery had another one's part: no screen, log or error says so.
- **N2** No part is accepted because of the address that was called, or because of a number alone.
- **N3** No message twice: the rule of 020 (`uq_channel_message`) also holds when two apps deliver the same one.
- **N4** Nothing that came for one organisation's account is ever given to another: not while it is suspended, not by hand, and not its copy that came
  through another app. The account has one owner for ever (F9).
- **N5** No organisation's deliveries hold up another's: not by their number, their size, their shape or their faults (D1, D9–D11, and
  [webhook-addresses.md](webhook-addresses.md) D4, D5).

## L — Limitations

- **L1** Until CM-M2 no address receives and the list of adapters is empty. All of this is proven with the fake channel, extended by business accounts.
  *Amended by CM-M2 (2026-12-30): Meta's adapter is in the list, and the tests of this contract run with it as well.*
- **L2** An event that gets an owner after an hour may be older than the 24 hours for replying. The rules for sending see its real time.
- **L3** After 7 days an unowned delivery is looked at again only when somebody asks: by hand (U6), or through an act of U3.
- **L4** A confirmation for the wrong organisation cannot be undone in the panel, not even before a message has come. The question before it says so. The
  operator undoes it in the database, by hand ([quickstart.md](../quickstart.md) §8): suspend, look, and only then change. If nothing was stored, the right
  organisation gets what waited. If something was, it is an incident, and the step refuses.
- **L5** A delivery that is kept because one place has no owner is kept whole, with the places that were processed. PF-M6a's erasure of a person must
  look there too.
- **L6** *(Gone with D-PF-161: it said what the comparison of times in F9 could not know.)*
- **L8** A suspended account counts as `unknown_account` in the three numbers, and System health warns about its deliveries as about any others. A reply that is
  written meanwhile is refused after its tries with `no_secret`, and Resume does not send it. CM-M2 gives it a code of its own.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/sending.md` R: the reply is refused at once by rule P14, before any call, with a sentence of its own.*
- **L7** How many deliveries one app may have stored is not limited yet. Until CM-M2 none is stored at all; its gate is in the communication
  plan (CM-M2, "What CM-M2 finds in PF-M4b").
  *Amended by CM-M2 (2026-12-30), 023 `contracts/receiving.md` X1: 50,000 or 1 GB in 24 hours for each app.*
