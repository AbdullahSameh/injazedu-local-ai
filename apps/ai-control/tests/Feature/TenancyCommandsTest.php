<?php

namespace Tests\Feature;

use App\Models\AuditEvent;
use App\Models\TenantMembership;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Artisan;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * Amended by PF-M3.1 (2026-12-20), FR-953 and data-model §15: audit metadata names roles by id.
 *
 * Amended by PF-M3.1 (2026-12-20), N6. The factory now defaults to an ordinary account.
 *
 * Amended by PF-M3.1 (2026-12-20), T949, contract K: the command's role is any starting role but the owner, so the
 * refusal of 'owner' names the three allowed roles instead of two. It is still refused, with nothing written.
 */
class TenancyCommandsTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    private function runCommand(string $command, array $arguments, string $action, array $metadata): TenantMembership
    {
        $last = AuditEvent::max('id') ?? 0;
        $this->assertSame(0, Artisan::call($command, ['tenant' => 'injazedu', ...$arguments]));
        $event = AuditEvent::where('id', '>', $last)->sole();
        $this->assertSame($action, $event->action);
        $this->assertSame('system', $event->actor_kind);
        $this->assertNull($event->actor_user_id);
        $this->assertSame($this->tenant()->id, $event->tenant_id);
        $this->assertSame('membership', $event->subject_type);
        $this->assertEquals($metadata, $event->metadata);
        $row = $this->tenant()->memberships()->findOrFail($event->subject_id);
        $this->assertSame('active', $row->status);
        $this->assertNull($row->created_by_user_id);
        $this->assertSame("membership_id={$row->id} audit_event_id={$event->id}", trim(Artisan::output()));

        return $row;
    }

    private function assertRefused(string $command, array $arguments, string $reason): void
    {
        $before = TenantMembership::orderBy('id')->get()->toArray();
        $events = AuditEvent::count();
        $users = User::count();
        $this->assertSame(1, Artisan::call($command, $arguments));
        $output = Artisan::output();
        $this->assertStringContainsString($reason, $output);
        $this->assertStringNotContainsString($arguments['email'], $output);
        $this->assertSame($before, TenantMembership::orderBy('id')->get()->toArray());
        $this->assertSame($events, AuditEvent::count());
        $this->assertSame($users, User::count());
    }

    public function test_name_owner_and_transfer_only_when_explicit(): void
    {
        $first = User::factory()->create();
        $second = User::factory()->create();
        $admin = $this->addMember($this->tenant(), $first, 'admin');
        $agent = $this->addMember($this->tenant(), $second);

        $owner = $this->runCommand('app:tenant-owner', ['email' => $first->email], 'ownership.named', ['user_id' => $first->id]);
        $this->assertSame($first->id, $owner->user_id);
        $this->assertSame('owner', $owner->role);
        $this->assertSame('ended', $admin->fresh()->status);
        $this->assertSame('admin', $admin->fresh()->role);
        $this->assertNull($admin->fresh()->ended_by_user_id);
        $this->assertRefused('app:tenant-owner', ['tenant' => 'injazedu', 'email' => $second->email], '--transfer');

        $new = $this->runCommand('app:tenant-owner', ['email' => $second->email, '--transfer' => true],
            'ownership.transferred', ['from_user_id' => $first->id, 'to_user_id' => $second->id]);
        $this->assertSame($second->id, $new->user_id);
        $this->assertSame('owner', $new->role);
        $this->assertSame('ended', $owner->fresh()->status);
        $this->assertSame('ended', $agent->fresh()->status);
        $this->assertSame('admin', $first->memberships()->where('status', 'active')->sole()->role);
    }

    public function test_commands_can_add_existing_accounts_without_a_prior_membership(): void
    {
        $owner = User::factory()->create();
        $admin = User::factory()->create();
        $this->assertSame('owner', $this->runCommand('app:tenant-owner', ['email' => $owner->email],
            'ownership.named', ['user_id' => $owner->id])->role);
        $row = $this->runCommand('app:tenant-member', ['email' => $admin->email, 'role' => 'admin'],
            'membership.created', ['user_id' => $admin->id, 'role_id' => $this->startingRole($this->tenant(), 'admin')->id]);
        $this->assertSame($admin->id, $row->user_id);
        $this->assertSame('admin', $row->role);
        $this->assertFalse($admin->fresh()->is_panel_operator);
    }

    public function test_unknown_tenant_unknown_email_and_owner_role_are_refused(): void
    {
        $user = User::factory()->create();
        foreach (['app:tenant-owner' => [], 'app:tenant-member' => ['role' => 'agent']] as $command => $args) {
            $this->assertRefused($command, ['tenant' => 'missing', 'email' => $user->email, ...$args], 'Unknown tenant');
            $this->assertRefused($command, ['tenant' => 'injazedu', 'email' => fake()->unique()->safeEmail(), ...$args], 'Unknown account');
        }
        $this->assertRefused('app:tenant-member', [
            'tenant' => 'injazedu', 'email' => $user->email, 'role' => 'owner',
        ], 'admin, agent or telegram_moderator');
    }
}
