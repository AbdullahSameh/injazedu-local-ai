<?php

namespace App\Support;

/**
 * The words for what Meta answered (CM-M2, 023 contracts/channels-panel.md W). The worker stores codes, and nothing here is
 * worked out: a code that this panel does not know is shown as "an error that we do not know".
 */
final class MetaWords
{
    /** asking-meta.md A: the answers that block an account until Meta says `ok` again. */
    public const BLOCKS = [
        'wrong_app_secret', 'token_invalid', 'wrong_app', 'missing_permission', 'no_access', 'account_restricted', 'account_disabled',
    ];

    /** Both rights that a token needs, for a sentence that does not know which one is missing. */
    private const PERMISSIONS = ['whatsapp_business_management', 'whatsapp_business_messaging'];

    /** W2. */
    public const FOUND = [
        'ok' => 'Meta confirms the token, the account and its numbers.',
        'token_invalid' => 'Meta does not accept this access token any more: it has ended or was revoked. Enter a new one.',
        'wrong_app' => 'This access token belongs to another Meta app.',
        'missing_permission' => 'The access token has no right to :permissions. Give it to the System User in Meta, and make a new token.',
        'no_access' => 'This access token does not reach this WhatsApp account. Compare the ID, and give the System User access to the account.',
        'wrong_app_secret' => 'Meta does not accept the app secret. Copy it again from App settings › Basic.',
        'account_restricted' => 'Meta has restricted this account or its business. Look at Business Support Home in Meta.',
        'account_disabled' => 'Meta has disabled this account. Look at Business Support Home in Meta.',
        'no_secret' => 'The app secret or the access token is missing, or our service cannot open it.',
        'no_answer' => 'Meta did not answer. Nothing was changed. Try again in a moment.',
        'too_fast' => 'Meta asks us to wait before the next question.',
        'changed' => 'The question was interrupted. Ask again.',
        'interrupted' => 'The question was interrupted. Ask again.',
        'other' => 'Meta answered with an error that we do not know.',
    ];

    /** W5: what registering a number brought. */
    public const REGISTERED = [
        'ok' => 'The number is registered.',
        '133005' => 'The PIN is wrong.',
        '133006' => 'Verify the number in Meta first.',
        '133008' => 'Too many tries. Meta asks you to wait.',
        '133009' => 'Too many tries. Meta asks you to wait.',
        '133016' => 'Too many tries. Meta asks you to wait.',
        '133000' => 'Meta is still busy with this number. Try again in a few minutes.',
        '133015' => 'Meta is still busy with this number. Try again in a few minutes.',
        '2494100' => 'Meta is still busy with this number. Try again in a few minutes.',
    ];

    /** W4: why Meta refused a message. Any other code is shown with its number. */
    public const REFUSED = [
        'access' => "WhatsApp does not accept our access any more. See the account's page.",
        'restricted' => 'WhatsApp has restricted this account or number.',
        'not_registered' => 'This number is not registered with WhatsApp yet.',
        'temporary' => 'WhatsApp was not available. Nothing was sent. Try again later.',
        '131026' => 'This person cannot be reached on WhatsApp, or uses a very old version.',
        '130403' => 'Your business has blocked this person on WhatsApp.',
        '130497' => 'WhatsApp does not let this account write to people in this country.',
        '130472' => 'WhatsApp held this message back, to protect the person from too many messages. A new try today will hardly help.',
        '131049' => 'WhatsApp held this message back, to protect the person from too many messages. A new try today will hardly help.',
        '131050' => 'This person has stopped marketing messages in WhatsApp.',
        '131021' => 'The number cannot write to itself.',
        '131030' => 'A test number can only write to people on its list in Meta. Add this person there.',
        'template' => 'WhatsApp refused the template: it was changed, paused, or a value does not fit.',
        'content' => 'WhatsApp refused what the message contains.',
        '131037' => "WhatsApp has not approved the number's display name yet.",
        'payment' => 'WhatsApp wants a payment method first. Add one in Meta.',
        'file_not_allowed' => 'WhatsApp does not take this kind of file.',
        'file_missing' => 'The file is not here any more. Choose it again.',
        'disk_full' => 'There is no room for files at the moment. Tell the operator.',
        'no_address' => 'There is no address of this person that we may write to.',
    ];

    /**
     * sending.md E: the codes of Meta that share a sentence, by the worker's own table (`whatsapp_cloud/errors.py`). The others of
     * that table have a sentence of their own, or are only waited for.
     */
    private const SHARED = [
        'access' => [0, 3, 10, 190, 131005],
        'restricted' => [33, 368, 131031, 131064],
        'not_registered' => [131045, 133010],
        'temporary' => [2, 131016, 131057, 133004],
        'template' => [131063, 132000, 132001, 132005, 132007, 132012, 132015, 132016, 132018, 132068, 132069, 134100, 134101, 134102],
        'content' => [100, 131008, 131009, 131051, 131053, 131055, 131062, 135000],
        'payment' => [131042, 134011],
    ];

    /** Our own words for a try that brought nothing to Meta. */
    private const NOT_REACHED = ['no_connection', 'no_answer', 'no_id', 'timeout', 'error'];

    /** @param list<string> $permissions the rights that are missing, as the worker stored them */
    public static function found(string $code, array $permissions = []): string
    {
        return __(self::FOUND[$code] ?? self::FOUND['other'], [
            'permissions' => implode(app()->isLocale('ar') ? '، ' : ', ', array_intersect(self::PERMISSIONS, $permissions) ?: self::PERMISSIONS),
        ]);
    }

    /** Why an account is blocked. Only one of these reasons, because it stands in the history too. */
    public static function reason(mixed $code): string
    {
        return in_array($code, self::BLOCKS, true) ? self::found($code) : '—';
    }

    public static function registered(string $code): string
    {
        return __(self::REGISTERED[$code] ?? self::FOUND[$code] ?? self::FOUND['other']);
    }

    /** Why a reply was refused: a code of Meta's, or a word of ours. */
    public static function refused(string $code): string
    {
        $sentence = self::REFUSED[self::shared($code)] ?? null;

        return match (true) {
            $sentence !== null => __($sentence),
            $code === '131047' => ReplyResult::rule('WINDOW'),
            $code === 'no_secret' => self::found($code),
            default => __('WhatsApp refused the message (:code).', ['code' => AuditNames::isolated($code)]),
        };
    }

    private static function shared(string $code): string
    {
        if (in_array($code, self::NOT_REACHED, true)) {
            return 'temporary';
        }
        if (! ctype_digit($code)) {
            return $code;
        }

        return $code >= 200 && $code <= 299 ? 'access' : array_find_key(self::SHARED, fn (array $codes): bool => in_array((int) $code, $codes, true)) ?? $code;
    }
}
