<?php

namespace Tests\Feature;

use App\Models\AuditEvent;
use App\Models\Capability;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\TenantRole;
use App\Models\TenantRoleCapability;
use App\Models\User;
use App\Services\RoleRefused;
use App\Services\RoleService;
use App\Support\Permission;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use RuntimeException;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.1 T944 (R1–R8, R10, SC-905). Every allowed and refused role change, called on the service directly, with its audit
 * event. A refusal changes no row and writes no event. Roles hold their permissions as rows, and the audit keeps lists of
 * keys and never a role's name (N5).
 *
 * Rules that PF-M3's removed role-permission tests held (T912), and where each is tested now:
 *  - repeating a value writes nothing: `test_a_change_that_changes_nothing_writes_nothing`;
 *  - the owner, admin and governance boundaries hold on a direct call: the admin, owner and management tests (R5, R6);
 *  - "back to defaults" counts only changed rows and leaves other roles and organisations alone:
 *    `test_back_to_defaults_touches_only_its_role_and_lists_only_what_changed`;
 *  - an audit failure rolls the change back: `test_an_audit_failure_rolls_back_the_role_change`;
 *  - a revoked manager is refused on the next call: `test_two_editors_at_once_the_second_is_checked_against_what_is_true_then`;
 *  - the database refusing direct inserts and invalid pairs is in the revision's own tests (Phases 1–2);
 *  - the page rules (grantable list, Arabic page, revoked access on get and update, forged foreign id) are in
 *    `RolesResourceTest`, and the leakage case in `LeakageApplicationTest`.
 */
class RoleServiceTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;

    // Amended by CM-M3 (2027-01-01), FR-1650: the Agent role starts with two permissions of the inbox. It had none.
    private const AGENT_DEFAULTS = ['inbox.reply', 'inbox.view'];

    private const TELEGRAM_MODERATOR_DEFAULTS = [
        'alerts.view', 'attention.manage', 'attention.view', 'incidents.acknowledge', 'incidents.close_false_positive',
        'incidents.open', 'incidents.resolve', 'incidents.view', 'possible_violations.view',
    ];

    private RoleService $service;

    private Tenant $tenant;

    private User $owner;

    private User $admin;

    private int $lastEvent;

    protected function setUp(): void
    {
        parent::setUp();
        $this->service = app(RoleService::class);
        $this->tenant = $this->tenant();
        $this->owner = User::factory()->create();
        $this->addMember($this->tenant, $this->owner, 'owner');
        $this->admin = User::factory()->create();
        $this->addMember($this->tenant, $this->admin, 'admin');
        $this->lastEvent = AuditEvent::max('id') ?? 0;
    }

    private function role(string $template, ?Tenant $tenant = null): TenantRole
    {
        return $this->startingRole($tenant ?? $this->tenant, $template);
    }

    /** @return list<string> */
    private function keys(TenantRole $role): array
    {
        $keys = TenantRoleCapability::where('role_id', $role->id)->pluck('capability_key')->all();
        sort($keys);

        return $keys;
    }

    private function custom(string $name, array $keys, ?User $by = null): TenantRole
    {
        $event = $this->service->create($this->tenant, $by ?? $this->owner, $name, $keys);
        $this->lastEvent = $event->id;

        return TenantRole::findOrFail($event->subject_id);
    }

    /** A member whose role holds exactly these permissions, and may manage roles. */
    private function manager(array $keys = []): User
    {
        $user = $this->signInWith(['role_permissions.manage', ...$keys]);
        $this->lastEvent = AuditEvent::max('id') ?? 0;

        return $user;
    }

    private function superAdmin(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $user;
    }

    private function event(string $action, TenantRole $role): AuditEvent
    {
        $event = AuditEvent::where('id', '>', $this->lastEvent)->sole();
        $this->lastEvent = $event->id;
        $this->assertSame($action, $event->action);
        $this->assertSame($this->tenant->id, $event->tenant_id);
        $this->assertSame('user', $event->actor_kind);
        $this->assertSame('role', $event->subject_type);
        $this->assertSame($role->id, $event->subject_id);

        return $event;
    }

    /** A refusal changes no role row and no permission row, and writes no event. */
    private function assertRefused(callable $attempt, ?string $field = null): RoleRefused
    {
        $roles = TenantRole::orderBy('id')->get()->toArray();
        $grants = TenantRoleCapability::orderBy('id')->get()->toArray();
        try {
            $attempt();
            $this->fail('The role change was accepted.');
        } catch (RoleRefused $refused) {
            $this->assertEquals($roles, TenantRole::orderBy('id')->get()->toArray());
            $this->assertEquals($grants, TenantRoleCapability::orderBy('id')->get()->toArray());
            $this->assertFalse(AuditEvent::where('id', '>', $this->lastEvent)->exists());
            if ($field !== null) {
                $this->assertSame($field, $refused->field);
            }

            return $refused;
        }
    }

    public function test_the_owner_creates_a_role_and_the_event_lists_its_keys(): void
    {
        $event = $this->service->create($this->tenant, $this->owner, '  Reviewer ', ['incidents.view', 'alerts.view', 'incidents.view']);

        $role = TenantRole::findOrFail($event->subject_id);
        $this->assertSame('Reviewer', $role->name);
        $this->assertNull($role->template);
        $this->assertSame($this->tenant->id, $role->tenant_id);
        $this->assertSame($this->owner->id, $role->created_by_user_id);
        $this->assertSame(['alerts.view', 'incidents.view'], $this->keys($role));
        $this->assertSame([$this->owner->id], TenantRoleCapability::where('role_id', $role->id)->pluck('granted_by_user_id')->unique()->all());
        $this->assertSame('role.created', $event->action);
        $this->assertSame($this->owner->id, $event->actor_user_id);
        $this->assertEquals(['added' => ['alerts.view', 'incidents.view']], $event->metadata);
    }

    public function test_an_admin_creates_a_role_without_a_management_permission_and_may_not_give_one(): void
    {
        $role = $this->custom('Reports', ['alerts.view', 'incidents.view'], $this->admin);
        $this->assertSame($this->admin->id, $role->created_by_user_id);

        foreach (['members.manage', 'role_permissions.manage', 'security.manage'] as $key) {
            $this->assertRefused(fn () => $this->service->create($this->tenant, $this->admin, 'Managers', [$key]), 'permissions');
            $this->custom('Managers '.$key, [$key], $this->owner);
        }
    }

    public function test_a_super_admin_creates_a_role_in_any_organisation(): void
    {
        $second = $this->tenant('leakage-two');
        $event = $this->service->create($second, $this->superAdmin(), 'Auditors', ['security.manage', 'members.manage']);

        $role = TenantRole::findOrFail($event->subject_id);
        $this->assertSame($second->id, $role->tenant_id);
        $this->assertSame(['members.manage', 'security.manage'], $this->keys($role));
    }

    public function test_a_person_without_the_manage_permission_changes_nothing(): void
    {
        $viewer = $this->signInWith(['incidents.view']);
        $agent = $this->role('agent');
        $custom = $this->custom('Reports', ['alerts.view']);

        $this->assertRefused(fn () => $this->service->create($this->tenant, $viewer, 'Mine', []));
        $this->assertRefused(fn () => $this->service->change($this->tenant, $viewer, $custom, 'Reports', ['incidents.view']));
        $this->assertRefused(fn () => $this->service->reset($this->tenant, $viewer, $agent));
        $this->assertRefused(fn () => $this->service->archive($this->tenant, $viewer, $custom));
    }

    public function test_a_name_is_trimmed_short_unique_among_active_roles_and_not_a_starting_roles(): void
    {
        $this->custom('Reports', []);

        $this->assertRefused(fn () => $this->service->create($this->tenant, $this->owner, 'reports', []), 'name');
        $this->assertRefused(fn () => $this->service->create($this->tenant, $this->owner, "  \t ", []), 'name');
        $this->assertRefused(fn () => $this->service->create($this->tenant, $this->owner, str_repeat('ب', 61), []), 'name');
        foreach (['Owner', 'admin', 'AGENT', 'telegram moderator', 'المالك', 'مسؤول', 'موظف', 'مشرف تيليجرام'] as $name) {
            $this->assertRefused(fn () => $this->service->create($this->tenant, $this->owner, $name, []), 'name');
        }
        $this->custom(str_repeat('ب', 60), []);

        // The same name in another organisation is a different role.
        $this->service->create($this->tenant('leakage-two'), $this->superAdmin(), 'Reports', []);
    }

    public function test_an_unknown_key_is_refused_and_so_is_an_owner_row(): void
    {
        $this->assertRefused(fn () => $this->service->create($this->tenant, $this->owner, 'Odd', ['made.up']), 'permissions');
        $this->assertRefused(fn () => $this->service->create($this->tenant, $this->owner, 'Odd', ['incidents.view', 'Incidents.View']), 'permissions');
        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->owner, $this->role('owner'), 'Owner', ['alerts.view']));
        $this->assertSame([], $this->keys($this->role('owner')), 'The Owner role has no rows (data-model §6).');
    }

    public function test_changing_a_role_writes_the_added_and_removed_keys_and_the_rename(): void
    {
        $role = $this->custom('Reports', ['alerts.view', 'incidents.view']);

        $event = $this->service->change($this->tenant, $this->admin, $role, 'Reports and more', ['incidents.view', 'attention.view']);

        $this->assertSame('Reports and more', $role->fresh()->name);
        $this->assertSame(['attention.view', 'incidents.view'], $this->keys($role));
        $this->assertEquals(['added' => ['attention.view'], 'removed' => ['alerts.view'], 'renamed' => true], $this->event('role.changed', $role)->metadata);
        $this->assertSame($this->admin->id, $event->actor_user_id);

        $this->service->change($this->tenant, $this->admin, $role, 'Reports and more', ['incidents.view', 'attention.view', 'alerts.view']);
        $this->assertEquals(['added' => ['alerts.view'], 'removed' => [], 'renamed' => false], $this->event('role.changed', $role)->metadata);
    }

    public function test_a_change_that_changes_nothing_writes_nothing(): void
    {
        $role = $this->custom('Reports', ['alerts.view']);

        $this->assertNull($this->service->change($this->tenant, $this->admin, $role, 'Reports', ['alerts.view']));
        $this->assertNull($this->service->reset($this->tenant, $this->admin, $this->role('agent')));
        $this->assertFalse(AuditEvent::where('id', '>', $this->lastEvent)->exists());
    }

    public function test_a_starting_role_is_edited_but_keeps_its_name_and_cannot_be_archived(): void
    {
        $agent = $this->role('agent');

        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->admin, $agent, 'Support', []), 'name');
        $this->service->change($this->tenant, $this->admin, $agent, 'Agent', ['alerts.view']);
        $this->assertSame(['alerts.view'], $this->keys($agent));
        $this->lastEvent = AuditEvent::max('id');

        foreach (['admin', 'agent', 'telegram_moderator', 'owner'] as $template) {
            $this->assertRefused(fn () => $this->service->archive($this->tenant, $this->owner, $this->role($template)));
        }
    }

    public function test_the_owner_role_cannot_be_changed_reset_or_archived_by_anyone(): void
    {
        $role = $this->role('owner');
        $super = $this->superAdmin();

        foreach ([$this->owner, $this->admin, $super] as $actor) {
            $this->assertRefused(fn () => $this->service->change($this->tenant, $actor, $role, 'Owner', ['alerts.view']));
            $this->assertRefused(fn () => $this->service->reset($this->tenant, $actor, $role));
            $this->assertRefused(fn () => $this->service->archive($this->tenant, $actor, $role));
        }
    }

    public function test_an_admin_cannot_edit_reset_or_archive_the_admin_role_they_hold(): void
    {
        $admin = $this->role('admin');

        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->admin, $admin, 'Admin', ['alerts.view']));
        $this->assertRefused(fn () => $this->service->reset($this->tenant, $this->admin, $admin));
        $this->assertRefused(fn () => $this->service->archive($this->tenant, $this->admin, $admin));
    }

    public function test_even_an_admin_who_does_not_hold_a_role_with_management_permissions_may_not_touch_it(): void
    {
        $other = User::factory()->create();
        $this->addMember($this->tenant, $other, 'agent');
        $managers = $this->custom('Managers', ['members.manage']);
        $viewers = $this->custom('Viewers', ['alerts.view']);

        // R5: a role that holds a management permission, edited, reset or archived.
        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->admin, $managers, 'Managers', ['members.manage', 'alerts.view']), null);
        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->admin, $managers, 'Team leads', ['members.manage']));
        $this->assertRefused(fn () => $this->service->archive($this->tenant, $this->admin, $managers));
        $this->assertRefused(fn () => $this->service->reset($this->tenant, $this->admin, $this->role('admin')));
        // R5: adding or removing one.
        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->admin, $viewers, 'Viewers', ['alerts.view', 'security.manage']), 'permissions');
        // The owner and a super admin may.
        $this->service->change($this->tenant, $this->owner, $managers, 'Team leads', ['members.manage', 'alerts.view']);
        $this->service->change($this->tenant, $this->superAdmin(), $viewers, 'Viewers', ['alerts.view', 'security.manage']);
        $this->service->archive($this->tenant, $this->owner, $managers);
    }

    /** PF-M3.2 EC-3: `audit.view` follows R5 like the other three, on a direct call. */
    public function test_only_the_owner_or_a_super_admin_gives_or_takes_the_audit_permission(): void
    {
        $viewers = $this->custom('Viewers', ['alerts.view']);
        $this->assertRefused(fn () => $this->service->create($this->tenant, $this->admin, 'Auditors', ['audit.view']), 'permissions');
        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->admin, $viewers, 'Viewers', ['alerts.view', 'audit.view']), 'permissions');

        $this->service->change($this->tenant, $this->owner, $viewers, 'Viewers', ['alerts.view', 'audit.view']);
        $this->assertSame(['alerts.view', 'audit.view'], $this->keys($viewers));
        $this->lastEvent = AuditEvent::max('id');
        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->admin, $viewers, 'Viewers', ['alerts.view']));
        $this->service->change($this->tenant, $this->superAdmin(), $viewers, 'Viewers', ['alerts.view']);
        $this->assertSame(['alerts.view'], $this->keys($viewers));
    }

    /** PF-M4b A1: `channels.manage` follows R5 too, and an Admin role holds it from the start. */
    public function test_only_the_owner_or_a_super_admin_gives_or_takes_the_channels_permission(): void
    {
        $this->assertContains('channels.manage', $this->keys($this->role('admin')));
        $this->assertRefused(fn () => $this->service->create($this->tenant, $this->admin, 'Channels', ['channels.manage']), 'permissions');
        $role = $this->custom('Channels', ['channels.manage'], $this->owner);
        $this->lastEvent = AuditEvent::max('id');
        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->admin, $role, 'Channels', ['alerts.view']));
        $this->service->change($this->tenant, $this->superAdmin(), $role, 'Channels', ['alerts.view']);
        $this->assertSame(['alerts.view'], $this->keys($role));
    }

    /** DE-M1a FR-1126: an ordinary pair, so an admin may give labelling to a role, and take it back. */
    public function test_an_admin_gives_labelling_to_a_role(): void
    {
        $labellers = $this->custom('Labellers', ['labels.create'], $this->admin);
        $this->assertSame(['labels.create'], $this->keys($labellers));
        $this->service->change($this->tenant, $this->admin, $labellers, 'Labellers', ['labels.create', 'label_rounds.manage']);
        $this->assertSame(['label_rounds.manage', 'labels.create'], $this->keys($labellers));
        $this->service->change($this->tenant, $this->admin, $labellers, 'Labellers', ['label_rounds.manage']);
        $this->assertSame(['label_rounds.manage'], $this->keys($labellers));
    }

    public function test_the_owner_edits_the_admin_role_and_back_to_defaults_restores_it(): void
    {
        $admin = $this->role('admin');
        $defaults = $this->keys($admin);
        $this->assertSame(Permission::keys(), array_values(array_intersect(Permission::keys(), $defaults)), 'FR-920, FR-1023, FR-1126, FR-1650: the Admin holds all of them.');

        $this->service->change($this->tenant, $this->owner, $admin, 'Admin', array_values(array_diff($defaults, ['alerts.view', 'security.manage'])));
        $this->assertNotSame($defaults, $this->keys($admin));
        $this->lastEvent = AuditEvent::max('id');

        $event = $this->service->reset($this->tenant, $this->owner, $admin);

        $this->assertSame($defaults, $this->keys($admin));
        $this->assertSame('role.reset', $event->action);
        $this->assertEquals(['added' => ['alerts.view', 'security.manage'], 'removed' => []], $event->metadata);
    }

    public function test_back_to_defaults_gives_each_starting_role_exactly_the_fr_920_table(): void
    {
        $agent = $this->role('agent');
        $moderator = $this->role('telegram_moderator');
        $this->service->change($this->tenant, $this->admin, $agent, 'Agent', ['alerts.view', 'incidents.view']);
        $this->service->change($this->tenant, $this->admin, $moderator, 'Telegram moderator', ['moderators.manage', 'attention.view']);

        $this->service->reset($this->tenant, $this->admin, $agent);
        $event = $this->service->reset($this->tenant, $this->admin, $moderator);

        $this->assertSame(self::AGENT_DEFAULTS, $this->keys($agent));
        $this->assertSame(self::TELEGRAM_MODERATOR_DEFAULTS, $this->keys($moderator));
        $this->assertEquals(
            ['added' => array_values(array_diff(self::TELEGRAM_MODERATOR_DEFAULTS, ['attention.view'])), 'removed' => ['moderators.manage']],
            $event->metadata,
        );
        $this->assertSame(
            self::TELEGRAM_MODERATOR_DEFAULTS,
            DB::table('capability_roles')->where('role', 'telegram_moderator')->where('default_granted', true)->orderBy('capability_key')->pluck('capability_key')->all(),
            'the database default is the same table',
        );
    }

    public function test_back_to_defaults_touches_only_its_role_and_lists_only_what_changed(): void
    {
        $other = $this->tenant('leakage-two');
        $theirs = $this->role('telegram_moderator', $other);
        $mine = $this->role('telegram_moderator');
        $agent = $this->role('agent');
        $custom = $this->custom('Reports', ['alerts.view']);
        $this->service->change($this->tenant, $this->admin, $mine, 'Telegram moderator', array_values(array_diff($this->keys($mine), ['alerts.view'])));
        $this->service->change($this->tenant, $this->admin, $agent, 'Agent', ['incidents.view']);
        $kept = TenantRoleCapability::where('role_id', $mine->id)->orderBy('id')->pluck('id')->all();
        $others = [$this->keys($theirs), $this->keys($agent), $this->keys($custom)];
        $this->lastEvent = AuditEvent::max('id');

        $event = $this->service->reset($this->tenant, $this->admin, $mine);

        $this->assertSame(self::TELEGRAM_MODERATOR_DEFAULTS, $this->keys($mine));
        $this->assertEquals(['added' => ['alerts.view'], 'removed' => []], $event->metadata);
        $this->assertSame($kept, TenantRoleCapability::where('role_id', $mine->id)->whereIn('id', $kept)->orderBy('id')->pluck('id')->all(), 'unchanged rows stay');
        $this->assertSame($others, [$this->keys($theirs), $this->keys($agent), $this->keys($custom)]);
    }

    public function test_an_audit_failure_rolls_back_the_role_change(): void
    {
        $role = $this->custom('Reports', ['alerts.view']);
        AuditEvent::creating(static fn () => throw new RuntimeException('Audit unavailable'));

        foreach ([
            fn () => $this->service->change($this->tenant, $this->owner, $role, 'Renamed', ['incidents.view']),
            fn () => $this->service->archive($this->tenant, $this->owner, $role),
            fn () => $this->service->create($this->tenant, $this->owner, 'New one', ['alerts.view']),
        ] as $attempt) {
            try {
                $attempt();
                $this->fail('Expected audit failure.');
            } catch (RuntimeException $e) {
                $this->assertSame('Audit unavailable', $e->getMessage());
            }
        }

        $this->assertSame('Reports', $role->fresh()->name);
        $this->assertNull($role->fresh()->archived_at);
        $this->assertSame(['alerts.view'], $this->keys($role));
        $this->assertFalse(TenantRole::where('name', 'New one')->exists());
    }

    public function test_only_a_starting_role_has_defaults(): void
    {
        $custom = $this->custom('Reports', []);

        $this->assertRefused(fn () => $this->service->reset($this->tenant, $this->owner, $custom));
    }

    public function test_a_person_changes_only_what_they_hold(): void
    {
        $limited = $this->manager(['alerts.view', 'incidents.view']);
        // Amended by CM-M3 (2027-01-01), FR-1650: the Agent role starts with permissions that this person lacks, so it is emptied first.
        $agent = $this->role('agent');
        $this->service->change($this->tenant, $this->owner, $agent, 'Agent', []);
        $custom = $this->custom('Reports', ['attention.view']);

        // Adding what they lack, removing what they lack, and creating with what they lack (R4).
        $this->assertRefused(fn () => $this->service->change($this->tenant, $limited, $agent, 'Agent', ['attention.view']), 'permissions');
        $this->assertRefused(fn () => $this->service->change($this->tenant, $limited, $custom, 'Reports', []), 'permissions');
        $this->assertRefused(fn () => $this->service->create($this->tenant, $limited, 'More', ['alerts.view', 'attention.manage']), 'permissions');

        // What they hold, they may add and remove, and rename.
        $this->service->change($this->tenant, $limited, $agent, 'Agent', ['alerts.view', 'incidents.view']);
        $this->assertSame(['alerts.view', 'incidents.view'], $this->keys($agent));
        $this->service->change($this->tenant, $limited, $agent, 'Agent', ['incidents.view']);
        $this->assertSame(['incidents.view'], $this->keys($agent));
        $this->service->change($this->tenant, $limited, $custom, 'Reports 2', ['attention.view', 'alerts.view']);
        $this->service->create($this->tenant, $limited, 'Mine', ['incidents.view']);
        $this->assertSame($limited->id, TenantRole::where('name', 'Mine')->sole()->created_by_user_id);
    }

    public function test_nobody_edits_the_role_they_hold_except_a_super_admin(): void
    {
        $limited = $this->manager(['alerts.view']);
        $own = $limited->memberships()->where('status', 'active')->sole()->tenantRole;

        $this->assertRefused(fn () => $this->service->change($this->tenant, $limited, $own, $own->name, ['role_permissions.manage']));
        $this->assertRefused(fn () => $this->service->change($this->tenant, $limited, $own, 'Renamed', ['role_permissions.manage', 'alerts.view']));
        $this->assertRefused(fn () => $this->service->archive($this->tenant, $limited, $own));
        // The owner is not stopped by what someone else holds.
        $this->service->change($this->tenant, $this->owner, $own, $own->name, ['role_permissions.manage', 'alerts.view', 'incidents.view']);

        // A super admin who is also a member may edit the role they hold.
        $super = $this->superAdmin();
        $mine = $this->custom('Mine', ['alerts.view']);
        TenantMembership::withoutEvents(fn () => TenantMembership::forceCreate([
            'tenant_id' => $this->tenant->id, 'user_id' => $super->id, 'role_id' => $mine->id, 'status' => 'active',
        ]));
        $this->service->change($this->tenant, $super, $mine, 'Mine', ['alerts.view', 'incidents.view']);
        $this->assertSame(['alerts.view', 'incidents.view'], $this->keys($mine));
    }

    public function test_a_role_with_active_members_is_not_archived_and_the_refusal_says_how_many(): void
    {
        $role = $this->custom('Reports', ['alerts.view']);
        $one = $this->addMember($this->tenant, User::factory()->create());
        $two = $this->addMember($this->tenant, User::factory()->create());
        foreach ([$one, $two] as $member) {
            $member->forceFill(['role_id' => $role->id])->saveOrFail();
        }

        $refused = $this->assertRefused(fn () => $this->service->archive($this->tenant, $this->owner, $role));
        $this->assertStringContainsString('2', $refused->getMessage());
        $this->assertNull($role->fresh()->archived_at);

        $one->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail();
        $refused = $this->assertRefused(fn () => $this->service->archive($this->tenant, $this->owner, $role));
        $this->assertStringContainsString('1', $refused->getMessage());
    }

    public function test_an_archived_role_is_closed_keeps_its_name_on_old_memberships_and_frees_its_name(): void
    {
        $role = $this->custom('Reports', ['alerts.view']);
        $member = $this->addMember($this->tenant, User::factory()->create());
        $member->forceFill(['role_id' => $role->id])->saveOrFail();
        $member->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail();

        $event = $this->service->archive($this->tenant, $this->owner, $role);
        $this->lastEvent = $event->id;

        $this->assertNotNull($role->fresh()->archived_at);
        $this->assertSame('role.archived', $event->action);
        $this->assertEquals([], $event->metadata);
        $this->assertSame('Reports', $member->fresh()->tenantRole->name, 'FR-929: the old membership still names its role.');
        $this->assertRefused(fn () => $this->service->change($this->tenant, $this->owner, $role, 'Reports', []));
        $this->assertRefused(fn () => $this->service->reset($this->tenant, $this->owner, $role));
        $this->assertRefused(fn () => $this->service->archive($this->tenant, $this->owner, $role));
        $this->service->create($this->tenant, $this->owner, 'reports', ['alerts.view']);
    }

    public function test_a_role_of_another_organisation_is_answered_as_if_it_did_not_exist(): void
    {
        $foreign = $this->role('agent', $this->tenant('leakage-two'));
        $custom = $this->service->create($this->tenant('leakage-two'), $this->superAdmin(), 'Theirs', ['alerts.view']);
        $theirs = TenantRole::findOrFail($custom->subject_id);
        $this->lastEvent = $custom->id;

        foreach ([$foreign, $theirs] as $role) {
            $refused = $this->assertRefused(fn () => $this->service->change($this->tenant, $this->owner, $role, $role->name, ['alerts.view']));
            $this->assertSame(__('This role does not exist.'), $refused->getMessage());
            $this->assertRefused(fn () => $this->service->archive($this->tenant, $this->owner, $role));
            $this->assertRefused(fn () => $this->service->reset($this->tenant, $this->owner, $role));
        }
    }

    public function test_two_editors_at_once_the_second_is_checked_against_what_is_true_then(): void
    {
        $limited = $this->manager(['alerts.view', 'incidents.view']);
        $agent = $this->role('agent');
        $stale = TenantRole::findOrFail($agent->id);

        // Editor one adds a key. Editor two still holds the page from before and sends their own full list.
        $this->service->change($this->tenant, $this->owner, $agent, 'Agent', ['incidents.view']);
        $this->lastEvent = AuditEvent::max('id');
        $event = $this->service->change($this->tenant, $this->admin, $stale, 'Agent', ['alerts.view']);

        $this->assertSame(['alerts.view'], $this->keys($agent));
        $this->assertEquals(['added' => ['alerts.view'], 'removed' => ['incidents.view'], 'renamed' => false], $event->metadata);

        // The limited editor loses what they held between opening the form and saving. The old answer is not reused.
        $this->assertSame(['alerts.view', 'incidents.view', 'role_permissions.manage'], collect($limited->capabilitiesIn($this->tenant))->sort()->values()->all());
        $own = $limited->memberships()->where('status', 'active')->sole()->tenantRole;
        $this->service->change($this->tenant, $this->owner, $own, $own->name, ['role_permissions.manage', 'alerts.view']);
        $this->lastEvent = AuditEvent::max('id');
        $this->assertRefused(fn () => $this->service->change($this->tenant, $limited, $agent, 'Agent', ['alerts.view', 'incidents.view']), 'permissions');
    }

    public function test_every_key_in_an_event_is_a_registered_permission_and_no_name_reaches_the_audit(): void
    {
        $registered = Capability::pluck('key')->all();
        $this->custom('Sensitive Team Name', ['alerts.view', 'incidents.view']);
        $role = TenantRole::where('name', 'Sensitive Team Name')->sole();
        $this->service->change($this->tenant, $this->owner, $role, 'Another Secret Name', ['alerts.view']);
        $this->service->archive($this->tenant, $this->owner, $role);

        $events = AuditEvent::where('subject_type', 'role')->where('subject_id', $role->id)->get();
        $this->assertCount(3, $events);
        foreach ($events as $event) {
            $text = json_encode($event->metadata, JSON_UNESCAPED_UNICODE);
            $this->assertStringNotContainsString('Secret', $text);
            $this->assertStringNotContainsString('Sensitive', $text);
            foreach (['added', 'removed'] as $list) {
                foreach ($event->metadata->{$list} ?? [] as $key) {
                    $this->assertContains($key, $registered);
                }
            }
        }
    }
}
