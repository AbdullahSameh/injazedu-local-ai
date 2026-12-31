<?php

namespace App\Support;

use App\Models\ChannelToken;
use App\Models\VaultSecret;
use App\Models\WebhookAddressStatus;
use Illuminate\Support\Carbon;

/**
 * How a secret, an address and a number are, in words (PF-M4b FR-1411, FR-1421, FR-1434, FR-1435; specs/022
 * contracts/vault.md C3 and contracts/channels-panel.md R; CM-M2, 023 R1, R5). The services report, `ChannelsOverview` reads their reports, and
 * this class only chooses the words. It asks no service and not Meta (P5).
 */
final class ChannelStatus
{
    /** C3: a service looks at its secrets every 30 seconds. */
    public const SECRET_FRESH_S = 300;

    /** R3, T4: the report on an address is written every 30 seconds. */
    public const ADDRESS_FRESH_S = 120;

    /** 022 FR-1421, 023 T6. Our choice. */
    public const TOKEN_WARNING_DAYS = 14;

    public const IN_USE = 'in_use';

    public const WAITING = 'waiting';

    public const UNREADABLE = 'unreadable';

    public const NOT_LOOKED_AT = 'not_looked_at';

    public const SECRET_STATES = [
        self::IN_USE => 'In use',
        self::WAITING => 'Waiting for the service',
        self::UNREADABLE => 'Cannot be opened',
        self::NOT_LOOKED_AT => 'Not checked while it is off',
    ];

    public const SECRET_COLORS = [
        self::IN_USE => 'success', self::WAITING => 'warning', self::UNREADABLE => 'danger', self::NOT_LOOKED_AT => 'gray',
    ];

    /** R2: the first reason why an app does not work. */
    public const APP_STATES = [
        'works' => 'Works',
        'withdrawn' => 'Withdrawn by the platform',
        'off' => 'Switched off',
        'no_secret' => 'The app secret is missing',
        'unreadable' => 'Its service cannot open the app secret',
    ];

    /** 023 R1, in this order. */
    public const STEPS = [
        'secret' => 'Set the app secret',
        'address' => 'Enter the webhook address in Meta',
        'token' => 'Choose an access token',
        'account' => 'Test the connection, then connect the account',
        'number' => "Choose the number from Meta's list",
        'registered' => 'Register the number',
        'receiving' => 'Switch receiving on',
        'sending' => 'Switch sending on',
    ];

    /** 023 W1: Meta's four words for the quality of a number. */
    public const QUALITY = [
        'GREEN' => 'Quality high', 'YELLOW' => 'Quality medium', 'RED' => 'Quality low', 'UNKNOWN' => 'Quality not known',
    ];

    /** 023 R7: `messages.kind`, `message_attachments.download_state` and `outbound_messages.send_state`, in the order of the page. */
    public const LAST_DAY = [
        'in' => [
            'text' => 'Texts', 'image' => 'Images', 'audio' => 'Voice and audio', 'video' => 'Videos', 'document' => 'Documents',
            'sticker' => 'Stickers', 'location' => 'Locations', 'contacts' => 'Contact cards', 'button' => 'Pressed buttons',
            'reaction' => 'Reactions', 'unsupported' => 'Other kinds',
        ],
        'files' => [
            'stored' => 'Stored', 'pending' => 'Not fetched yet', 'failed' => 'Could not be fetched', 'expired' => 'No longer available',
            'rejected' => 'Not stored', 'purged' => 'Removed',
        ],
        'out' => [
            'accepted' => 'Sent', 'queued' => 'Not sent yet', 'sending' => 'Being sent', 'rejected' => 'Refused', 'blocked' => 'Not allowed',
            'unknown' => 'Not confirmed', 'cancelled' => 'Cancelled',
        ],
    ];

    public const QUALITY_COLORS = ['GREEN' => 'success', 'YELLOW' => 'warning', 'RED' => 'danger', 'UNKNOWN' => 'gray'];

    /**
     * C3, the first match wins. The public service looks only at secrets of an address that is on, so for the others its
     * silence says nothing.
     */
    public static function ofSecret(VaultSecret $secret, bool $addressIsOn = true): string
    {
        $checks = $secret->checks->keyBy('reader');
        if ($checks->contains('opens', false)) {
            return self::UNREADABLE;
        }
        $readers = Vault::READERS[$secret->kind];
        if (! $addressIsOn && in_array('ingress', $readers, true)) {
            return self::NOT_LOOKED_AT;
        }
        foreach ($readers as $reader) {
            if (! $checks->has($reader) || self::olderThan($checks[$reader]->checked_at, self::SECRET_FRESH_S)) {
                return self::WAITING;
            }
        }

        return self::IN_USE;
    }

