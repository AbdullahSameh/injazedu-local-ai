<?php

namespace App\Support;

use App\Models\VaultSecret;
use App\Models\WebhookAddressStatus;
use Illuminate\Support\Carbon;

/**
 * How a secret, an address and a number are, in words (PF-M4b FR-1411, FR-1421, FR-1434, FR-1435; specs/022
 * contracts/vault.md C3 and contracts/channels-panel.md R). The services report, `ChannelsOverview` reads their reports, and
 * this class only chooses the words. It asks no service and not Meta (P5).
 */
final class ChannelStatus
{
    /** C3: a service looks at its secrets every 30 seconds. */
    public const SECRET_FRESH_S = 300;

    /** R3, T4: the report on an address is written every 30 seconds. */
    public const ADDRESS_FRESH_S = 120;

    /** FR-1421, our choice. */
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

    /** R1, in this order. */
    public const STEPS = [
        'secret' => 'Set the app secret',
        'address' => 'Enter the webhook address in Meta',
        'account' => 'The account is confirmed by the platform, and not suspended',
        'token' => 'Choose an access token',
        'connect' => 'Connect to WhatsApp',
    ];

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
     * R1: the steps of a number, done or not. `$readiness` is its row of the view `channel_readiness`.
     *
     * @return array<string, bool>
     */
    public static function steps(object $readiness): array
    {
        return [
            'secret' => $readiness->app_in_use && $readiness->app_secret_set,
            'address' => (bool) $readiness->address_verified,
            'account' => (bool) $readiness->account_in_use,
            'token' => $readiness->token_secret_id !== null,
            'connect' => false, // CM-M2.
        ];
    }

    /** R5: "soon" or "over" for a token that ends, or null. The end date is the token's last day. */
    public static function ending(?Carbon $lastDay): ?string
    {
        if ($lastDay === null) {
            return null;
        }
        $days = self::daysUntil($lastDay);

        return $days < 0 ? 'over' : ($days <= self::TOKEN_WARNING_DAYS ? 'soon' : null);
    }

    public static function endDate(?Carbon $lastDay): string
    {
        return match (true) {
            $lastDay === null => __('No end date'),
            self::daysUntil($lastDay) < 0 => __('Ended on :date', ['date' => $lastDay->format('Y-m-d')]),
            default => __('Ends in :count days', ['count' => self::daysUntil($lastDay)]),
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

    public static function time(Carbon $time): string
    {
        return $time->copy()->timezone('Asia/Riyadh')->format('Y-m-d H:i');
    }

    private static function daysUntil(Carbon $day): int
    {
        return (int) Carbon::today('Asia/Riyadh')->diffInDays(Carbon::parse($day->format('Y-m-d'), 'Asia/Riyadh'), false);
    }

    private static function olderThan(?Carbon $time, int $seconds): bool
    {
        return $time === null || $time->diffInSeconds(now(), false) > $seconds;
    }
}
