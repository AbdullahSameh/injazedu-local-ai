# Meta's documented examples

Bodies and answers exactly as Meta prints them, read on 2026-12-29 (CM-M2, FR-1559; specs/023-cm-m2-whatsapp-channel/contracts/receiving.md P8).
Every name, number and ID in them is Meta's own invention: no person, organisation or account of ours is here, and nothing real may be added.

- `messages.json`, `statuses.json`, `news.json`: what arrives, by kind. A second example of the same kind has a number at its end.
- `preferences.json`: somebody who switches a business's offers off or on in WhatsApp itself (read on 2026-12-31).
- `answers.json`: what Meta answers to a call.

- `meanings.json` is ours: what each error code of Meta means to us, for the worker's table and the panel's sentences.
- `template_values.json` and `reply_files.json` are ours: which values fit a template, and which files a reply may have. The tests of Python and of the panel read the same cases (specs/023 contracts/sending.md M5, U3).

What Meta's pages do not show (a voice message that was played, a wrong type, a body too large) is made by the tests out of these.

| Page | Examples |
|---|---|
| [whatsapp/business-phone-numbers/media](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media) | `answers.media` |
| [whatsapp/business-phone-numbers/phone-numbers](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/phone-numbers) | `answers.numbers`, `answers.numbers_2`, `answers.numbers_3`, `answers.numbers_4`, `answers.numbers_5`, `answers.numbers_6`, `answers.numbers_7` |
| [whatsapp/business-scoped-user-ids](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids/) | `messages.text_without_number`, `statuses.delivered_2`, `statuses.delivered_3`, `statuses.failed_2` |
| [whatsapp/messages/send-messages](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages) | `answers.accepted` |
| [whatsapp/messaging-limits](https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits) | `answers.limit` |
| [whatsapp/solution-providers/manage-webhooks](https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/manage-webhooks) | `answers.subscribed_apps` |
| [whatsapp/support/error-codes](https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes) | `answers.refused`, `answers.refused_2` |
| [whatsapp/support/health-status](https://developers.facebook.com/documentation/business-messaging/whatsapp/support/health-status) | `answers.health`, `answers.health_2`, `answers.health_3`, `answers.health_4` |
| [whatsapp/templates/template-management.md](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/template-management.md) | `answers.templates`, `answers.templates_2` |
| [whatsapp/webhooks/reference/account_alerts](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/account_alerts) | `news.account_alerts` |
| [whatsapp/webhooks/reference/account_review_update](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/account_review_update) | `news.account_review_update` |
| [whatsapp/webhooks/reference/account_update](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/account_update) | `news.account_update_account_deleted`, `news.account_update_account_offboarded`, `news.account_update_account_reconnected`, `news.account_update_account_restriction`, `news.account_update_account_violation`, `news.account_update_ad_account_linked`, `news.account_update_auth_intl_price_eligibility_update`, `news.account_update_business_primary_location_country_update`, `news.account_update_calling_quality_update`, `news.account_update_calling_tier_update`, `news.account_update_calling_voicemail_auto_enabled`, `news.account_update_disabled_update`, `news.account_update_mm_lite_terms_signed`, `news.account_update_partner_added`, `news.account_update_partner_app_installed`, `news.account_update_partner_app_uninstalled`, `news.account_update_partner_client_certification_status_update`, `news.account_update_partner_removed`, `news.account_update_partner_removed_2`, `news.account_update_service_pricing_policy_update`, `news.account_update_service_pricing_policy_update_2`, `news.account_update_service_pricing_policy_update_3`, `news.account_update_volume_based_pricing_tier_update` |
| [whatsapp/webhooks/reference/business_capability_update](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/business_capability_update) | `news.business_capability_update` |
| [whatsapp/webhooks/reference/message_template_quality_update](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/message_template_quality_update) | `news.message_template_quality_update` |
| [whatsapp/webhooks/reference/message_template_status_update](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/message_template_status_update) | `news.message_template_status_update`, `news.message_template_status_update_2` |
| [whatsapp/webhooks/reference/user_preferences](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/user_preferences) | `preferences.resume` |
| [whatsapp/webhooks/reference/messages](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/) | `messages.text`, `statuses.delivered_4` |
| [whatsapp/webhooks/reference/messages/audio](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/audio/) | `messages.audio` |
| [whatsapp/webhooks/reference/messages/button](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/button/) | `messages.button` |
| [whatsapp/webhooks/reference/messages/contacts](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/contacts/) | `messages.contacts` |
| [whatsapp/webhooks/reference/messages/document](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/document/) | `messages.document` |
| [whatsapp/webhooks/reference/messages/edit](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/edit/) | `messages.edit` |
| [whatsapp/webhooks/reference/messages/errors](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/errors/) | `messages.errors` |
| [whatsapp/webhooks/reference/messages/group](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/group/) | `messages.text_group` |
| [whatsapp/webhooks/reference/messages/image](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/image/) | `messages.image` |
| [whatsapp/webhooks/reference/messages/interactive](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/interactive/) | `messages.interactive_button_reply`, `messages.interactive_list_reply`, `messages.interactive_product` |
| [whatsapp/webhooks/reference/messages/location](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/location/) | `messages.location` |
| [whatsapp/webhooks/reference/messages/order](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/order/) | `messages.order` |
| [whatsapp/webhooks/reference/messages/reaction](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/reaction/) | `messages.reaction`, `messages.reaction_taken_back` |
| [whatsapp/webhooks/reference/messages/revoke](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/revoke/) | `messages.revoke` |
| [whatsapp/webhooks/reference/messages/status](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/status) | `statuses.delivered`, `statuses.failed`, `statuses.sent`, `statuses.sent_2` |
| [whatsapp/webhooks/reference/messages/sticker](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/sticker/) | `messages.sticker` |
| [whatsapp/webhooks/reference/messages/system](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/system/) | `messages.system_user_changed_number`, `messages.system_user_changed_user_id` |
| [whatsapp/webhooks/reference/messages/text](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/text/) | `messages.text_from_ad`, `messages.text_with_context`, `messages.text_without_number_2` |
| [whatsapp/webhooks/reference/messages/unsupported](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/unsupported/) | `messages.unsupported` |
| [whatsapp/webhooks/reference/messages/video](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/video/) | `messages.video` |
| [whatsapp/webhooks/reference/phone_number_name_update](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/phone_number_name_update) | `news.phone_number_name_update` |
| [whatsapp/webhooks/reference/phone_number_quality_update](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/phone_number_quality_update) | `news.phone_number_quality_update` |
| [whatsapp/webhooks/reference/security](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/security) | `news.security` |
| [whatsapp/webhooks/reference/template_category_update](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/template_category_update) | `news.template_category_update`, `news.template_category_update_2` |
| [whatsapp/whatsapp-business-accounts](https://developers.facebook.com/documentation/business-messaging/whatsapp/whatsapp-business-accounts) | `answers.account` |
