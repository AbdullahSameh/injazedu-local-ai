<?php

namespace App\Console\Commands;

use App\Models\User;
use App\Services\AccountSecurityService;
use Illuminate\Console\Command;

class MfaReset extends Command
{
    protected $signature = 'app:mfa-reset {email}';

    protected $description = 'Clear an account’s authenticator and recovery codes';

    public function handle(AccountSecurityService $service): int
    {
        $user = User::where('email', trim($this->argument('email')))->first();
        $event = $user ? $service->resetAuthenticator($user, null) : null;

        if (! $event) {
            $this->error(__('Unknown account.'));

            return self::FAILURE;
        }

        $this->line("user_id={$event->subject_id} audit_event_id={$event->id}");

        return self::SUCCESS;
    }
}
