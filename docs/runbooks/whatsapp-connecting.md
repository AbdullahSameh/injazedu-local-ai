# Connecting WhatsApp: a guide for owners (CM-M2)

What you do in Meta, what you do in the panel, and what each warning asks for. The binding rules are in `specs/023-cm-m2-whatsapp-channel/contracts/`; this page does not replace them. Labels of the
panel are given in English and Arabic. Meta changes its pages often: if a name differs, look for the same word nearby. *(Written from Meta's documentation of December 2026; to be walked through
once with the test number, 023 T1529.)*

**Who can do it:** a member whose role has "Manage channels", in the organisation's own panel under **Channels** (القنوات).

**Three rules:**
- **A token, an app secret or a PIN is typed into the panel and nowhere else.** Not into a chat, an e-mail, a file or a screenshot. The panel never shows it again.
- **"Connect this account" is for ever.** The account then belongs to this organisation. It can be paused, never moved.
- **In production, real values wait until the short drill of PF-M4b has passed** (our own rule).

---

## 1. What you need from Meta

| What | Where in Meta | Note |
|---|---|---|
| **App ID** and **app secret** | developers.facebook.com › My Apps › your app › App settings › Basic | "Show" asks for your password |
| **WhatsApp account ID** | the app › WhatsApp › API Setup, "WhatsApp Business Account ID" | Not the phone number ID, which stands beside it |
| **Access token** | business.facebook.com › Settings › Users › System users | §2. Not the temporary one of API Setup: that ends after some hours |
| **PIN** of the number | you choose it, or you have it | 6 digits. §4 |

**Also worth doing at the start:** Business settings › Business info: legal name, country and website. Meta calls a business without them "blocked" in its health report. A test message left all the same (2026-12-30), and the panel does not
block for it.

## 2. The access token

1. Business settings › **System users** › Add. A name like "Panel", the role **Employee**: it reaches only what you assign to it. An Admin reaches everything of the
   business.
2. **Assign assets** to it: the app ("Manage app") and the WhatsApp account ("Manage WhatsApp Business accounts"), both with full control. For an Employee, Meta's guide also names a "Messaging account": assign it if the list has one. Without the second one the panel says "This access token does not reach this WhatsApp account".
3. **Generate token:** choose the app, and as expiration **60 days**. The panel renews it by itself, from 20 days before its end.
4. Tick exactly two rights: `whatsapp_business_management` and `whatsapp_business_messaging`.
5. Copy it once, and enter it in the panel at once: Channels › Access tokens › **Add token** (إضافة رمز).

A token that never ends works too. It is only more dangerous if it is lost.

## 3. The steps in the panel

The page of a number shows these eight steps, and which one comes next.

| Step | What you do |
|---|---|
| 1. The app secret | Channels › **Add own app** (إضافة تطبيق خاص): name, App ID, app secret. With an app of the platform this step is done for you |
| 2. The webhook address | The panel shows an address and, **once**, a verify token. In Meta: the app › WhatsApp › Configuration › Edit: enter both, then "Verify and save". Then **Manage**, and subscribe the fields below |
| 3. The access token | §2. Then choose it at the account |
| 4. The account | Channels › **Add account** (إضافة حساب) with its ID. **Test connection** (اختبار الاتصال) asks Meta, and within 15 seconds shows the account's name and its numbers. Compare them. Then **Connect this account** (ربط هذا الحساب) |
| 5. The number | **Add number** (إضافة رقم): choose it from Meta's list |
| 6. Registering | Only if the page says so: §4 |
| 7. Receiving | **Receiving messages** on. From now on every message of a customer is stored |
| 8. Sending | **Sending messages** on. Then **Send a test message** (إرسال رسالة تجريبية) |

**The fields to subscribe:** `messages`, `message_template_status_update`, `message_template_quality_update`, `message_template_components_update`, `template_category_update`,
`phone_number_quality_update`, `phone_number_name_update`, `account_update`, `account_alerts`, `account_review_update`, `business_capability_update`,
`user_preferences`. Without `messages` nothing arrives. Without `user_preferences` we do not hear that somebody switched your offers off in WhatsApp. Without the others the
panel learns of a change within the hour instead of at once.

**If the menu looks different:** in newer apps the same page is under Use cases › Customize › Configuration, or "Step 2. Production setup" › Configure Webhooks.

**The app must be published,** or no message of a phone arrives. Meta's page says so beside the address: "No production data, including from app admins, developers or testers, will be delivered unless the app has been published." *(Meta requires
it; read on 2026-12-30.)* Publish shows what is still missing: from App settings › Basic at least the app's name, icon, category, contact e-mail and the addresses of the terms and the privacy policy. An app that serves only its own business's
WhatsApp account needs no App Review for this, as far as Meta's pages say.

