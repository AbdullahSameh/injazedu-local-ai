<?php

namespace App\Console\Commands;

use App\Models\Tenant;
use App\Services\MembershipService;
use DomainException;
use Illuminate\Console\Command;

class TenantMember extends Command
{
    protected $signature = 'app:tenant-member {tenant} {email} {role}';

    protected $description = 'Add an existing account to a tenant as admin, agent or telegram_moderator';

    public function handle(MembershipService $service): int
    {
        $tenant = Tenant::where('slug', $this->argument('tenant'))->first();
        if (! $tenant) {
            $this->error(__('Unknown tenant.'));

            return self::FAILURE;
        }

        try {
            $event = $service->addMember($tenant, null, $this->argument('email'), $this->argument('role'));
        } catch (DomainException $e) {
            $this->error($e->getMessage());

            return self::FAILURE;
        }

        $this->line("membership_id={$event->subject_id} audit_event_id={$event->id}");

        return self::SUCCESS;
    }
}
