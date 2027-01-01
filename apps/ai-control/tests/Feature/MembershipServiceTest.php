<?php

namespace Tests\Feature;

use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\User;
use App\Models\TenantRole;
use App\Services\MembershipService;
use App\Services\RoleService;
use App\Support\Audit;
use DomainException;
use Illuminate\Database\UniqueConstraintViolationException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Hash;
use InvalidArgumentException;
use RuntimeException;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * Amended by PF-M3.1 (2026-12-20), FR-953 and data-model §15: audit metadata names roles by id
 * (`role_id`, `from_role_id`, `to_role_id`). Every other assertion is unchanged.
 *
 * Amended by PF-M3.1 (2026-12-20), N6. The factory now defaults to an ordinary account.
 *
 * Extended by PF-M3.1 (2026-12-20), T943, FR-930, B4: a super admin names the first owner and transfers ownership.
 *
 * Amended by PF-M3.1 (2026-12-20), FR-953, D-PF-80 and data-model §15: a role's permissions are audited as the lists
 * `added` and `removed`, not one `capability` key at a time. The assertion is the same: only registered keys pass.
 *
 * Extended by PF-M3.1 (2026-12-20), T946, FR-927, FR-929, B2–B4, SC-905: a role is given by id or by a starting role's name;
 * assigning, changing and ending are refused when the role holds more than the person does; an archived role, the Owner
 * and another organisation's role are never assigned.
 */
class MembershipServiceTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;
    use UsesTenancyFixtures;

    private MembershipService $service;

    private Tenant $tenant;

    private User $admin;

    private int $lastEvent;

    protected function setUp(): void
    {
        parent::setUp();
        $this->service = app(MembershipService::class);
        $this->tenant = $this->tenant();
        $this->admin = User::factory()->create();
        $this->addMember($this->tenant, $this->admin, 'admin');
        $this->lastEvent = AuditEvent::max('id') ?? 0;
    }

    private function assertEvent(string $action, User $actor, TenantMembership $subject, array $metadata): void
    {
        $event = AuditEvent::where('id', '>', $this->lastEvent)->sole();
        $this->lastEvent = $event->id;
        $this->assertSame($action, $event->action);
        $this->assertSame($this->tenant->id, $event->tenant_id);
        $this->assertSame('user', $event->actor_kind);
        $this->assertSame($actor->id, $event->actor_user_id);
        $this->assertSame('membership', $event->subject_type);
        $this->assertSame($subject->id, $event->subject_id);
        $this->assertNotNull($event->occurred_at);
        $this->assertEquals($metadata, $event->metadata);
    }

    private function assertRefused(callable $attempt): void
    {
        $before = $this->tenant->memberships()->orderBy('id')->get()->toArray();
        try {
            $attempt();
            $this->fail('Membership change was accepted.');
        } catch (DomainException) {
            $this->assertSame($before, $this->tenant->memberships()->orderBy('id')->get()->toArray());
            $this->assertFalse(AuditEvent::where('id', '>', $this->lastEvent)->exists());
        }
    }

    public function test_new_account_is_a_non_operator_and_duplicate_membership_is_refused(): void
    {
        $email = fake()->unique()->safeEmail();
        $password = bin2hex(random_bytes(16));
        $this->service->addMember($this->tenant, $this->admin, $email, 'agent', 'New member', $password);

        $user = User::where('email', $email)->sole();
        $this->assertSame('New member', $user->name);
        $this->assertFalse($user->is_panel_operator);
        $this->assertTrue(Hash::check($password, $user->password));
        $row = $this->tenant->memberships()->whereBelongsTo($user, 'user')->sole();
        $this->assertSame('active', $row->status);
        $this->assertSame('agent', $row->role);
        $this->assertSame($this->admin->id, $row->created_by_user_id);
        // Amended by PF-M3.2 (2026-12-24), FR-1021: the new account has its own event, before the membership's.
        $created = AuditEvent::where('id', '>', $this->lastEvent)->orderBy('id')->first();
        $this->assertSame(['user.created', null, $user->id], [$created->action, $created->tenant_id, $created->subject_id]);
        $this->lastEvent = $created->id;
        $this->assertEvent('membership.created', $this->admin, $row, ['user_id' => $user->id, 'role_id' => $this->startingRole($this->tenant, 'agent')->id]);
        $this->assertRefused(fn () => $this->service->addMember($this->tenant, $this->admin, $email, 'admin'));
    }

    public function test_existing_account_is_untouched_including_encrypted_credentials(): void
    {
        $user = User::factory()->create(['app_authentication_recovery_codes' => [bin2hex(random_bytes(8))]]);
        $before = $user->fresh()->getRawOriginal();
        $this->service->addMember($this->tenant, $this->admin, $user->email, 'admin', 'Ignored', bin2hex(random_bytes(16)));

        $this->assertTrue($before === $user->fresh()->getRawOriginal());
        $row = $this->tenant->memberships()->whereBelongsTo($user, 'user')->sole();
        $this->assertSame('admin', $row->role);
        $this->assertEvent('membership.created', $this->admin, $row, ['user_id' => $user->id, 'role_id' => $this->startingRole($this->tenant, 'admin')->id]);
    }

    public function test_role_change_and_end_keep_history_and_refuse_stale_records(): void
    {
        $user = User::factory()->create();
        $old = $this->addMember($this->tenant, $user);
        $this->service->changeRole($this->tenant, $this->admin, $old, 'admin');
        $this->assertEnded($old, 'agent', $this->admin);
        $new = $user->memberships()->where('status', 'active')->sole();
        $this->assertSame('admin', $new->role);
        $this->assertSame($this->admin->id, $new->created_by_user_id);
        $this->assertEvent('membership.role_changed', $this->admin, $new, [
            'user_id' => $user->id, 'from_role_id' => $this->startingRole($this->tenant, 'agent')->id,
            'to_role_id' => $this->startingRole($this->tenant, 'admin')->id, 'ended_membership_id' => $old->id,
        ]);
        $this->assertRefused(fn () => $this->service->end($this->tenant, $this->admin, $old));

        $this->service->end($this->tenant, $this->admin, $new);
        $this->assertEnded($new, 'admin', $this->admin);
        $this->assertFalse($user->memberships()->where('status', 'active')->exists());
        $this->assertEvent('membership.ended', $this->admin, $new, ['user_id' => $user->id, 'role_id' => $this->startingRole($this->tenant, 'admin')->id]);
    }

    private function assertEnded(TenantMembership $row, string $role, User $actor): void
    {
        $saved = $row->fresh();
        $this->assertSame('ended', $saved->status);
        $this->assertSame($role, $saved->role);
        $this->assertNotNull($saved->ended_at);
        $this->assertSame($actor->id, $saved->ended_by_user_id);
    }

    public function test_owner_rules_apply_even_when_calling_the_service_directly(): void
    {
        $owner = User::factory()->create();
        $ownership = $this->addMember($this->tenant, $owner, 'owner');
        $agent = User::factory()->create();
        $member = $this->addMember($this->tenant, $agent);
        $other = $this->addMember($this->tenant('leakage-two'), $agent);

        foreach ([$this->admin, $owner] as $actor) {
            $this->assertRefused(fn () => $this->service->end($this->tenant, $actor, $ownership));
            $this->assertRefused(fn () => $this->service->changeRole($this->tenant, $actor, $ownership, 'admin'));
            $this->assertRefused(fn () => $this->service->changeRole($this->tenant, $actor, $member, 'owner'));
            $this->assertRefused(fn () => $this->service->addMember($this->tenant, $actor, fake()->safeEmail(), 'owner', 'Test', bin2hex(random_bytes(16))));
        }
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $this->admin, $member));
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $owner, $ownership));
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $owner, $other));
        $this->assertRefused(fn () => $this->service->end($this->tenant, $agent, $member));
        $this->service->end($this->tenant, $owner, $member);
        $this->assertEvent('membership.ended', $owner, $member, ['user_id' => $agent->id, 'role_id' => $this->startingRole($this->tenant, 'agent')->id]);
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $owner, $member));
    }

    public function test_transfer_replaces_both_rows_with_one_event(): void
    {
        $owner = User::factory()->create();
        $ownership = $this->addMember($this->tenant, $owner, 'owner');
        $target = User::factory()->create();
        $member = $this->addMember($this->tenant, $target);

        $this->service->transferOwnership($this->tenant, $owner, $member);

        $this->assertEnded($ownership, 'owner', $owner);
        $this->assertEnded($member, 'agent', $owner);
        $this->assertSame('admin', $owner->memberships()->where('status', 'active')->sole()->role);
        $new = $target->memberships()->where('status', 'active')->sole();
        $this->assertSame('owner', $new->role);
        $this->assertEvent('ownership.transferred', $owner, $new, [
            'from_user_id' => $owner->id, 'to_user_id' => $target->id,
        ]);
    }

    public function test_audit_failure_rolls_back_both_the_end_and_the_replacement(): void
    {
        $row = $this->addMember($this->tenant, User::factory()->create());
        AuditEvent::creating(static fn () => throw new RuntimeException('Audit unavailable'));
        try {
            $this->service->changeRole($this->tenant, $this->admin, $row, 'admin');
            $this->fail('Expected audit failure.');
        } catch (RuntimeException $e) {
            $this->assertSame('Audit unavailable', $e->getMessage());
        }
        $this->assertSame('active', $row->fresh()->status);
        $this->assertSame($row->id, $row->user->memberships()->sole()->id);
    }

    public function test_unique_conflict_during_add_is_a_refusal_and_rolls_back_the_new_account(): void
    {
        $email = fake()->unique()->safeEmail();
        // Simulate a concurrent winner after the active membership check.
        TenantMembership::creating(static fn () => throw new UniqueConstraintViolationException(
            'pgsql', 'insert into tenant_memberships', [], new RuntimeException('uq_membership_one_active'),
        ));
        $this->assertRefused(fn () => $this->service->addMember(
            $this->tenant, $this->admin, $email, 'agent', 'New member', bin2hex(random_bytes(16)),
        ));
        $this->assertFalse(User::where('email', $email)->exists());
    }

    private function superAdmin(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $user;
    }

    public function test_a_super_admin_names_the_first_owner_without_being_a_member(): void
    {
        $super = $this->superAdmin();
        $second = $this->tenant('leakage-two');
        $person = User::factory()->create();

        $event = $this->service->nameOwner($second, $person, false, $super);

        $row = $person->memberships()->where('tenant_id', $second->id)->where('status', 'active')->sole();
        $this->assertSame('owner', $row->role);
        $this->assertSame($this->startingRole($second, 'owner')->id, $row->role_id);
        $this->assertSame($super->id, $row->created_by_user_id);
        $this->assertSame('ownership.named', $event->action);
        $this->assertSame($super->id, $event->actor_user_id);
        $this->assertSame('user', $event->actor_kind);
        $this->assertSame($second->id, $event->tenant_id);
        $this->assertEquals(['user_id' => $person->id], $event->metadata);
        $this->lastEvent = $event->id;

        // A second owner is refused, and so is replacing one through this door.
        $this->assertRefused(fn () => $this->service->nameOwner($second, User::factory()->create(), false, $super));
        $this->assertRefused(fn () => $this->service->nameOwner($second, User::factory()->create(), true, $super));
    }

    public function test_naming_an_owner_ends_the_persons_existing_membership_and_only_a_super_admin_may(): void
    {
        $second = $this->tenant('leakage-two');
        $person = User::factory()->create();
        $agent = $this->addMember($second, $person, 'agent');

        $this->assertRefused(fn () => $this->service->nameOwner($second, $person, false, $this->admin));
        $this->assertSame('active', $agent->fresh()->status);

        $this->service->nameOwner($second, $person, false, $this->superAdmin());

        $this->assertSame('ended', $agent->fresh()->status);
        $this->assertSame('owner', $person->memberships()->where('status', 'active')->sole()->role);
    }

    public function test_a_super_admin_transfers_ownership_and_the_old_owner_becomes_an_admin(): void
    {
        $super = $this->superAdmin();
        $owner = User::factory()->create();
        $ownership = $this->addMember($this->tenant, $owner, 'owner');
        $target = User::factory()->create();
        $member = $this->addMember($this->tenant, $target);

        $this->service->transferOwnership($this->tenant, $super, $member);

        $this->assertSame('ended', $ownership->fresh()->status);
        $this->assertSame($super->id, $ownership->fresh()->ended_by_user_id);
        $this->assertSame('admin', $owner->memberships()->where('status', 'active')->sole()->role);
        $new = $target->memberships()->where('status', 'active')->sole();
        $this->assertSame('owner', $new->role);
        $event = AuditEvent::where('id', '>', $this->lastEvent)->where('action', 'ownership.transferred')->sole();
        $this->assertSame($super->id, $event->actor_user_id);
        $this->assertSame($new->id, $event->subject_id);
        $this->assertEquals(['from_user_id' => $owner->id, 'to_user_id' => $target->id], $event->metadata);
    }

    public function test_a_transfer_still_needs_an_owner_to_replace_and_an_active_member_who_is_not_the_owner(): void
    {
        $super = $this->superAdmin();
        $member = $this->addMember($this->tenant, User::factory()->create());
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $super, $member), 'no owner');

        $owner = User::factory()->create();
        $ownership = $this->addMember($this->tenant, $owner, 'owner');
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $super, $ownership), 'the owner');
        $other = $this->addMember($this->tenant('leakage-two'), User::factory()->create());
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $super, $other), 'another organisation');
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $this->admin, $member), 'an admin');
    }

    public function test_audit_refuses_personal_data_and_non_scalar_values(): void
    {
        foreach (['person@example.test', 'First Last', 'alice', '127.0.0.1', ['admin'], null, 1.5, 1, true, $this->probeKey()] as $value) {
            try {
                Audit::record('membership.created', $this->tenant->id, $this->admin, 'user', 'membership', 1, ['role' => $value]);
                $this->fail('Unsafe metadata was accepted.');
            } catch (InvalidArgumentException) {
                $this->assertFalse(AuditEvent::where('id', '>', $this->lastEvent)->exists());
            }
        }
    }

    public function test_audit_accepts_only_registered_capability_keys(): void
    {
        $row = $this->startingRole($this->tenant, 'agent');
        $record = fn ($key) => Audit::record('role.changed', $this->tenant->id, $this->admin,
            'user', 'role', $row->id, ['added' => $key, 'renamed' => false]);
        $event = $record([$this->probeKey()]);
        $this->assertSame([$this->probeKey()], $event->fresh()->metadata['added']);
        foreach (['john.smith', 'admin', 1, true, null, ['john.smith'], [1], [[$this->probeKey()]]] as $value) {
            try {
                $record($value);
                $this->fail('Unregistered capability was accepted.');
            } catch (InvalidArgumentException) {
                $this->assertFalse(AuditEvent::where('id', '>', $event->id)->exists());
            }
        }
    }
    /** A role of this organisation holding exactly these permissions, made as a super admin would. */
    private function roleWith(array $keys, ?string $name = null, ?Tenant $tenant = null): TenantRole
    {
        $tenant ??= $this->tenant;
        $event = app(RoleService::class)->create($tenant, $this->superAdmin(), $name ?? 'Role '.bin2hex(random_bytes(3)), $keys);
        $this->lastEvent = max($this->lastEvent, $event->id);

        return TenantRole::findOrFail($event->subject_id);
    }

    private function limited(): User
    {
        $user = $this->signInWith(['members.manage', 'attention.view']);
        $this->lastEvent = AuditEvent::max('id') ?? 0;

        return $user;
    }

    private function memberWith(TenantRole $role): TenantMembership
    {
        $member = $this->addMember($this->tenant, User::factory()->create());
        $member->forceFill(['role_id' => $role->id])->saveOrFail();

        return $member;
    }

    public function test_a_person_gives_only_a_role_whose_every_permission_they_hold(): void
    {
        $actor = $this->limited();
        $same = $this->roleWith(['attention.view']);
        $more = $this->roleWith(['attention.view', 'alerts.view']);
        $none = $this->roleWith([]);
        $member = $this->addMember($this->tenant, User::factory()->create());
        // Amended by CM-M3 (2027-01-01), FR-1650: the Agent role holds two permissions that this person lacks, so it is refused now.
        $this->assertRefused(fn () => $this->service->addMember($this->tenant, $actor, fake()->safeEmail(), 'agent', 'New', bin2hex(random_bytes(16))));
        $this->assertRefused(fn () => $this->service->changeRole($this->tenant, $actor, $member, $same->id));
        $member = $this->memberWith($none);

        $this->assertRefused(fn () => $this->service->addMember($this->tenant, $actor, fake()->safeEmail(), $more->id, 'New', bin2hex(random_bytes(16))));
        $this->assertRefused(fn () => $this->service->addMember($this->tenant, $actor, fake()->safeEmail(), 'admin', 'New', bin2hex(random_bytes(16))));
        $this->assertRefused(fn () => $this->service->changeRole($this->tenant, $actor, $member, $more->id));

        $this->service->changeRole($this->tenant, $actor, $member, $same->id);
        $row = $member->user->memberships()->where('status', 'active')->sole();
        $this->assertSame($same->id, $row->role_id);
        $this->assertSame('agent', $row->role, 'the legacy column follows the role (D-PF-66)');
        $this->service->addMember($this->tenant, $actor, fake()->safeEmail(), $none->id, 'Plain', bin2hex(random_bytes(16)));
    }

    public function test_the_admin_and_a_super_admin_may_give_every_role_and_the_event_names_the_role_by_id(): void
    {
        $custom = $this->roleWith(['security.manage', 'alerts.view']);
        $user = User::factory()->create();

        $event = $this->service->addMember($this->tenant, $this->admin, $user->email, $custom->id);
        $this->lastEvent = $event->id;
        $this->assertEquals(['user_id' => $user->id, 'role_id' => $custom->id], $event->metadata);

        $second = $this->service->addMember($this->tenant, $this->superAdmin(), User::factory()->create()->email, 'telegram_moderator');
        $this->assertSame(
            $this->startingRole($this->tenant, 'telegram_moderator')->id,
            TenantMembership::findOrFail($second->subject_id)->role_id,
        );
    }

    public function test_a_person_changes_or_ends_only_a_membership_whose_role_they_hold(): void
    {
        $actor = $this->limited();
        $viewers = $this->roleWith(['attention.view']);
        $reviewers = $this->roleWith(['attention.view', 'alerts.view']);
        $none = $this->roleWith([]);
        $plain = $this->memberWith($none);
        $viewer = $this->memberWith($viewers);
        $reviewer = $this->memberWith($reviewers);
        $adminRow = $this->addMember($this->tenant, User::factory()->create(), 'admin');
        // Amended by CM-M3 (2027-01-01), FR-1650: an Agent holds more than this person. A role without permissions stands where the Agent stood.
        $agent = $this->addMember($this->tenant, User::factory()->create(), 'agent');

        foreach ([$reviewer, $adminRow, $agent] as $row) {
            $this->assertRefused(fn () => $this->service->end($this->tenant, $actor, $row));
            $this->assertRefused(fn () => $this->service->changeRole($this->tenant, $actor, $row, $viewers->id));
        }

        $this->service->changeRole($this->tenant, $actor, $viewer, $none->id);
        $this->service->end($this->tenant, $actor, $plain);
        $this->assertSame('ended', $plain->fresh()->status);
        // A person with more may manage them all.
        $this->service->end($this->tenant, $this->admin, $reviewer);
        $this->assertSame('ended', $reviewer->fresh()->status);
    }

    public function test_an_archived_role_is_not_assigned_also_when_it_is_archived_after_the_form_was_built(): void
    {
        $role = $this->roleWith(['alerts.view']);
        $stale = TenantRole::findOrFail($role->id);
        $member = $this->addMember($this->tenant, User::factory()->create());

        $event = app(RoleService::class)->archive($this->tenant, $this->admin, $role);
        $this->lastEvent = $event->id;

        // The form offered it before; the request arrives after.
        $this->assertNull($stale->archived_at);
        $this->assertRefused(fn () => $this->service->addMember($this->tenant, $this->admin, fake()->safeEmail(), $stale->id, 'New', bin2hex(random_bytes(16))));
        $this->assertRefused(fn () => $this->service->changeRole($this->tenant, $this->admin, $member, $stale->id));
        $this->assertRefused(fn () => $this->service->changeRole($this->tenant, $this->superAdmin(), $member, $stale->id));
    }

    public function test_the_owner_another_organisations_role_and_a_made_up_id_are_never_assigned(): void
    {
        $member = $this->addMember($this->tenant, User::factory()->create());
        $foreign = $this->roleWith(['alerts.view'], 'Theirs', $this->tenant('leakage-two'));
        $theirs = $this->startingRole($this->tenant('leakage-two'), 'agent');
        $owner = $this->startingRole($this->tenant, 'owner');
        $super = $this->superAdmin();

        foreach ([$owner->id, 'owner', $foreign->id, $theirs->id, 999999999, 'nobody', 'Agent'] as $role) {
            foreach ([$this->admin, $super] as $actor) {
                $this->assertRefused(fn () => $this->service->changeRole($this->tenant, $actor, $member, $role));
                $this->assertRefused(fn () => $this->service->addMember($this->tenant, $actor, fake()->safeEmail(), $role, 'New', bin2hex(random_bytes(16))));
            }
        }
    }
}
