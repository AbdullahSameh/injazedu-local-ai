# Contract: sending rules, stop and start (CM-M1)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **The core**:
[messaging-core.md](messaging-core.md)

The labels (F, R, V, K, N, L) are local to this contract. P1–P14 are the plan's (omnichannel §7). The sentences for agents are in
the spec, "The sending rules", and nowhere else until CM-M3 puts them in the panel.

## F — Facts

- **F1** `SendFacts` holds exactly these fields. They are loaded in one query, in the step that takes the reply, and stored as
  they are in `policy_decisions.facts`:

  | Field | From |
  |---|---|
  | `provider`, `account_status`, `sending_enabled` | `channel_accounts` |
  | `kind`, `origin`, `purpose` | the reply |
  | `window_open` | `channel_thread_window` |
  | `opted_in`, `opted_out` | `contact_consent_current` for the reply's purpose |
  | `customer_wrote` | a customer's message in the reply's conversation. A reaction does not count |
  | `stopped` | `contact_consent_current` for `service` is `opt_out` |
  | `wrote_since_stop` | a customer's message in this thread with a later time than the stop. A reaction does not count |
  | `confirmations_since_stop` | **other** replies with `origin = 'system'` since the stop that were not rejected or blocked |
  | `automation_on`, `fixed_message_on` | **false** until DE-M6 and CM-M4 supply them |
  *Amended by CM-M2 (2026-12-30), 023 `contracts/sending.md` R1: `policy_v2` has facts of its own. `opted_in`, `opted_out` and `stopped` come from
  `contact_consent_state`, for the whole organisation.*

- **F2** No fact holds a text, a name, an address or a provider's number.

## R — The rules of `policy_v1`

`decide(facts) -> Verdict` is pure: no clock, no database, no setting.

- **R1 (P14 `ACCOUNT`)** Refused when `account_status` is not `active`, or `sending_enabled` is false.
- **R2 (P5 `OPT_OUT`)** When `stopped`, only two replies pass this rule:
  - `origin = 'system'`, with `window_open` and `confirmations_since_stop = 0`;
  - `origin = 'agent'`, not a template, with `wrote_since_stop`.

  When not `stopped`, a reply is refused if `opted_out` holds for its purpose.
- **R3 (P13 `AI_MODE`)** `ai_auto`, `workflow` and `broadcast` need `automation_on`. `auto_fixed` needs `fixed_message_on`.
  `agent` and `system` (the confirmation of R2) pass.
- **R4 (P4 `OPT_IN`)** For templates only (EC-3):

  | Purpose | Window open | Window closed |
  |---|---|---|
  | `service`, a follow-up of the customer's own request | passes | needs `customer_wrote` or `opted_in` |
  | `utility`, any other notice | passes | needs `opted_in` |
  | `marketing` | needs `opted_in` | needs `opted_in` |

- **R5 (P1 `WINDOW`)** Anything but a template needs `window_open`.

## V — The verdict

- **V1** All rules are asked. `rule_codes` lists every rule that failed, in the order `ACCOUNT`, `OPT_OUT`, `AI_MODE`, `OPT_IN`,
  `WINDOW`. The first one is what an agent reads.
- **V2** No code: `allow`. Only `WINDOW`, on `whatsapp_cloud`: `template_required`. Anything else: `deny`.
- **V3** `defer` is part of the vocabulary. No rule of `policy_v1` gives it.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/sending.md` R3, D: `policy_v2` gives it.*
- **V4** `deny` and `template_required` make the reply `blocked`, for good. A new attempt is a new reply.
- **V5** `policy_v1` never changes. Another wording of a rule in code is `policy_v2`, and a test pins the table of answers of
  `v1`.
  *Amended by CM-M2 (2026-12-30): `policy_v2` is in use (023 `contracts/sending.md` R).*

## K — Stop and start

- **K1** The comparison form of a text: the project's Arabic normaliser (`moderation-text.md` §2), then lower case, then letters
  and digits only, with single spaces between words. An apostrophe, punctuation, emoji and symbols disappear.
- **K2** The words are the spec's table, stored in the same form, as `keywords_v1`. A message matches when its whole form equals
  one of them. `opt out` also matches `opt-out`. Listed beside them: `optout`, and each phrase with "الرسايل" for "الرسائل".
- **K3** Only a customer's text message is compared. Not a caption, a reaction, a button or a message of ours.
- **K4** **Stop:** three rows of `contact_consents` in the step that stores the message: `opt_out` for `service`, `utility` and
  `marketing`, source `keyword`, evidence `message:<id>`, at the customer's time.
- **K5** **Start:** only while `service` is `opt_out`: `opt_in` for `service` and `utility`, the same way. `marketing` stays out.
- **K6** The message itself is stored and opens a conversation like any other, so that a person sees it.
- **K7** An agent can record the same by `record_consent` with source `agent`, from CM-M3.

*Amended by CM-M2 (2026-12-31, FR-1563…FR-1565, D-CM-81): the words are `keywords_v2`. K1, K6 and K7 stay. K2 to K5 are read with these:*

- **K8** **What a word stops.**

  | Word | Written, or on a button | Rows |
  |---|---|---|
  | `stop_offers` | stop offers · stop promotions · stop marketing · stop ads · إيقاف/أوقف/أوقفوا/وقف/إلغاء + العروض, العروض الترويجية, الإعلانات, الرسائل التسويقية | `opt_out` for `marketing` |
  | `stop_all` | stop all · stop messages · stop all messages · إيقاف/أوقف/أوقفوا/وقف + الكل · the five + الرسائل, كل الرسائل, جميع الرسائل | `opt_out` for all three |
  | `stop` | stop · unsubscribe · opt out · optout · إيقاف | K9 |
  | `start_offers` | start offers · start promotions · استئناف/ابدأ + the names of offers | K12 |
  | `start` | as K5 | as K5; never from a button |

  A button (K3) counts with these labels too, source `template_button`. On a message of ours with the purpose `marketing`, `stop` is `stop_offers`.
- **K9** **An unclear stop:** `opt_out` for `marketing`, and in the same step one question, a reply with origin `system` and purpose `service`. Its text names words of `stop_all` (a test holds them together).
  Its request id is made of the message that asked for the stop, so that it is found again and exists once.
- **K10** An unclear stop is `stop_all` if the person has stopped everything already, or if our question has left the queue since they last came back (their last `opt_in`), whatever became of it. While it still waits, a second
  unclear stop asks nothing and changes nothing more.
- **K11** `stop_all` takes back a question that still waits (`cancelled`), because it says that some messages go on.
- **K12** `start_offers` counts only after a stop: `opt_in` for `marketing`, or for all three if everything was stopped.

## N — Never

- **N1** No call to a channel without an `allow` recorded in the same step that took the reply.
- **N2** No model decides or detects a stop.
- **N3** No rule looks at the text of a reply.

## L — Limitations

- **L1** A stop that arrives while a reply is with the provider does not call it back.
- **L2** A stop holds for one account. A person who writes to two numbers of the same organisation is two contacts. Before a
  second number is connected, the stop must cover both.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/receiving.md` S: gone. A stop holds for the whole organisation, for everybody who shares a WhatsApp ID
  or a live phone number.*
- **L3** "Please stop writing to me" is not recognised. The agent who reads it records it (K7).
- **L4** The 24 hours start only with a message. WhatsApp also counts a customer's call, so we may refuse a reply that Meta would
  accept.
