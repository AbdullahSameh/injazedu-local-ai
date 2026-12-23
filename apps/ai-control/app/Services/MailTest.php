<?php

namespace App\Services;

use App\Models\PlatformSecuritySettings;
use App\Models\User;
use App\Notifications\SecurityCode;
use App\Support\Audit;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Facades\Log;
use SensitiveParameter;
use Throwable;

/**
 * The test of the mail settings and what the panel will send through them (PF-M3.1 T955, D-PF-79, contract M2–M6, S12).
 * A test code goes to the super admin who asked, and typing it in stores the time and an HMAC of the settings, which
 * reveals none of them. Email codes can be switched on while that HMAC matches the settings in force (FR-940, EC-6).
 * The code lives in the panel's cache for 10 minutes and five wrong answers end the test.
 */
final class MailTest
{
    public const MINUTES = 10;

    private const ATTEMPTS = 5;

    /** Why nothing can be sent, or null. A mailer that leads to `log` would write a code into the log (M2). */
    public function refusal(): ?string
    {
        $mailer = (string) config('mail.default');
        if ($mailer === '' || $this->leadsToLog($mailer, [])) {
            return __('The mail settings write messages to the log. Set a mail provider in the server settings first.');
        }

        return null;
    }

    /** @param  list<string>  $seen */
    private function leadsToLog(string $mailer, array $seen): bool
    {
        if (in_array($mailer, $seen, true)) {
            return false;
        }
        $config = config("mail.mailers.{$mailer}");
        if (! is_array($config)) {
            return false; // Not a mailer: sending fails and is reported as a failure.
        }
        $transport = $config['transport'] ?? '';
        if ($transport === 'log') {
            return true;
        }
        if (in_array($transport, ['failover', 'roundrobin'], true)) {
            foreach ((array) ($config['mailers'] ?? []) as $inner) {
                if ($this->leadsToLog((string) $inner, [...$seen, $mailer])) {
                    return true;
                }
            }
        }

        return false;
    }

    /** An HMAC of every mail setting. It shows that they changed, and stores none of them. */
    public function currentHmac(): string
    {
        return hash_hmac('sha256', json_encode(config('mail')), (string) config('app.key'));
    }

    public function confirmedAt(): ?\Illuminate\Support\Carbon
    {
        return PlatformSecuritySettings::current()->mail_confirmed_at;
    }

    /** Email codes may be switched on: a test was confirmed for the settings now in force. */
    public function isConfirmed(): bool
    {
        $row = PlatformSecuritySettings::current();

        return $row->mail_confirmed_at !== null
            && is_string($row->mail_settings_hmac)
            && hash_equals($row->mail_settings_hmac, $this->currentHmac());
    }

    /** The settings changed since the last confirmed test (M5). */
    public function isDue(): bool
    {
        return PlatformSecuritySettings::current()->mail_confirmed_at !== null && ! $this->isConfirmed();
    }

    /** Send a test code to the super admin who asked. Returns false, with the reason logged, when it cannot be sent. */
    public function send(User $actor): bool
    {
        if (! $actor->isSuperAdmin() || $this->refusal() !== null) {
            return false;
        }

        $code = str_pad((string) random_int(0, 999999), 6, '0', STR_PAD_LEFT);
        Cache::put($this->key($actor), ['hash' => Hash::make($code), 'tries' => 0], now()->addMinutes(self::MINUTES));

        try {
            $actor->notify(new SecurityCode($code, self::MINUTES, test: true));
        } catch (Throwable $e) {
            Cache::forget($this->key($actor));
            Log::warning('security code not sent', ['user_id' => $actor->getKey(), 'error' => $e::class]);

            return false;
        }
        Audit::record('mail_test.sent', null, $actor, 'user', null, null, []);

        return true;
    }

    /** The right code confirms the settings in force. Five wrong ones end the test. */
    public function confirm(User $actor, #[SensitiveParameter] string $code): bool
    {
        if (! $actor->isSuperAdmin()) {
            return false;
        }
        $key = $this->key($actor);

        return (bool) Cache::lock($key.':mutex', 10)->block(5, function () use ($actor, $key, $code): bool {
            $test = Cache::get($key);
            if (! is_array($test)) {
                return false;
            }
            if (! Hash::check($code, $test['hash'])) {
                $test['tries']++;
                $test['tries'] >= self::ATTEMPTS
                    ? Cache::forget($key)
                    : Cache::put($key, $test, now()->addMinutes(self::MINUTES));

                return false;
            }
            Cache::forget($key);

            return DB::transaction(function () use ($actor): bool {
                $row = PlatformSecuritySettings::query()->whereKey(1)->lockForUpdate()->firstOrFail();
                $row->mail_confirmed_at = now();
                $row->mail_settings_hmac = $this->currentHmac();
                $row->updated_by_user_id = $actor->getKey();
                $row->updated_at = now();
                $row->save();
                Audit::record('mail_test.confirmed', null, $actor, 'user', null, null, []);

                return true;
            });
        });
    }

    /** Whether a test code is waiting for an answer. */
    public function isPending(User $actor): bool
    {
        return Cache::has($this->key($actor));
    }

    private function key(User $actor): string
    {
        return 'mail-test:'.$actor->getKey();
    }
}