    /** R2. `$secret` is the current app secret, if there is one. */
    public static function ofApp(bool $enabled, bool $given, ?VaultSecret $secret): string
    {
        return match (true) {
            ! $given => 'withdrawn',
            ! $enabled => 'off',
            $secret === null => 'no_secret',
            $secret->checks->contains('opens', false) => 'unreadable',
            default => 'works',
        };
    }

    /**
     * R1: the steps of a number, done or not. `$readiness` is its row of the view `channel_readiness`, and `$subscribed` says
     * whether Meta lists our app for its account.
     *
     * @return array<string, bool>
     */
    public static function steps(object $readiness, bool $subscribed): array
    {
        return [
            'secret' => $readiness->app_in_use && $readiness->app_secret_set,
            'address' => (bool) $readiness->address_verified,
            'token' => $readiness->token_secret_id !== null,
            'account' => $readiness->account_confirmed && $readiness->account_in_use && $subscribed,
            'number' => (bool) $readiness->number_confirmed,
            'registered' => (bool) $readiness->registered,
            'receiving' => (bool) $readiness->receiving,
            'sending' => (bool) $readiness->sending_enabled,
        ];
    }

    /**
     * 023 R5: when an access token ends, as Meta said it (FR-1554). What was asked about a former value says nothing.
     *
     * @return array{text: string, color: string} "gray" needs nobody's attention
     */
    public static function tokenEnd(ChannelToken $token, VaultSecret $secret): array
    {
        $date = $token->expires_at === null ? null : self::time($token->expires_at);

        return match (true) {
            $token->checked_secret_id !== $secret->getKey() => ['text' => __('Not asked yet'), 'color' => 'gray'],
            $date === null => ['text' => $token->never_ends ? __('Never ends') : __('Not asked yet'), 'color' => 'gray'],
            $token->expires_at->isPast() => ['text' => __('Ended on :date', ['date' => $date]), 'color' => 'danger'],
            default => [
                'text' => __('Renews by itself, ends :date', ['date' => $date]),
                'color' => $token->expires_at->lessThanOrEqualTo(now()->addDays(self::TOKEN_WARNING_DAYS)) ? 'warning' : 'gray',
            ],
        };
    }

    /**
     * R3: what is known about an address, one line each.
     *
     * @return list<string>
     */
    public static function addressLines(?WebhookAddressStatus $status, bool $forSuperAdmin): array
    {
        $lines = [
            $status?->verified_at === null
                ? __('Not confirmed by Meta yet')
                : __('Confirmed by Meta :time', ['time' => self::time($status->verified_at)]),
            $status?->last_delivery_at === null
                ? __('No delivery yet')
                : __('Last delivery :ago', ['ago' => $status->last_delivery_at->diffForHumans()]),
        ];
        if ($status === null) {
            return $lines;
        }
        if (self::olderThan($status->checked_at, self::ADDRESS_FRESH_S)) {
            // An old number would look like a fresh one.
            return [...$lines, __('Not checked for :duration', ['duration' => $status->checked_at->diffForHumans(syntax: true)])];
        }
        $lines[] = __('Last hour: :signatures with a wrong signature, :unreadable not readable', [
            'signatures' => $status->signatures_refused_1h, 'unreadable' => $status->unreadable_1h,
        ]);
        if ($forSuperAdmin) { // P4.
            $lines[] = __('Last 7 days, for nobody here: :account unknown account, :number unknown number, :connection not connected to this app', [
                'account' => $status->unknown_account_7d, 'number' => $status->unknown_number_7d, 'connection' => $status->not_connected_7d,
            ]);
            $lines[] = __('Kept, for nobody here: :count', ['count' => $status->unowned_kept]);
        }

        return $lines;
    }

    /**
     * 023 R7: one line for messages, files or replies. Their total first, then what there is of each.
     *
     * @param  array<string, int>  $counts
     */
    public static function lastDay(string $part, array $counts): string
    {
        $words = [];
        foreach (self::LAST_DAY[$part] as $key => $word) {
            if ($counts[$key] ?? 0) {
                $words[] = __($word).': '.$counts[$key];
            }
        }

        return implode(' · ', [array_sum($counts), ...$words]);
    }

    public static function time(Carbon $time): string
    {
        return $time->copy()->timezone('Asia/Riyadh')->format('Y-m-d H:i');
    }

    private static function olderThan(?Carbon $time, int $seconds): bool
    {
        return $time === null || $time->diffInSeconds(now(), false) > $seconds;
    }
}
