<?php

namespace App\Console\Commands;

use App\Services\SignInRefused;
use App\Services\SignInSettings;
use Illuminate\Console\Command;

/**
 * Switch a sign-in method on or off from the server, with nobody signed in and no password (PF-M3.1 T955, FR-946,
 * contract S13). It is the way back in when every super admin is locked out (L4). Switching email codes on still needs
 * the confirmed mail test (M4). The event is the system's.
 */
class MfaMethod extends Command
{
    protected $signature = 'app:mfa-method {method : email_code or app} {state : on or off}';

    protected $description = 'Switch a sign-in method (email_code or app) on or off for the whole panel';

    public function handle(SignInSettings $settings): int
    {
        $method = (string) $this->argument('method');
        $state = (string) $this->argument('state');
        if (! in_array($method, ['email_code', 'app'], true) || ! in_array($state, ['on', 'off'], true)) {
            $this->error(__('Use: app:mfa-method {email_code|app} {on|off}.'));

            return self::FAILURE;
        }

        try {
            $event = $settings->switchMethod(null, $method, $state === 'on');
        } catch (SignInRefused $e) {
            $this->error($e->getMessage());

            return self::FAILURE;
        }

        $this->line("method={$method} state={$state}".($event ? " audit_event_id={$event->id}" : ' unchanged'));

        return self::SUCCESS;
    }
}
