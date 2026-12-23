<?php

namespace App\Console\Commands;

use App\Services\AccountSecurityService;
use Illuminate\Console\Command;

class SignInUnlock extends Command
{
    protected $signature = 'app:sign-in-unlock {email}';

    protected $description = 'Lift the sign-in limit for an email address';

    public function handle(AccountSecurityService $service): int
    {
        $event = $service->unlock($this->argument('email'), null);

        $id = $event->subject_id ?? 'NULL';
        $this->line("user_id=$id audit_event_id={$event->id}");

        return self::SUCCESS;
    }
}
