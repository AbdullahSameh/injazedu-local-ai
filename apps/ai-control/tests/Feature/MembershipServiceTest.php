<?php

namespace Tests\Feature;

use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\User;
use App\Services\MembershipService;
use App\Support\Audit;
use DomainException;
use Illuminate\Database\UniqueConstraintViolationException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Hash;
use InvalidArgumentException;
use RuntimeException;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

class MembershipServiceTest extends TestCase
{
    use DatabaseTransactions;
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
        $this->admin = User::factory()->nonOperator()->create();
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
        $this->assertEvent('membership.created', $this->admin, $row, ['user_id' => $user->id, 'role' => 'agent']);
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
        $this->assertEvent('membership.created', $this->admin, $row, ['user_id' => $user->id, 'role' => 'admin']);
    }

    public function test_role_change_and_end_keep_history_and_refuse_stale_records(): void
    {
        $user = User::factory()->nonOperator()->create();
        $old = $this->addMember($this->tenant, $user);
        $this->service->changeRole($this->tenant, $this->admin, $old, 'admin');
        $this->assertEnded($old, 'agent', $this->admin);
        $new = $user->memberships()->where('status', 'active')->sole();
        $this->assertSame('admin', $new->role);
        $this->assertSame($this->admin->id, $new->created_by_user_id);
        $this->assertEvent('membership.role_changed', $this->admin, $new, [
            'user_id' => $user->id, 'from' => 'agent', 'to' => 'admin', 'ended_membership_id' => $old->id,
        ]);
        $this->assertRefused(fn () => $this->service->end($this->tenant, $this->admin, $old));

        $this->service->end($this->tenant, $this->admin, $new);
        $this->assertEnded($new, 'admin', $this->admin);
        $this->assertFalse($user->memberships()->where('status', 'active')->exists());
        $this->assertEvent('membership.ended', $this->admin, $new, ['user_id' => $user->id, 'role' => 'admin']);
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
        $agent = User::factory()->nonOperator()->create();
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
        $this->assertEvent('membership.ended', $owner, $member, ['user_id' => $agent->id, 'role' => 'agent']);
        $this->assertRefused(fn () => $this->service->transferOwnership($this->tenant, $owner, $member));
    }

    public function test_transfer_replaces_both_rows_with_one_event(): void
    {
        $owner = User::factory()->create();
        $ownership = $this->addMember($this->tenant, $owner, 'owner');
        $target = User::factory()->nonOperator()->create();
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
        $row = $this->tenant->rolePermissions()->where('role', 'agent')->where('capability_key', $this->probeKey())->sole();
        $record = fn ($key) => Audit::record('role_permission.changed', $this->tenant->id, $this->admin,
            'user', 'role_permission', $row->id, ['role' => 'agent', 'capability' => $key, 'granted' => true]);
        $event = $record($this->probeKey());
        $this->assertSame($this->probeKey(), $event->fresh()->metadata['capability']);
        foreach (['john.smith', 'admin', 1, true, null, [$this->probeKey()]] as $value) {
            try {
                $record($value);
                $this->fail('Unregistered capability was accepted.');
            } catch (InvalidArgumentException) {
                $this->assertFalse(AuditEvent::where('id', '>', $event->id)->exists());
            }
        }
    }
}