## 4. Registering a number, and its PIN

- **A number that a phone uses today in WhatsApp or WhatsApp Business leaves that app when it is registered,** with its chats there. Decide that first. *(Meta requires it.)*
- If the number has two-step verification, enter its PIN. Otherwise choose a new one.
- **Write the PIN down** where the organisation keeps such things. The panel uses it once and erases it. You need it again when the number is registered again.
- Meta allows 10 tries in 72 hours, and the page counts them. *(Meta requires it.)*

## 5. When the panel warns

The red number at **Channels** in the menu counts these.

| Warning | What happened | What you do |
|---|---|---|
| WhatsApp has blocked the account: the token has ended or was revoked | Nothing is sent, and new files wait. Messages keep arriving | A new token (§2), then Channels › the token › **Replace** (استبدال). It sends again by itself |
| … the app secret is not accepted | Somebody made a new one in Meta | Copy it from App settings › Basic, then **Replace** at the app |
| … restricted, or disabled | A decision of Meta | business.facebook.com › Business Support Home: read why, and ask for a review. When it ends, the panel notices within the hour, or at once with **Test connection** |
| WhatsApp has blocked the number | The number is not connected at Meta, or is blocked there | The number's page shows Meta's word for its state. Often it only has to be registered (§4) |
| Meta does not deliver messages to us any more | Somebody removed the app from the account | Ask who, and why. Then **Subscribe again** (الاشتراك من جديد) |
| The access token ends soon | Renewing it has not worked yet | It still works until its end. Enter a new one before that |
| WhatsApp wants a payment method | Messages that cost something are refused | Add one in Meta, at the WhatsApp account |
| The app gets more messages than allowed | Over 50,000 deliveries or 1 GB in 24 hours *(our choice, it protects the other organisations)* | Meta delivers them later, for up to 7 days. Tell the platform's administrator |

**A pause is yours, a block is Meta's.** If somebody paused a number in the panel, it stays paused, whatever Meta says, until somebody resumes it.

## 6. Why a message was not sent

| Sentence | Why |
|---|---|
| The 24-hour window is closed | *Meta requires it:* a free text only within 24 hours after the customer's last message. After that only an approved template |
| The customer asked us to stop | They stopped everything (§9), on any number of the organisation. It ends when they write "start" or «استئناف» |
| The customer asked not to receive this kind of message | They stopped the offers only (§9). Payment, order and support messages still leave |
| Sending a little later | WhatsApp's pace, or the day's limit for new conversations. It leaves by itself, at most 24 hours later |
| Not confirmed: it may have arrived. It is not sent again | Meta did not answer. Look at the phone before you write again |

## 7. If something leaked

1. **A token:** in Meta, System users › the user › **Revoke tokens**. In the panel, **Replace**, and tick "It leaked. The former secret stops at once."
2. **An app secret:** App settings › Basic › Reset. Then **Replace** in the panel at once, because Meta signs with the new one from then on.
3. Then look at the audit history for who changed something.

## 8. Before Labbik, or any further organisation

It brings its own Meta business, app, account and token, and does the same steps in its own panel. Nothing is shared with InjazEdu. It starts only after the pilot and PF-M5.

## 9. When a customer says stop

The system understands these words by itself, only when they are the whole message. Nobody has to do anything.

| The customer | What stops |
|---|---|
| Writes "stop offers" or «إيقاف العروض» | Offers only |
| Presses a button such as "Stop promotions" on a template | Offers only |
| Switches your offers off in WhatsApp's own setting "Offers and announcements" | Offers only |
| Writes "stop all", «إيقاف الكل» or «إيقاف الرسائل» | Everything |
| Writes only "STOP", «إيقاف» or "unsubscribe" | Offers at once. Then the system asks, once: «أوقفنا العروض. ستستمر الرسائل المهمة فقط، مثل الدفع والطلبات. لإيقاف كل الرسائل اكتب: إيقاف الكل» (and the same in English). "Stop all", or STOP a second time, stops everything |

- **Offers** are messages with a marketing template. Everything else goes on after a stop of offers: payment, orders, support.
- **Back again:** "start offers" or «استئناف العروض» brings the offers back. "start" or «استئناف» ends a stop of everything, but offers only come back when they are asked for.
- **A sentence is not a stop.** "Please don't write to me again" is read by a person, who records it.
- **We never add a stop button to your templates.** If you put one in, write what it stops, such as "Stop promotions". *(Our choice. Meta requires that you respect every request to stop, however it comes.)*
