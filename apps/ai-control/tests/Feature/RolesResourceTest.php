<?php

namespace Tests\Feature;

use App\Filament\Resources\Roles\Pages\CreateRole;
use App\Filament\Resources\Roles\Pages\EditRole;
use App\Filament\Resources\Roles\Pages\ListRoles;
use App\Models\AuditEvent;
use App\Models\Capability;
use App\Models\TenantRole;
use App\Models\TenantRoleCapability;
use App\Models\User;
use App\Services\RoleService;
use Filament\Forms\Components\CheckboxList;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Livewire;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.1 T945 (FR-923…FR-926, R9, SC-905). The Roles screen: the list's kind, members and permission count; the grouped,
 * searchable form with its locked permissions; ticking an action ticks the permission that shows its screen; every refused
 * change again as a forged update; and another organisation's role is not found.
 *
 * The rules of PF-M3's removed role-permissions page (T912) are here: the grantable list in catalogue order, an admin's limits
 * even where the owner is elsewhere, the Arabic page, revoked access on the next get and the next update, and a forged
 * foreign id.
 */
class RolesResourceTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;

    /** What the Agent role starts with. */
    private const AGENTS = ['inbox.reply', 'inbox.view'];

    private function owner(): User
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user, 'owner');

        return $this->openPanel($user, $this->tenant());
    }

    private function admin(): User
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user, 'admin');

        return $this->openPanel($user, $this->tenant());
    }

    private function superAdmin(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $user;
    }

    private function roleWith(array $keys, string $name): TenantRole
    {
        $event = app(RoleService::class)->create($this->tenant(), $this->superAdmin(), $name, $keys);

        return TenantRole::findOrFail($event->subject_id);
    }

    private function role(string $template, string $slug = 'injazedu'): TenantRole
    {
        return $this->startingRole($this->tenant($slug), $template);
    }

    /** @return list<string> */
    private function keys(TenantRole $role): array
    {
        $keys = TenantRoleCapability::where('role_id', $role->id)->pluck('capability_key')->all();
        sort($keys);

        return $keys;
    }

    public function test_the_list_shows_kind_active_members_and_permissions_with_starting_roles_first(): void
    {
        $custom = $this->roleWith(['alerts.view', 'incidents.view'], 'Reports');
        $archived = $this->roleWith([], 'Retired');
        app(RoleService::class)->archive($this->tenant(), $this->superAdmin(), $archived);
        $agent = $this->role('agent');
        $this->addMember($this->tenant(), User::factory()->create(), 'agent');
        $this->addMember($this->tenant(), User::factory()->create(), 'agent');
        $this->addMember($this->tenant(), User::factory()->create(), 'agent')->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail();
        $this->owner();

        Livewire::test(ListRoles::class)
            ->assertCanSeeTableRecords([$this->role('admin'), $agent, $this->role('owner'), $this->role('telegram_moderator'), $custom], inOrder: true)
            ->assertCanNotSeeTableRecords([$archived])
            ->assertTableColumnStateSet('active_members', 2, $agent)
            ->assertTableColumnStateSet('kind', 'Starting role', $agent)
            ->assertTableColumnStateSet('kind', 'Owner role', $this->role('owner'))
            ->assertTableColumnStateSet('kind', 'Custom role', $custom)
            // Amended by CM-M3 (2027-01-01), FR-1650: the Agent role starts with two permissions of the inbox, and keeps them below.
            ->assertTableColumnStateSet('permission_count', 2, $agent)
            ->assertTableColumnStateSet('permission_count', 2, $custom)
            ->assertTableColumnStateSet('permission_count', Capability::count(), $this->role('owner'))
            ->filterTable('state', 'archived')
            ->assertCanSeeTableRecords([$archived])
            ->assertCanNotSeeTableRecords([$custom, $agent]);
    }

    public function test_another_organisations_roles_are_not_listed_and_not_found(): void
    {
        $theirs = $this->role('agent', 'leakage-two');
        $event = app(RoleService::class)->create($this->tenant('leakage-two'), $this->superAdmin(), 'Theirs', ['alerts.view']);
        $custom = TenantRole::findOrFail($event->subject_id);
        $this->owner();

        Livewire::test(ListRoles::class)
            ->assertCanNotSeeTableRecords([$theirs, $custom])
            ->assertDontSee('Theirs');
        foreach ([$theirs, $custom] as $role) {
            $this->get("/admin/injazedu/roles/{$role->id}/edit")->assertNotFound();
        }
        $this->get('/admin/leakage-two/roles')->assertNotFound();
        $this->assertSame(['alerts.view'], $this->keys($custom));
    }

    public function test_the_form_is_grouped_searchable_and_selects_all_and_the_owner_hands_out_every_permission(): void
    {
        $this->owner();
        $page = Livewire::test(CreateRole::class);

        // Amended by DE-M1a (2026-12-25), FR-1126: the group Labelling is the eighth. By CM-M3 (2027-01-01), FR-1650: Inbox is the ninth.
        foreach (['attention', 'incidents', 'classification', 'alerts', 'groups', 'moderators', 'management', 'labelling', 'inbox'] as $group) {
            $page->assertFormFieldExists("permissions.{$group}", function (CheckboxList $field): bool {
                $this->assertTrue($field->isSearchable());
                $this->assertTrue($field->isBulkToggleable());
                $this->assertSame([], array_filter(
                    array_keys($field->getOptions()),
                    fn (string $key): bool => $field->isOptionDisabled($key, ''),
                ), 'the owner has nothing locked');

                return true;
            });
        }
        // Every real permission is offered once.
        $offered = [];
        foreach (['attention', 'incidents', 'classification', 'alerts', 'groups', 'moderators', 'management', 'labelling', 'inbox'] as $group) {
            $page->assertFormFieldExists("permissions.{$group}", function (CheckboxList $field) use (&$offered): bool {
                $offered = [...$offered, ...array_keys($field->getOptions())];

                return true;
            });
        }
        $this->assertEqualsCanonicalizing(\App\Support\Permission::keys(), array_values(array_intersect($offered, \App\Support\Permission::keys())));
    }

    public function test_an_admin_sees_the_management_permissions_and_those_they_lack_locked(): void
    {
        $this->admin();
        Livewire::test(CreateRole::class)->assertFormFieldExists('permissions.management', function (CheckboxList $field): bool {
            // Amended by PF-M3.2 (2026-12-24), EC-3: `audit.view` is the fourth.
            foreach (['members.manage', 'role_permissions.manage', 'security.manage', 'audit.view'] as $key) {
                $this->assertTrue($field->isOptionDisabled($key, ''), "{$key} is locked to an admin");
            }

            return true;
        })->assertFormFieldExists('permissions.attention', function (CheckboxList $field): bool {
            $this->assertFalse($field->isOptionDisabled('attention.view', ''));

            return true;
        });

        $this->signInWith(['role_permissions.manage', 'alerts.view']);
        Livewire::test(CreateRole::class)->assertFormFieldExists('permissions.alerts', function (CheckboxList $field): bool {
            $this->assertFalse($field->isOptionDisabled('alerts.view', ''));
            $this->assertTrue($field->isOptionDisabled('alerts.view', '') === false);
            $this->assertTrue($field->isOptionDisabled('alert_rules.view', ''), 'what they do not hold is locked');

            return true;
        });
    }

    public function test_ticking_an_action_ticks_the_permission_that_shows_its_screen(): void
    {
        $this->owner();
        $page = Livewire::test(CreateRole::class)
            ->set('data.permissions.incidents', ['incidents.resolve'])
            ->assertFormSet(function (array $state): void {
                $this->assertEqualsCanonicalizing(['incidents.view', 'incidents.resolve'], $state['permissions']['incidents']);
            })
            // An action in one group whose screen is in another.
            ->set('data.permissions.alerts', ['alert_destination.manage'])
            ->assertFormSet(function (array $state): void {
                $this->assertContains('telegram_groups.view', $state['permissions']['groups']);
                $this->assertContains('alert_destination.manage', $state['permissions']['alerts']);
                $this->assertContains('incidents.view', $state['permissions']['incidents'], 'the earlier ticks stay');
            });
        $this->assertNotNull($page);
    }

    public function test_the_owner_creates_a_role_from_the_form(): void
    {
        $owner = $this->owner();
        $last = AuditEvent::max('id') ?? 0;

        Livewire::test(CreateRole::class)
            ->fillForm(['name' => 'Reviewers', 'permissions' => ['incidents' => ['incidents.view', 'incidents.resolve'], 'management' => ['security.manage']]])
            ->call('create')
            ->assertHasNoFormErrors();

        $role = TenantRole::where('name', 'Reviewers')->sole();
        $this->assertSame($this->tenant()->id, $role->tenant_id);
        $this->assertSame(['incidents.resolve', 'incidents.view', 'security.manage'], $this->keys($role));
        $event = AuditEvent::where('id', '>', $last)->sole();
        $this->assertSame('role.created', $event->action);
        $this->assertSame($owner->id, $event->actor_user_id);
        $this->assertEquals(['added' => ['incidents.resolve', 'incidents.view', 'security.manage']], $event->metadata);
    }

    public function test_every_refused_create_comes_back_as_a_form_error_and_writes_nothing(): void
    {
        $this->roleWith([], 'Reports');
        $this->admin();
        $before = [TenantRole::count(), TenantRoleCapability::count(), AuditEvent::count()];

        // A taken name, a starting role's name, and a management permission an admin may not give.
        // A made-up key never reaches the service from this form: the form drops it. RoleServiceTest refuses it.
        foreach ([
            [['name' => 'reports', 'permissions' => []], 'data.name'],
            [['name' => 'Admin', 'permissions' => []], 'data.name'],
            [['name' => 'مسؤول', 'permissions' => []], 'data.name'],
            [['name' => 'Managers', 'permissions' => ['management' => ['members.manage']]], 'data.permissions'],
        ] as [$data, $error]) {
            Livewire::test(CreateRole::class)->fillForm($data)->call('create')->assertHasErrors([$error]);
        }

        $this->assertSame($before, [TenantRole::count(), TenantRoleCapability::count(), AuditEvent::count()]);
    }

    public function test_the_owner_edits_a_custom_role_and_a_starting_role_keeps_its_name(): void
    {
        $owner = $this->owner();
        $custom = $this->roleWith(['alerts.view'], 'Reports');
        $agent = $this->role('agent');
        $last = AuditEvent::max('id') ?? 0;

        Livewire::test(EditRole::class, ['record' => $custom->id])
            ->assertFormSet(['name' => 'Reports'])
            ->fillForm(['name' => 'Reports 2', 'permissions' => ['alerts' => ['alerts.view'], 'incidents' => ['incidents.view']]])
            ->call('save')->assertHasNoFormErrors();
        $this->assertSame('Reports 2', $custom->fresh()->name);
        $this->assertSame(['alerts.view', 'incidents.view'], $this->keys($custom));

        $page = Livewire::test(EditRole::class, ['record' => $agent->id]);
        $page->assertFormFieldIsDisabled('name')
            ->fillForm(['permissions' => ['alerts' => ['alerts.view']]])
            ->call('save')->assertHasNoFormErrors();
        $this->assertSame('Agent', $agent->fresh()->name);
        $this->assertSame(['alerts.view', ...self::AGENTS], $this->keys($agent));
        $this->assertSame(['role.changed', 'role.changed'], AuditEvent::where('id', '>', $last)->orderBy('id')->pluck('action')->all());
        $this->assertSame($owner->id, AuditEvent::where('id', '>', $last)->orderBy('id')->first()->actor_user_id);
    }

    public function test_the_admin_role_opens_read_only_for_an_admin_and_a_forged_save_is_refused(): void
    {
        $admin = $this->admin();
        $role = $this->role('admin');
        $before = $this->keys($role);
        $last = AuditEvent::max('id') ?? 0;
        $this->get("/admin/injazedu/roles/{$role->id}/edit")->assertOk()->assertSee(__('You cannot change the role you hold.'));

        $page = Livewire::test(EditRole::class, ['record' => $role->id])
            ->assertSee(__('You cannot change the role you hold.'))
            ->assertFormFieldIsDisabled('permissions.attention');
        $page->assertDontSee('Save changes');

        $page->call('save')->assertHasErrors(['data.name']);
        $this->assertSame($before, $this->keys($role));
        $this->assertSame($last, AuditEvent::max('id') ?? 0);
        $this->assertNotNull($admin);
    }

    public function test_an_admin_edits_the_agent_role_but_not_to_give_a_management_permission(): void
    {
        $this->admin();
        $agent = $this->role('agent');

        Livewire::test(EditRole::class, ['record' => $agent->id])->assertSee('Save changes')
            ->fillForm(['permissions' => ['alerts' => ['alerts.view']]])
            ->call('save')->assertHasNoFormErrors();
        $this->assertSame(['alerts.view', ...self::AGENTS], $this->keys($agent));

        Livewire::test(EditRole::class, ['record' => $agent->id])
            ->set('data.permissions.management', ['members.manage'])
            ->call('save')->assertHasErrors(['data.permissions']);
        $this->assertSame(['alerts.view', ...self::AGENTS], $this->keys($agent));
    }

    /** PF-M3.2 EC-3, G4: the form gives `audit.view` for the owner, and a forged tick by an admin is refused. */
    public function test_the_owner_ticks_the_audit_permission_and_an_admins_forged_tick_is_refused(): void
    {
        $agent = $this->role('agent');
        $this->admin();
        Livewire::test(EditRole::class, ['record' => $agent->id])
            ->set('data.permissions.management', ['audit.view'])
            ->call('save')->assertHasErrors(['data.permissions']);
        $this->assertSame(self::AGENTS, $this->keys($agent));

        $this->owner();
        Livewire::test(EditRole::class, ['record' => $agent->id])
            ->fillForm(['permissions' => ['management' => ['audit.view']]])
            ->call('save')->assertHasNoFormErrors();
        $this->assertSame(['audit.view', ...self::AGENTS], $this->keys($agent));

        // The role holds a management permission now, so an admin opens it read-only and cannot take it out.
        $this->admin();
        Livewire::test(EditRole::class, ['record' => $agent->id])
            ->set('data.permissions.management', [])
            ->call('save')->assertHasErrors();
        $this->assertSame(['audit.view', ...self::AGENTS], $this->keys($agent));
    }

    public function test_the_owner_role_opens_read_only_with_every_permission_ticked_for_everyone(): void
    {
        $role = $this->role('owner');
        foreach ([$this->owner(), $this->superAdmin()] as $user) {
            $this->openPanel($user, $this->tenant());
            $page = Livewire::test(EditRole::class, ['record' => $role->id])
                ->assertSee(__('The Owner role always holds every permission and cannot be changed.'))
                ->assertFormFieldIsDisabled('permissions.incidents');
            $page->assertDontSee('Save changes');
            $page->call('save')->assertHasErrors(['data.name']);
        }
        $this->assertSame([], $this->keys($role));
    }

    public function test_back_to_defaults_and_archive_are_offered_only_where_they_can_apply(): void
    {
        $custom = $this->roleWith(['alerts.view'], 'Reports');
        $managers = $this->roleWith(['members.manage'], 'Managers');
        $admin = $this->role('admin');
        $agent = $this->role('agent');
        $owner = $this->role('owner');

        $this->admin();
        $list = Livewire::test(ListRoles::class);
        $list->assertTableActionVisible('reset_role', $agent)
            ->assertTableActionHidden('reset_role', $admin)
            ->assertTableActionHidden('reset_role', $owner)
            ->assertTableActionHidden('reset_role', $custom)
            ->assertTableActionVisible('archive_role', $custom)
            ->assertTableActionHidden('archive_role', $managers)
            ->assertTableActionHidden('archive_role', $agent);

        $this->owner();
        Livewire::test(ListRoles::class)
            ->assertTableActionVisible('reset_role', $admin)
            ->assertTableActionVisible('archive_role', $managers)
            ->assertTableActionHidden('reset_role', $owner);
    }

    public function test_back_to_defaults_and_archive_work_from_the_list(): void
    {
        $this->owner();
        $agent = $this->role('agent');
        $custom = $this->roleWith(['alerts.view'], 'Reports');
        app(RoleService::class)->change($this->tenant(), $this->superAdmin(), $agent, 'Agent', ['alerts.view']);
        $last = AuditEvent::max('id') ?? 0;

        $list = Livewire::test(ListRoles::class)
            ->callTableAction('reset_role', $agent)
            ->assertNotified(__('The role is back to its defaults.'))
            ->callTableAction('reset_role', $agent)
            ->assertNotified(__('The role already holds its defaults.'))
            ->callTableAction('archive_role', $custom)
            ->assertNotified(__('Archived.'));

        $this->assertSame(self::AGENTS, $this->keys($agent));
        $this->assertNotNull($custom->fresh()->archived_at);
        $this->assertSame(['role.reset', 'role.archived'], AuditEvent::where('id', '>', $last)->orderBy('id')->pluck('action')->all());
        $list->assertCanNotSeeTableRecords([$custom]);
    }

    public function test_archiving_a_role_with_members_is_refused_with_their_number(): void
    {
        $this->owner();
        $role = $this->roleWith(['alerts.view'], 'Reports');
        foreach (range(1, 3) as $ignored) {
            $this->addMember($this->tenant(), User::factory()->create())->forceFill(['role_id' => $role->id])->saveOrFail();
        }
        $last = AuditEvent::max('id') ?? 0;

        Livewire::test(ListRoles::class)
            ->callTableAction('archive_role', $role)
            ->assertNotified(__('This role has :count active members. Move them to another role before archiving it.', ['count' => 3]));

        $this->assertNull($role->fresh()->archived_at);
        $this->assertSame($last, AuditEvent::max('id') ?? 0);
    }

    public function test_a_person_with_the_manage_permission_alone_can_use_the_screen_within_the_rules(): void
    {
        $agent = $this->role('agent');
        $custom = $this->roleWith(['alerts.view'], 'Reports');
        $this->signInWith(['role_permissions.manage']);

        Livewire::test(ListRoles::class)
            ->assertTableActionVisible('reset_role', $agent)
            ->assertTableActionVisible('archive_role', $custom)
            ->assertTableActionHidden('reset_role', $this->role('admin'));
        Livewire::test(CreateRole::class)
            ->fillForm(['name' => 'Empty', 'permissions' => []])->call('create')->assertHasNoFormErrors();
        Livewire::test(CreateRole::class)
            ->fillForm(['name' => 'Too much', 'permissions' => ['alerts' => ['alerts.view']]])->call('create')->assertHasErrors(['data.permissions']);
    }

    public function test_the_screen_needs_the_permission_and_a_revoked_person_is_refused_on_the_next_request(): void
    {
        $agent = User::factory()->create();
        $this->addMember($this->tenant(), $agent);
        $this->actingAs($agent)->get('/admin/injazedu/roles')->assertForbidden();
        $this->actingAs($agent)->get('/admin/injazedu/roles/create')->assertForbidden();

        $admin = $this->admin();
        $list = Livewire::test(ListRoles::class)->assertTableActionVisible('reset_role', $this->role('agent'));
        $this->get('/admin/injazedu/roles')->assertOk();
        $this->setRolePermission($this->tenant(), 'admin', 'role_permissions.manage', false);
        $this->nextRequest();

        $list->call('mountTableAction', 'reset_role', $this->role('agent')->id)->assertForbidden();
        $this->get('/admin/injazedu/roles')->assertForbidden();
        $this->get('/admin/injazedu/roles/create')->assertForbidden();
        $this->assertNotNull($admin);
    }

    public function test_a_forged_foreign_role_id_changes_nothing(): void
    {
        $theirs = $this->role('agent', 'leakage-two');
        $before = $this->keys($theirs);
        $this->owner();
        $list = Livewire::test(ListRoles::class);
        $events = AuditEvent::count();

        $list->call('mountTableAction', 'reset_role', $theirs->id)->assertActionNotMounted();
        $list->call('mountTableAction', 'archive_role', $theirs->id)->assertActionNotMounted();

        $this->assertSame($before, $this->keys($theirs));
        $this->assertNull($theirs->fresh()->archived_at);
        $this->assertSame($events, AuditEvent::count());
        Livewire::test(EditRole::class, ['record' => $theirs->id])->assertNotFound();
    }

    public function test_the_page_is_in_arabic_with_the_starting_role_names_translated_and_a_custom_name_as_typed(): void
    {
        $this->roleWith([], 'Reports');
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');

        $this->actingAs($owner)->withCookie('panel_locale', 'ar')->get('/admin/injazedu/roles')
            ->assertOk()->assertSee('dir="rtl"', false)
            ->assertSee('الأدوار')->assertSee('المالك')->assertSee('مسؤول')->assertSee('موظف')->assertSee('مشرف تيليجرام')
            ->assertSee('Reports');
        $this->actingAs($owner)->withCookie('panel_locale', 'ar')
            ->get('/admin/injazedu/roles/'.$this->role('agent')->id.'/edit')
            ->assertOk()->assertSee(__('Attention', [], 'ar'))->assertSee(__('See the Live attention queue', [], 'ar'))
            ->assertDontSee('See the Live attention queue');
    }

    public function test_the_menu_shows_roles_to_those_who_may_open_it(): void
    {
        $this->admin();

        $this->get('/admin/injazedu')->assertOk()->assertSee('/admin/injazedu/roles');
    }

    public function test_the_menu_hides_roles_from_those_who_may_not(): void
    {
        $this->signInWith(['members.manage']);

        $this->get('/admin/injazedu')->assertOk()->assertSee('/admin/injazedu/members')->assertDontSee('/admin/injazedu/roles');
    }

    private function nextRequest(): void
    {
        $this->app->instance('request', \Illuminate\Http\Request::create('/'));
    }
}
