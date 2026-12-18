<?php

namespace Tests\Feature;

use App\Filament\Inbox\Resources\Members\Pages\ListMembers;
use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantRolePermission;
use App\Models\User;
use App\Services\RolePermissionService;
use Filament\Facades\Filament;
use Illuminate\Auth\Access\AuthorizationException;
use Illuminate\Database\QueryException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Livewire\Livewire;
use RuntimeException;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

class RolePermissionServiceTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    private RolePermissionService $service;

    private Tenant $tenant;

    private User $owner;

    private User $admin;

    private string $probe;

    private int $lastEvent;

    protected function setUp(): void
    {
        parent::setUp();
        $this->service = app(RolePermissionService::class);
        $this->tenant = $this->tenant();
        $this->owner = User::factory()->nonOperator()->create();
        $this->admin = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant, $this->owner, 'owner');
        $this->addMember($this->tenant, $this->admin, 'admin');
        $this->probe = $this->probeKey();
        $this->lastEvent = AuditEvent::max('id') ?? 0;
    }

    private function assertEvent(User $actor, array $metadata, ?int $id = null): void
    {
        $event = AuditEvent::where('id', '>', $this->lastEvent)->sole();
        $this->lastEvent = $event->id;
        $this->assertSame($id === null ? 'role_permission.reset' : 'role_permission.changed', $event->action);
        $this->assertSame($this->tenant->id, $event->tenant_id);
        $this->assertSame('user', $event->actor_kind);
        $this->assertSame($actor->id, $event->actor_user_id);
        $this->assertSame($id === null ? null : 'role_permission', $event->subject_type);
        $this->assertSame($id, $event->subject_id);
        $actual = $event->metadata;
        ksort($metadata);
        ksort($actual);
        $this->assertSame($metadata, $actual);
    }

    private function assertRefused(callable $attempt): void
    {
        $before = TenantRolePermission::orderBy('id')->get()->toArray();
        try {
            $attempt();
            $this->fail('Permission change was accepted.');
        } catch (AuthorizationException) {
            $this->assertSame($before, TenantRolePermission::orderBy('id')->get()->toArray());
            $this->assertFalse(AuditEvent::where('id', '>', $this->lastEvent)->exists());
        }
    }

    public function test_owner_switches_every_pair_and_repeating_the_value_writes_nothing(): void
    {
        $other = $this->tenant('leakage-two');
        $before = $other->rolePermissions()->orderBy('id')->get()->toArray();
        foreach ($this->tenant->rolePermissions()->get() as $row) {
            $role = $row->role;
            $capability = $row->capability_key;
            foreach ([! $row->granted, $row->granted] as $granted) {
                $this->travel(1)->minutes();
                $this->service->set($this->tenant, $this->owner, $role, $capability, $granted);
                $row->refresh();
                $this->assertSame($granted, $row->granted);
                $this->assertSame($this->owner->id, $row->updated_by_user_id);
                $this->assertTrue($row->updated_at->isSameSecond(now()));
                $this->assertEvent($this->owner, compact('role', 'capability', 'granted'), $row->id);

                $this->travel(1)->minutes();
                $this->service->set($this->tenant, $this->owner, $role, $capability, $granted);
                $this->assertSame($row->toArray(), $row->fresh()->toArray());
                $this->assertFalse(AuditEvent::where('id', '>', $this->lastEvent)->exists());
            }
        }
        $this->assertSame($before, $other->rolePermissions()->orderBy('id')->get()->toArray());
    }

    public function test_admin_changes_and_resets_agents_only_until_access_is_revoked(): void
    {
        $agent = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant, $agent);
        $this->assertNotContains($this->probe, $agent->capabilitiesIn($this->tenant));
        $this->service->set($this->tenant, $this->admin, 'agent', $this->probe, true);
        $row = $this->tenant->rolePermissions()->where('role', 'agent')->where('capability_key', $this->probe)->sole();
        $this->assertEvent($this->admin, ['role' => 'agent', 'capability' => $this->probe, 'granted' => true], $row->id);
        $this->actingAs($agent)->get('/inbox/injazedu')->assertOk();
        $this->assertContains($this->probe, $agent->capabilitiesIn($this->tenant));

        $this->service->resetToDefaults($this->tenant, $this->admin, 'agent');
        $this->assertEvent($this->admin, ['role' => 'agent', 'changed' => 1]);
        $this->assertFalse($row->fresh()->granted);
        $this->get('/inbox/injazedu')->assertOk();
        $this->assertNotContains($this->probe, $agent->capabilitiesIn($this->tenant));

        $this->assertContains('role_permissions.manage', $this->admin->capabilitiesIn($this->tenant));
        $this->service->set($this->tenant, $this->owner, 'admin', 'role_permissions.manage', false);
        $this->actingAs($this->admin)->get('/inbox/injazedu')->assertOk();
        $this->lastEvent = AuditEvent::max('id');
        $this->assertRefused(fn () => $this->service->set($this->tenant, $this->admin, 'agent', $this->probe, true));
        $this->assertRefused(fn () => $this->service->resetToDefaults($this->tenant, $this->admin, 'agent'));
    }

    public function test_owner_admin_and_governance_boundaries_apply_even_to_direct_calls(): void
    {
        $agent = User::factory()->create();
        $this->addMember($this->tenant, $agent);
        $this->addMember($this->tenant('leakage-two'), $this->admin, 'owner');
        foreach ([[$this->owner, 'owner'], [$this->admin, 'admin'], [$agent, 'agent'], [$agent, 'admin']] as [$actor, $role]) {
            $this->assertRefused(fn () => $this->service->set($this->tenant, $actor, $role, $this->probe, false));
            $this->assertRefused(fn () => $this->service->resetToDefaults($this->tenant, $actor, $role));
        }
        foreach (['members.manage', 'role_permissions.manage', 'unknown.key'] as $key) {
            $this->assertRefused(fn () => $this->service->set($this->tenant, $this->owner, 'agent', $key, true));
        }
    }

    public function test_database_refuses_direct_inserts_and_invalid_pairs_even_with_update_privilege(): void
    {
        foreach (['agent', 'owner'] as $role) {
            try {
                DB::transaction(fn () => DB::table('tenant_role_permissions')->insert([
                    'tenant_id' => $this->tenant->id, 'capability_key' => 'members.manage',
                    'role' => $role, 'granted' => true,
                ]));
                $this->fail('ai_control inserted a permission.');
            } catch (QueryException $e) {
                $this->assertSame('42501', $e->errorInfo[0]);
            }

            // INSERT is revoked. An UPDATE reaches the pair foreign key as ai_control.
            try {
                DB::transaction(fn () => $this->tenant->rolePermissions()->where('role', 'admin')
                    ->where('capability_key', 'members.manage')->update(['role' => $role]));
                $this->fail('The pair foreign key was bypassed.');
            } catch (QueryException $e) {
                $this->assertSame('23503', $e->errorInfo[0]);
            }
        }
    }

    public function test_reset_counts_only_changed_rows_and_leaves_other_roles_and_tenants_alone(): void
    {
        $other = $this->tenant('leakage-two');
        foreach ([$this->tenant, $other] as $tenant) {
            $this->setRolePermission($tenant, 'admin', 'members.manage', false);
            $this->setRolePermission($tenant, 'admin', 'role_permissions.manage', false);
            $this->setRolePermission($tenant, 'agent', $this->probe, true);
        }
        $before = $other->rolePermissions()->orderBy('id')->get()->toArray();
        $this->travel(1)->minutes();
        $this->service->resetToDefaults($this->tenant, $this->owner, 'admin');
        $this->assertEvent($this->owner, ['role' => 'admin', 'changed' => 2]);
        foreach ($this->tenant->rolePermissions()->where('role', 'admin')->get() as $row) {
            $this->assertSame(DB::table('capability_roles')->where('role', 'admin')
                ->where('capability_key', $row->capability_key)->value('default_granted'), $row->granted);
            if (in_array($row->capability_key, ['members.manage', 'role_permissions.manage'], true)) {
                $this->assertSame($this->owner->id, $row->updated_by_user_id);
                $this->assertTrue($row->updated_at->isSameSecond(now()));
            } else {
                $this->assertNull($row->updated_by_user_id);
            }
        }
        $this->assertTrue($this->tenant->rolePermissions()->where('role', 'agent')
            ->where('capability_key', $this->probe)->sole()->granted);
        $this->assertSame($before, $other->rolePermissions()->orderBy('id')->get()->toArray());
    }

    public function test_audit_failure_rolls_back_the_permission(): void
    {
        AuditEvent::creating(static fn () => throw new RuntimeException('Audit unavailable'));
        try {
            $this->service->set($this->tenant, $this->owner, 'admin', 'members.manage', false);
            $this->fail('Expected audit failure.');
        } catch (RuntimeException $e) {
            $this->assertSame('Audit unavailable', $e->getMessage());
        }
        $this->assertTrue($this->tenant->rolePermissions()->where('capability_key', 'members.manage')->sole()->granted);
    }

    public function test_revocation_blocks_the_next_members_action_and_page_request(): void
    {
        $this->actingAs($this->admin);
        Filament::setCurrentPanel('inbox');
        Filament::bootCurrentPanel();
        Filament::setTenant($this->tenant);
        $list = Livewire::test(ListMembers::class)->assertActionVisible('addMember');
        $this->service->set($this->tenant, $this->owner, 'admin', 'members.manage', false);
        $list->call('mountAction', 'addMember')->assertForbidden();
        $this->get('/inbox/injazedu/members')->assertForbidden();
    }
}
