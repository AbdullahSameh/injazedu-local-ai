<?php

namespace Tests\Feature;

use App\Filament\Inbox\Resources\Members\MemberResource;
use App\Filament\Inbox\Resources\Members\Pages\ListMembers;
use App\Models\AuditEvent;
use App\Models\User;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Livewire\Livewire;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

class MembersResourceTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    private function openAs(User $user): void
    {
        $this->actingAs($user);
        Filament::setCurrentPanel('inbox');
        Filament::bootCurrentPanel();
        Filament::setTenant($this->tenant());
    }

    public function test_list_and_filter_are_tenant_scoped_even_for_a_member_of_both_tenants(): void
    {
        $tenant = $this->tenant();
        $second = $this->tenant('leakage-two');
        $admin = User::factory()->create();
        $mine = $this->addMember($tenant, $admin, 'admin');
        $other = $this->addMember($second, $admin, 'admin');
        $ended = $this->addMember($tenant, User::factory()->create());
        $ended->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail();
        $foreign = $this->addMember($second, User::factory()->create());
        $this->openAs($admin);
        $this->get('/inbox/injazedu/members')->assertOk();
        $this->assertTrue($admin->getTenants(Filament::getPanel('inbox'))->contains($second));

        Livewire::test(ListMembers::class)
            ->assertCanSeeTableRecords([$mine])
            ->assertSee($admin->email)
            ->assertCanNotSeeTableRecords([$other, $ended, $foreign])
            ->assertDontSee($foreign->user->email)
            ->filterTable('status', 'ended')
            ->assertCanSeeTableRecords([$ended])
            ->assertCanNotSeeTableRecords([$mine, $other, $foreign])
            ->assertTableActionHidden('changeRole', $ended)
            ->assertTableActionHidden('endMembership', $ended)
            ->assertTableActionHidden('makeOwner', $ended);
    }

    public function test_owner_and_admin_actions_and_owner_row_protection(): void
    {
        $owner = User::factory()->create();
        $admin = User::factory()->nonOperator()->create();
        $ownership = $this->addMember($this->tenant(), $owner, 'owner');
        $adminRow = $this->addMember($this->tenant(), $admin, 'admin');
        $agent = $this->addMember($this->tenant(), User::factory()->nonOperator()->create());

        foreach ([$owner, $admin] as $actor) {
            $this->openAs($actor);
            $list = Livewire::test(ListMembers::class)
                ->assertActionVisible('addMember')
                ->assertTableActionHidden('changeRole', $ownership)
                ->assertTableActionHidden('endMembership', $ownership)
                ->assertTableActionHidden('makeOwner', $ownership);
            foreach ([$agent, $adminRow] as $row) {
                $list->assertTableActionVisible('changeRole', $row)
                    ->assertTableActionVisible('endMembership', $row);
                if ($actor->is($owner)) {
                    $list->assertTableActionVisible('makeOwner', $row);
                } else {
                    $list->assertTableActionHidden('makeOwner', $row);
                }
            }
        }
    }

    public function test_membership_actions_work_through_livewire(): void
    {
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $target = $this->addMember($this->tenant(), User::factory()->create(), 'admin');
        $this->openAs($owner);
        $email = fake()->unique()->safeEmail();
        $password = bin2hex(random_bytes(16));
        $list = Livewire::test(ListMembers::class)
            ->callAction('addMember', data: [
                'name' => 'New member', 'email' => $email, 'role' => 'agent',
                'password' => $password, 'passwordConfirmation' => $password,
            ])->assertHasNoActionErrors();

        $user = User::where('email', $email)->sole();
        $agent = $user->memberships()->sole();
        $list->callTableAction('changeRole', $agent, data: ['role' => 'admin'])->assertHasNoActionErrors();
        $admin = $user->memberships()->where('status', 'active')->sole();
        $this->assertSame('admin', $admin->role);
        $list->callTableAction('endMembership', $admin);
        $this->assertSame('ended', $admin->fresh()->status);
        $list->callTableAction('makeOwner', $target);
        $this->assertSame('owner', $target->user->memberships()->where('status', 'active')->sole()->role);
    }

    public function test_add_accepts_an_existing_account_without_a_password_and_rejects_forged_roles(): void
    {
        $admin = User::factory()->create();
        $this->addMember($this->tenant(), $admin, 'admin');
        $existing = User::factory()->nonOperator()->withoutMultiFactor()->create();
        $this->openAs($admin);

        Livewire::test(ListMembers::class)
            ->callAction('addMember', data: ['email' => $existing->email, 'role' => 'owner'])
            ->assertHasActionErrors(['role']);
        $this->assertFalse($existing->memberships()->exists());
        Livewire::test(ListMembers::class)
            ->callAction('addMember', data: ['email' => $existing->email, 'role' => 'agent'])
            ->assertHasNoActionErrors();
        $this->assertSame('agent', $existing->memberships()->sole()->role);
    }

    public function test_an_unconfirmed_password_cannot_create_an_account(): void
    {
        $admin = User::factory()->create();
        $this->addMember($this->tenant(), $admin, 'admin');
        $this->openAs($admin);
        $email = fake()->unique()->safeEmail();
        Livewire::test(ListMembers::class)
            ->callAction('addMember', data: [
                'name' => 'New member', 'email' => $email, 'role' => 'agent',
                'password' => bin2hex(random_bytes(16)), 'passwordConfirmation' => bin2hex(random_bytes(16)),
            ])->assertHasActionErrors(['password' => 'same']);
        $this->assertFalse(User::where('email', $email)->exists());
    }

    public function test_agent_cannot_open_page_or_mount_any_action_on_an_open_list(): void
    {
        $agent = User::factory()->nonOperator()->create();
        $row = $this->addMember($this->tenant(), $agent);
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $this->actingAs($agent)->get('/inbox/injazedu/members')->assertForbidden();
        $before = AuditEvent::count();

        // Start with a valid snapshot so each direct call actually reaches hydration.
        foreach (['addMember', 'changeRole', 'endMembership', 'makeOwner'] as $action) {
            $this->openAs($owner);
            $list = Livewire::test(ListMembers::class);
            $this->actingAs($agent);
            $context = $action === 'addMember' ? [] : ['table' => true, 'recordKey' => $row->id];
            $list->call('mountAction', $action, [], $context)->assertForbidden();
        }
        $this->assertSame('active', $row->fresh()->status);
        $this->assertSame($before, AuditEvent::count());
    }

    public function test_removing_members_manage_blocks_an_admin_on_the_next_request(): void
    {
        $admin = User::factory()->create();
        $this->addMember($this->tenant(), $admin, 'admin');
        $this->openAs($admin);
        $list = Livewire::test(ListMembers::class)->assertActionVisible('addMember');
        $this->setRolePermission($this->tenant(), 'admin', 'members.manage', false);
        $list->call('mountAction', 'addMember')->assertForbidden();
        $this->get('/inbox/injazedu/members')->assertForbidden();
    }

    public function test_foreign_record_is_unresolvable_and_independently_denied_by_policy(): void
    {
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        // Load the database's default active status before the panel installs its scope.
        $other = $this->addMember($this->tenant('leakage-two'), User::factory()->create())->refresh();
        $local = $this->addMember($this->tenant(), $other->user)->refresh();
        $this->openAs($owner);
        $before = DB::table('tenant_memberships')->orderBy('id')->get()->all();
        $events = AuditEvent::count();
        $this->assertTrue(MemberResource::getEloquentQuery()->whereKey($local)->exists());
        $this->assertFalse(MemberResource::getEloquentQuery()->whereKey($other)->exists());
        $list = Livewire::test(ListMembers::class);
        foreach (['changeRole', 'endMembership', 'makeOwner'] as $action) {
            $this->assertTrue($owner->can($action, $local));
            $this->assertFalse($owner->can($action, $other));
            $list->call('mountAction', $action, [], ['table' => true, 'recordKey' => $other->id])
                ->assertActionNotMounted();
        }

        $this->assertEquals($before, DB::table('tenant_memberships')->orderBy('id')->get()->all());
        $this->assertSame($events, AuditEvent::count());
    }
}
