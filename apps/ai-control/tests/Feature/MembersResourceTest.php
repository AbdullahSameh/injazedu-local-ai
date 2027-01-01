<?php

namespace Tests\Feature;

use App\Filament\Resources\Members\MemberResource;
use App\Filament\Resources\Members\Pages\ListMembers;
use App\Models\AuditEvent;
use App\Models\TenantMembership;
use App\Models\TenantRole;
use App\Services\RoleService;
use App\Models\User;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Livewire\Livewire;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * Amended by PF-M3.1 (2026-12-20), A1, A5, N6. Home and Members moved to the admin panel.
 *
 * Extended by PF-M3.1 (2026-12-20), T943, FR-930, B4: a super admin names the first owner and transfers ownership.
 *
 * Extended by PF-M3.1 (2026-12-20), T946, FR-927, FR-929, FR-930, B2, B3: the Role list is the organisation's active roles that
 * the person may give, and the row actions follow what the person holds.
 *
 * Amended by PF-M3.1 (2026-12-20), T946, FR-953's third amendment: the Role field chooses one of the organisation's
 * roles by its id, so the forms below pass `roleId('agent')` where they passed 'agent'. Each assertion is unchanged.
 */
class MembersResourceTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;
    use UsesTenancyFixtures;

    private function openAs(User $user): void
    {
        $this->actingAs($user);
        Filament::setCurrentPanel('admin');
        Filament::bootCurrentPanel();
        Filament::setTenant($this->tenant());
    }

    private function roleId(string $template, string $slug = 'injazedu'): int
    {
        return $this->startingRole($this->tenant($slug), $template)->getKey();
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
        $this->get('/admin/injazedu/members')->assertOk();
        $this->assertTrue($admin->getTenants(Filament::getPanel('admin'))->contains($second));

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
        $admin = User::factory()->create();
        $ownership = $this->addMember($this->tenant(), $owner, 'owner');
        $adminRow = $this->addMember($this->tenant(), $admin, 'admin');
        $agent = $this->addMember($this->tenant(), User::factory()->create());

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
                'name' => 'New member', 'email' => $email, 'role' => $this->roleId('agent'),
                'password' => $password, 'passwordConfirmation' => $password,
            ])->assertHasNoActionErrors();

        $user = User::where('email', $email)->sole();
        $agent = $user->memberships()->sole();
        $list->callTableAction('changeRole', $agent, data: ['role' => $this->roleId('admin')])->assertHasNoActionErrors();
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
        $existing = User::factory()->withoutMultiFactor()->create();
        $this->openAs($admin);

        Livewire::test(ListMembers::class)
            ->callAction('addMember', data: ['email' => $existing->email, 'role' => $this->roleId('owner')])
            ->assertHasActionErrors(['role']);
        $this->assertFalse($existing->memberships()->exists());
        Livewire::test(ListMembers::class)
            ->callAction('addMember', data: ['email' => $existing->email, 'role' => $this->roleId('agent')])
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
                'name' => 'New member', 'email' => $email, 'role' => $this->roleId('agent'),
                'password' => bin2hex(random_bytes(16)), 'passwordConfirmation' => bin2hex(random_bytes(16)),
            ])->assertHasActionErrors(['password' => 'same']);
        $this->assertFalse(User::where('email', $email)->exists());
    }

    public function test_agent_cannot_open_page_or_mount_any_action_on_an_open_list(): void
    {
        $agent = User::factory()->create();
        $row = $this->addMember($this->tenant(), $agent);
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $this->actingAs($agent)->get('/admin/injazedu/members')->assertForbidden();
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
        $this->get('/admin/injazedu/members')->assertForbidden();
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

    private function superAdmin(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $user;
    }

    public function test_a_super_admin_names_the_first_owner_from_the_screen_and_nobody_else_sees_the_action(): void
    {
        $this->assertFalse(TenantMembership::where('tenant_id', $this->tenant()->id)->where('role', 'owner')->where('status', 'active')->exists());
        $admin = User::factory()->create();
        $this->addMember($this->tenant(), $admin, 'admin');
        $this->openAs($admin);
        Livewire::test(ListMembers::class)->assertActionHidden('nameOwner');

        $this->openAs($this->superAdmin());
        $person = User::factory()->create();
        $last = AuditEvent::max('id') ?? 0;
        Livewire::test(ListMembers::class)
            ->assertActionVisible('nameOwner')
            ->callAction('nameOwner', data: ['email' => fake()->unique()->safeEmail()])
            ->assertHasNoActionErrors();
        $this->assertFalse(AuditEvent::where('id', '>', $last)->exists(), 'an unknown account names nobody');

        Livewire::test(ListMembers::class)
            ->callAction('nameOwner', data: ['email' => $person->email])->assertHasNoActionErrors()
            ->assertActionHidden('nameOwner');
        $this->assertSame('owner', $person->memberships()->where('status', 'active')->sole()->role);
        $event = AuditEvent::where('id', '>', $last)->sole();
        $this->assertSame('ownership.named', $event->action);
    }

    public function test_a_super_admin_transfers_ownership_and_an_admin_cannot(): void
    {
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $target = $this->addMember($this->tenant(), User::factory()->create(), 'agent');
        $admin = User::factory()->create();
        $this->addMember($this->tenant(), $admin, 'admin');

        $this->openAs($admin);
        Livewire::test(ListMembers::class)->assertTableActionHidden('makeOwner', $target);

        $super = $this->superAdmin();
        $this->openAs($super);
        $list = Livewire::test(ListMembers::class)->assertTableActionVisible('makeOwner', $target);
        $list->callTableAction('makeOwner', $target)->assertHasNoTableActionErrors();

        $this->assertSame('owner', $target->user->memberships()->where('status', 'active')->sole()->role);
        $this->assertSame('admin', $owner->memberships()->where('status', 'active')->sole()->role);
        $event = AuditEvent::where('action', 'ownership.transferred')->latest('id')->first();
        $this->assertSame($super->id, $event->actor_user_id);
    }
    private function roleWith(array $keys, string $name, $tenant = null): TenantRole
    {
        $event = app(RoleService::class)->create($tenant ?? $this->tenant(), $this->superAdmin(), $name, $keys);

        return TenantRole::findOrFail($event->subject_id);
    }

    public function test_the_role_list_is_the_active_roles_of_this_organisation_that_the_person_may_give(): void
    {
        $admin = User::factory()->create();
        $this->addMember($this->tenant(), $admin, 'admin');
        $viewers = $this->roleWith(['attention.view'], 'Viewers');
        $reviewers = $this->roleWith(['attention.view', 'alerts.view'], 'Reviewers');
        $archived = $this->roleWith(['attention.view'], 'Retired');
        app(RoleService::class)->archive($this->tenant(), $this->superAdmin(), $archived);
        $foreign = $this->roleWith(['attention.view'], 'Theirs', $this->tenant('leakage-two'));
        $owner = $this->startingRole($this->tenant(), 'owner');

        $offered = [$this->roleId('admin'), $this->roleId('agent'), $this->roleId('telegram_moderator'), $viewers->id, $reviewers->id];
        $notOffered = [$owner->id, $archived->id, $foreign->id, $this->roleId('agent', 'leakage-two'), 999999999];
        $this->openAs($admin);
        foreach ($offered as $role) {
            Livewire::test(ListMembers::class)
                ->callAction('addMember', data: ['email' => User::factory()->create()->email, 'role' => $role])
                ->assertHasNoActionErrors();
        }
        foreach ($notOffered as $role) {
            Livewire::test(ListMembers::class)
                ->callAction('addMember', data: ['email' => User::factory()->create()->email, 'role' => $role])
                ->assertHasActionErrors(['role']);
        }

        // Someone with fewer permissions is offered fewer roles.
        // Amended by CM-M3 (2027-01-01), FR-1650: the Agent role holds two permissions that this person lacks, so it is not offered. One without permissions is.
        $none = $this->roleWith([], 'None');
        $this->signInWith(['members.manage', 'attention.view']);
        foreach ([$none->id, $viewers->id] as $role) {
            Livewire::test(ListMembers::class)
                ->callAction('addMember', data: ['email' => User::factory()->create()->email, 'role' => $role])
                ->assertHasNoActionErrors();
        }
        foreach ([$this->roleId('admin'), $this->roleId('agent'), $this->roleId('telegram_moderator'), $reviewers->id] as $role) {
            Livewire::test(ListMembers::class)
                ->callAction('addMember', data: ['email' => User::factory()->create()->email, 'role' => $role])
                ->assertHasActionErrors(['role']);
        }
    }

    public function test_a_role_archived_after_the_list_was_built_is_refused_when_it_is_chosen(): void
    {
        $admin = User::factory()->create();
        $this->addMember($this->tenant(), $admin, 'admin');
        $role = $this->roleWith(['attention.view'], 'Soon gone');
        $this->openAs($admin);
        $list = Livewire::test(ListMembers::class)->mountAction('addMember');
        app(RoleService::class)->archive($this->tenant(), $this->superAdmin(), $role);
        $user = User::factory()->create();

        $list->setActionData(['email' => $user->email, 'role' => $role->id])->callMountedAction();

        $this->assertFalse($user->memberships()->exists());
        $this->assertFalse(AuditEvent::where('action', 'membership.created')->where('metadata->role_id', $role->id)->exists());
    }

    public function test_the_row_actions_are_hidden_for_a_member_whose_role_holds_more_than_the_person(): void
    {
        $reviewers = $this->roleWith(['attention.view', 'alerts.view'], 'Reviewers');
        $viewers = $this->roleWith(['attention.view'], 'Viewers');
        $adminRow = $this->addMember($this->tenant(), User::factory()->create(), 'admin');
        $reviewer = $this->addMember($this->tenant(), User::factory()->create(), 'agent');
        $reviewer->forceFill(['role_id' => $reviewers->id])->saveOrFail();
        $viewer = $this->addMember($this->tenant(), User::factory()->create(), 'agent');
        $viewer->forceFill(['role_id' => $viewers->id])->saveOrFail();
        $agent = $this->addMember($this->tenant(), User::factory()->create(), 'agent');
        // Amended by CM-M3 (2027-01-01), FR-1650: an Agent holds more than this person, too.
        $plain = $this->addMember($this->tenant(), User::factory()->create(), 'agent');
        $plain->forceFill(['role_id' => $this->roleWith([], 'None')->id])->saveOrFail();

        $this->signInWith(['members.manage', 'attention.view']);
        $list = Livewire::test(ListMembers::class);
        foreach ([$adminRow, $reviewer, $agent] as $row) {
            $list->assertTableActionHidden('changeRole', $row)->assertTableActionHidden('endMembership', $row);
        }
        foreach ([$viewer, $plain] as $row) {
            $list->assertTableActionVisible('changeRole', $row)->assertTableActionVisible('endMembership', $row);
        }

        // A forged call on a row it cannot see is refused too, and nothing is written.
        $events = AuditEvent::count();
        $list->call('mountAction', 'endMembership', [], ['table' => true, 'recordKey' => $reviewer->id])->assertActionNotMounted();
        $this->assertSame('active', $reviewer->fresh()->status);
        $this->assertSame($events, AuditEvent::count());
    }
}
