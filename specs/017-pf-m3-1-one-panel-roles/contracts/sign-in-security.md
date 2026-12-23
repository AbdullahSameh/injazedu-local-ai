# Contract: sign-in security and mail (PF-M3.1)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **Decisions**:
[../research.md](../research.md) D-PF-75…D-PF-79

The labels (S, M, N, L) are local to this contract. It replaces 016's S1–S3 and S6. 016's S4 (the sign-in lock) is unchanged.

## S — Levels and methods

- **S1** Three levels: 1 password; 2 password and email code; 3 password and authenticator.
- **S2** An organisation's minimum is the stricter of the platform's choice and its own. Its own choice can be raised and lowered,
  and never goes below the platform's.
- **S3** A person's level is the strictest minimum among their active memberships in active organisations and, for a super admin,
  the super admin minimum. The role does not matter.
- **S4** The **effective** level is limited by the system switches: both methods off, 1; level 3 with the authenticator off, 2;
  otherwise the level itself.
- **S5** What sign-in asks for, after the password:

  | Switches | Level 1, no authenticator | Level 1, has one | Level 2, no authenticator | Level 2, has one | Level 3, no authenticator | Level 3, has one |
  |---|---|---|---|---|---|---|
  | Both off | nothing | nothing | nothing | nothing | nothing | nothing |
  | Email code only | nothing | nothing | email code | email code | email code | email code |
  | Authenticator only | nothing | authenticator | set one up | authenticator | set one up | authenticator |
  | Both on | nothing | authenticator, or email code | email code | authenticator, or email code | set one up | authenticator |

  Where there is a choice, the authenticator is shown first, and an email is sent only when it is asked for. A recovery code is
  accepted wherever the authenticator is.
- **S6** "Set one up": the password signs the person in, and they reach only the set-up page, logout and the language switch until
  it is done. Set-up asks for the password again.
- **S7** An email code has six digits, works once, for the sign-in it was sent for, and expires after 10 minutes. Two can be
  requested per minute. A wrong code counts towards the sign-in lock.
- **S8** A session keeps the method it passed. On every page and update, a session whose method ranks below the person's effective
  level is signed out in that browser and asked to sign in again, and then returns to the address it wanted. An open page offers
  to refresh.
- **S9** A browser with "Remember me" keeps the method it passed, and is not asked for a code at each visit. One that passed only
  a password is asked again when S8 applies.
- **S10** Lowering a minimum, or switching a method off, signs nobody out. Raising a minimum, or switching a method on, signs out
  only sessions that fall below the new effective level.
- **S11** Switching a method off keeps every set-up. While it is off, "Set up" is not offered and no stored authenticator can be
  overwritten.
- **S12** **System security** (super admin):
  - Switching a method off asks for the super admin's password, and lists each organisation whose sign-in changes, with its number
    of members.
  - Email codes can be switched on only under M4.
  - While the super admin minimum is 1, a notice explains the risk. It forces nothing.
- **S13** `app:mfa-method {email_code|app} {on|off}` does the same without signing in, and without the password. Switching email
  codes on still needs M4.
- **S14** **My sign-in security**, for everyone:
  - set up an authenticator, get new recovery codes, remove it;
  - removal is hidden and refused while the person's effective level can be met only with it;
  - change your own password by giving the current one. Other browsers are then signed out.

## M — Mail

- **M1** The panel sends one kind of mail, `App\Notifications\SecurityCode`: a code, its life, and "ignore this if it was not you".
  It is sent at sign-in or as the mail test, to the account's own address, in the language of the page.
- **M2** Any mailer Laravel supports by settings works. One that leads to `log` is refused, so a code never reaches a log.
- **M3** When sending fails, the person sees "We could not send your code" on the code form, can try again, and can use their
  authenticator if they have one. The log line holds the account's id and the kind of error, nothing else. It is not a failed
  sign-in.
- **M4** The mail test sends a code to the super admin who asked. Five wrong answers end it. The right one confirms the current
  mail settings. Email codes can be switched on only while the confirmed settings are the current ones.
- **M5** If the settings change while email codes are on, they stay on, and System security says that a new test is due.
- **M6** The mail password lives in the server's `.env` until PF-M4b. No screen shows any mail setting except the sender address and
  whether the test passed.

## N — Never

- **N1** No code, password, secret, recovery code, email address or IP address in a log line, audit row or error page.
- **N2** No mail to an address that is not a panel account's, and no other mail.
- **N3** No sign-in rule outside `SignInSecurity`.

## L — Limitations

- **L1** Codes and locks live in the panel's file cache. Restarting `ai-control` forgets them, and the person asks for another code.
- **L2** Changing a mail setting needs the container recreated. Switches and minimums do not.
- **L3** A wrong address on an account at level 2 keeps that person out until a super admin corrects it.
- **L4** If every super admin is locked out, only the server commands help.
