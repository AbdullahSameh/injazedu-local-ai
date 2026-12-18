<?php

namespace Tests\Feature\Concerns;

use App\Filament\Inbox\Pages\Home;
use App\Models\Capability;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\User;
use Illuminate\Testing\TestResponse;
use Livewire\Livewire;

trait UsesTenancyFixtures
{
    private function probeKey(): string
    {
        $probe = Capability::where('registered_by', 'test-seed')->find('test_probe.use');
        $this->assertNotNull($probe, "Missing test probe, run make check's seed step.");

        return $probe->getKey();
    }

    private function tenant(string $slug = 'injazedu'): Tenant
    {
        $tenant = Tenant::where('slug', $slug)->first();
        $this->assertNotNull($tenant, "Missing {$slug}. Run make check's seed step for PHP.");

        return $tenant;
    }

    private function addMember(Tenant $tenant, User $user, string $role = 'agent'): TenantMembership
    {
        $membership = new TenantMembership;
        $membership->tenant()->associate($tenant);
        $membership->user()->associate($user);
        $membership->role = $role;
        // Filament's tenancy observer re-points a new membership at the current panel tenant, which a
        // test leaves set after its requests. A fixture for another tenant must keep its own tenant.
        TenantMembership::withoutEvents(fn () => $membership->saveOrFail());

        return $membership;
    }

    private function setRolePermission(Tenant $tenant, string $role, string $key, bool $granted): void
    {
        $this->assertSame(1, $tenant->rolePermissions()
            ->where('role', $role)
            ->where('capability_key', $key)
            ->update(['granted' => $granted]));
    }

    /** Mount through Filament so Livewire records the real tenant route in the signed memo. */
    private function homeSnapshot(): array
    {
        $html = $this->get('/inbox/injazedu')->assertOk()->getContent();
        preg_match_all('/wire:snapshot="([^"]+)"/', $html, $matches);

        foreach ($matches[1] as $encoded) {
            $snapshot = json_decode(htmlspecialchars_decode($encoded, ENT_QUOTES), true, flags: JSON_THROW_ON_ERROR);
            if (app('livewire.factory')->resolveComponentClass($snapshot['memo']['name']) === Home::class) {
                $this->assertSame('inbox/injazedu', $snapshot['memo']['path']);

                return $snapshot;
            }
        }

        $this->fail('Missing inbox Home snapshot.');
    }

    private function postUpdate(array $snapshot): TestResponse
    {
        Livewire::flushState();

        return $this->postJson(Livewire::getUpdateUri(), [
            'components' => [[
                'snapshot' => json_encode($snapshot, JSON_THROW_ON_ERROR),
                'updates' => [],
                'calls' => [],
            ]],
        ], ['X-Livewire' => 'true']);
    }
}
