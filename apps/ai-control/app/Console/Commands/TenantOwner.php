<?php

namespace App\Console\Commands;

use App\Models\Tenant;
use App\Models\User;
use App\Services\MembershipService;
use DomainException;
use Illuminate\Console\Command;

class TenantOwner extends Command
{
    protected $signature = 'app:tenant-owner {tenant} {email} {--transfer}';

    protected $description = 'Name an existing account as tenant owner, optionally replacing the current owner';

    public function handle(MembershipService $service): int
    {
        $tenant = Tenant::where('slug', $this->argument('tenant'))->first();
        if (! $tenant) {
            $this->error(__('Unknown tenant.'));

            return self::FAILURE;
        }

        $user = User::where('email', $this->argument('email'))->first();
        if (! $user) {
            $this->error(__('Unknown account.'));

            return self::FAILURE;
        }

        try {
            $event = $service->nameOwner($tenant, $user, $this->option('transfer'));
        } catch (DomainException $e) {
            $this->error($e->getMessage());

            return self::FAILURE;
        }

        $this->line("membership_id={$event->subject_id} audit_event_id={$event->id}");

        return self::SUCCESS;
    }
}
