<?php

namespace App\Console\Commands;

use App\Models\User;
use App\Support\Audit;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\DB;

class MfaReset extends Command
{
    protected $signature = 'app:mfa-reset {email}';

    protected $description = 'Clear an account’s authenticator and recovery codes';

    public function handle(): int
    {
        $event = DB::transaction(function () {
            $user = User::where('email', trim($this->argument('email')))->lockForUpdate()->first();
            if (! $user) {
                return null;
            }

            $user->app_authentication_secret = null;
            $user->app_authentication_recovery_codes = null;
            $user->saveQuietly(); // A system reset has its own event, distinct from mfa.disabled.

            return Audit::record('mfa.reset', null, null, 'system', 'user', $user->id, []);
        });

        if (! $event) {
            $this->error(__('Unknown account.'));

            return self::FAILURE;
        }

        $this->line("user_id={$event->subject_id} audit_event_id={$event->id}");

        return self::SUCCESS;
    }
}
