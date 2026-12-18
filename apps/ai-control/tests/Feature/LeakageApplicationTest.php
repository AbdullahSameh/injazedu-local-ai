<?php

namespace Tests\Feature;

use App\Filament\Inbox\Pages\Home;
use App\Filament\Inbox\Pages\RolePermissions;
use App\Filament\Inbox\Resources\Members\Pages\ListMembers;
use App\Models\AuditEvent;
use App\Models\User;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Testing\TestResponse;
use Livewire\Livewire;
use Livewire\Mechanisms\HandleComponents\Checksum;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * The leakage suite's application layer, PHP side (PF-M3 FR-831, SC-807; multi-tenant §13 item 3).
 * A member of tenant 1 never reaches the synthetic tenant `leakage-two` through an address, a Livewire
 * update, a forged record id or the tenant menu. Every request here is a real HTTP request, so the
 * panel's middleware runs. Items 2, 4, 6, 7 and 8 are in apps/ai-api/tests/platform/test_leakage_application.py.
 *
 * G3: each later /inbox screen adds its address to PAGES and its forged-id case here.
 */
class LeakageApplicationTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    /** Every /inbox screen: the address after the tenant, and its Livewire component. */
    private const PAGES = [
        'home' => ['', Home::class],
        'members' => ['/members', ListMembers::class],
        'role permissions' => ['/role-permissions', RolePermissions::class],
    ];

    private function ownerOfTenantOne(): User
    {
        $owner = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $this->actingAs($owner);

        return $owner;
    }

    /** Mount through Filament so Livewire records the real tenant route in the signed memo. */
    private function snapshotOf(string $suffix, string $component): array
    {
        $html = $this->get("/inbox/injazedu{$suffix}")->assertOk()->getContent();
        preg_match_all('/wire:snapshot="([^"]+)"/', $html, $matches);
        foreach ($matches[1] as $encoded) {
            $snapshot = json_decode(htmlspecialchars_decode($encoded, ENT_QUOTES), true, flags: JSON_THROW_ON_ERROR);
            if (app('livewire.factory')->resolveComponentClass($snapshot['memo']['name']) === $component) {
                $this->assertSame("inbox/injazedu{$suffix}", $snapshot['memo']['path']);

                return $snapshot;
            }
        }

        $this->fail("Missing {$component} snapshot.");
    }

    private function livewireCall(array $snapshot, string $method, array $params): TestResponse
    {
        Livewire::flushState();

        return $this->postJson(Livewire::getUpdateUri(), [
            'components' => [[
                'snapshot' => json_encode($snapshot, JSON_THROW_ON_ERROR),
                'updates' => [],
                'calls' => $method === '' ? [] : [['path' => '', 'method' => $method, 'params' => $params]],
            ]],
        ], ['X-Livewire' => 'true']);
    }

    /** @return array{0: list<object>, 1: list<object>, 2: int} */
    private function tenancyRows(): array
    {
        return [
            DB::table('tenant_memberships')->orderBy('id')->get()->all(),
            DB::table('tenant_role_permissions')->orderBy('id')->get()->all(),
            AuditEvent::count(),
        ];
    }

    public function test_every_address_of_the_other_tenant_is_not_found(): void
    {
        $this->ownerOfTenantOne();
        $this->tenant('leakage-two');

        foreach (self::PAGES as [$suffix]) {
            $this->get("/inbox/injazedu{$suffix}")->assertOk();
            $this->get("/inbox/leakage-two{$suffix}")->assertNotFound();
        }
    }

    public function test_every_update_naming_the_other_tenant_is_not_found(): void
    {
        $this->ownerOfTenantOne();
        $this->tenant('leakage-two');

        foreach (self::PAGES as $name => [$suffix, $component]) {
            $snapshot = $this->snapshotOf($suffix, $component);
            $this->livewireCall($snapshot, '', [])->assertOk();

            // Reach IdentifyTenant even though a real client cannot re-sign a changed memo.
            $snapshot['memo']['path'] = "inbox/leakage-two{$suffix}";
            unset($snapshot['checksum']);
            $snapshot['checksum'] = Checksum::generate($snapshot);
            $this->assertSame(404, $this->livewireCall($snapshot, '', [])->status(), $name);
        }
    }

    /** @return list<string> The action names the returned snapshot holds mounted. */
    private function mountedActions(TestResponse $response): array
    {
        $snapshot = json_decode($response->assertOk()->json('components.0.snapshot'), true, flags: JSON_THROW_ON_ERROR);

        // Livewire dehydrates each array as [value, metadata].
        return array_map(fn (array $action) => $action[0]['name'], $snapshot['data']['mountedActions'][0]);
    }

    public function test_a_members_action_on_the_other_tenants_record_mounts_nothing(): void
    {
        $this->ownerOfTenantOne();
        $local = $this->addMember($this->tenant(), User::factory()->create());
        $other = $this->addMember($this->tenant('leakage-two'), User::factory()->create(['name' => 'Leak Probe']));
        $before = $this->tenancyRows();
        $snapshot = $this->snapshotOf('/members', ListMembers::class);

        foreach (['changeRole', 'endMembership', 'makeOwner'] as $action) {
            // The same update mounts the action on the tenant's own record, so the call is well formed.
            $own = $this->livewireCall($snapshot, 'mountAction', [$action, [], ['table' => true, 'recordKey' => $local->id]]);
            $this->assertSame([$action], $this->mountedActions($own));

            $forged = $this->livewireCall($snapshot, 'mountAction', [$action, [], ['table' => true, 'recordKey' => $other->id]]);
            $this->assertSame([], $this->mountedActions($forged));
            $forged->assertDontSee('Leak Probe')->assertDontSee($other->user->email);
        }

        $this->assertEquals($before, $this->tenancyRows());
    }

    public function test_a_role_permission_action_reaches_only_the_own_tenant(): void
    {
        $this->ownerOfTenantOne();
        $other = $this->tenant('leakage-two');
        $probe = $this->probeKey();
        $foreign = $other->rolePermissions()->where('role', 'agent')->where('capability_key', $probe)->sole();
        $before = $this->tenancyRows();
        $snapshot = $this->snapshotOf('/role-permissions', RolePermissions::class);

        // The action takes a catalogue key, so the other tenant's row id is refused.
        $this->livewireCall($snapshot, 'setPermission', ['agent', (string) $foreign->id, true])->assertForbidden();
        $this->assertEquals($before, $this->tenancyRows());

        $this->livewireCall($snapshot, 'setPermission', ['agent', $probe, ! $foreign->granted])->assertOk();
        $this->assertNotSame($foreign->granted, $this->tenant()->rolePermissions()
            ->where('role', 'agent')->where('capability_key', $probe)->sole()->granted);
        $this->assertEquals($foreign->fresh()->toArray(), $foreign->toArray());
    }

    public function test_the_tenant_menu_lists_only_the_members_active_tenants(): void
    {
        $user = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant(), $user);
        $this->addMember($this->tenant('leakage-suspended'), $user);
        $panel = Filament::getPanel('inbox');
        $two = $this->tenant('leakage-two');

        $this->assertSame(['injazedu'], $user->getTenants($panel)->pluck('slug')->all());
        $this->actingAs($user)->get('/inbox/injazedu')->assertOk()
            ->assertDontSee($two->name)
            ->assertDontSee($this->tenant('leakage-suspended')->name);

        // The menu does list a tenant once the user is its member, so the absence above means something.
        $this->addMember($two, $user);
        $this->assertSame(['injazedu', 'leakage-two'], $user->getTenants($panel)->pluck('slug')->all());
        $this->get('/inbox/injazedu')->assertOk()->assertSee($two->name);
    }
}
