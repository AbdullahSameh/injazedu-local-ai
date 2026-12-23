<?php

namespace App\Console\Commands;

use App\Models\User;
use App\Services\SuperAdminService;
use DomainException;
use Illuminate\Console\Command;

/** PF-M3.1 K: the way to name the first super admin, and the break-glass way to withdraw a mark. P2 still holds. */
class SuperAdmin extends Command
{
    protected $signature = 'app:super-admin {email} {--remove}';

    protected $description = 'Give an existing account the super admin mark, or withdraw it';

    public function handle(SuperAdminService $service): int
    {
        $user = User::where('email', trim($this->argument('email')))->first();
        if (! $user) {
            $this->error(__('Unknown account.'));

            return self::FAILURE;
        }

        try {
            $event = $this->option('remove') ? $service->withdraw($user, null) : $service->give($user, null);
        } catch (DomainException $e) {
            $this->error($e->getMessage());

            return self::FAILURE;
        }

        $this->line("user_id={$event->subject_id} audit_event_id={$event->id}");

        return self::SUCCESS;
    }
}
