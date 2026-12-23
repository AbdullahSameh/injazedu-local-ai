<?php

namespace Tests\Feature;

use App\Models\AuditEvent;
use App\Models\User;
use App\Services\SuperAdminService;
use DomainException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Artisan;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\Support\LivewireRequests;
use Tests\TestCase;

/**
 * PF-M3.1 T936 (FR-910…FR-912, P1–P3, D8, SC-907): the mark is given by a command, withdrawn under P2, and opening
 * another organisation is recorded once per session.
 */
class SuperAdminTest extends TestCase
{
    use DatabaseTransactions;
    use LivewireRequests;
    use UsesTenancyFixtures;

    private int $lastEvent;

    protected function setUp(): void
    {
        parent::setUp();
        $this->lastEvent = AuditEvent::max('id') ?? 0;
    }

    /** @return AuditEvent[] */
    private function eventsSince(string $action): array
    {
        return AuditEvent::where('id', '>', $this->lastEvent)->where('action', $action)->get()->all();
    }

    private function marked(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $user;
    }

    public function test_the_command_gives_the_mark_and_audits_it_once(): void
    {
        $user = User::factory()->create();
        $this->assertFalse($user->fresh()->isSuperAdmin());

        $this->assertSame(0, Artisan::call('app:super-admin', ['email' => $user->email]));

        $this->assertTrue($user->fresh()->isSuperAdmin());
        $event = $this->eventsSince('super_admin.given')[0] ?? $this->fail('No event.');
        $this->assertCount(1, $this->eventsSince('super_admin.given'));
        $this->assertSame("user_id={$user->id} audit_event_id={$event->id}", trim(Artisan::output()));
        $this->assertNull($event->tenant_id);
        $this->assertNull($event->actor_user_id);
        $this->assertSame('system', $event->actor_kind);
        $this->assertSame('user', $event->subject_type);
        $this->assertSame($user->id, $event->subject_id);
        $this->assertSame([], $event->metadata);

        $this->assertSame(1, Artisan::call('app:super-admin', ['email' => $user->email]), 'already marked');
        $this->assertCount(1, $this->eventsSince('super_admin.given'));
    }

    public function test_the_command_refuses_an_unknown_account_and_never_echoes_the_email(): void
    {
        $email = fake()->unique()->safeEmail();

        $this->assertSame(1, Artisan::call('app:super-admin', ['email' => $email]));
        $this->assertStringNotContainsString($email, Artisan::output());
        $this->assertSame([], $this->eventsSince('super_admin.given'));
    }

    public function test_the_mark_cannot_be_mass_assigned(): void
    {
        $user = User::factory()->create();

        $user->fill(['is_super_admin' => true])->saveOrFail();

        $this->assertFalse($user->fresh()->isSuperAdmin());
    }

    public function test_the_last_mark_cannot_be_withdrawn_by_the_command_or_the_service(): void
    {
        $only = $this->marked();
        $this->assertSame(1, User::where('is_super_admin', true)->count());

        $this->assertSame(1, Artisan::call('app:super-admin', ['email' => $only->email, '--remove' => true]));
        $this->assertTrue($only->fresh()->isSuperAdmin());
        try {
            app(SuperAdminService::class)->withdraw($only, User::factory()->create());
            $this->fail('The last mark was withdrawn.');
        } catch (DomainException) {
            $this->assertTrue($only->fresh()->isSuperAdmin());
            $this->assertSame([], $this->eventsSince('super_admin.removed'));
        }
    }

    public function test_the_command_withdraws_a_mark_when_another_remains(): void
    {
        $first = $this->marked();
        $second = $this->marked();

        $this->assertSame(0, Artisan::call('app:super-admin', ['email' => $second->email, '--remove' => true]));

        $this->assertFalse($second->fresh()->isSuperAdmin());
        $this->assertTrue($first->fresh()->isSuperAdmin());
        $event = $this->eventsSince('super_admin.removed')[0] ?? $this->fail('No event.');
        $this->assertSame($second->id, $event->subject_id);
        $this->assertSame('system', $event->actor_kind);
    }

    public function test_nobody_withdraws_their_own_mark(): void
    {
        $me = $this->marked();
        $this->marked();

        try {
            app(SuperAdminService::class)->withdraw($me, $me);
            $this->fail('Own mark was withdrawn.');
        } catch (DomainException) {
            $this->assertTrue($me->fresh()->isSuperAdmin());
            $this->assertSame([], $this->eventsSince('super_admin.removed'));
        }
    }

    public function test_two_withdrawals_at_once_leave_one(): void
    {
        $a = $this->marked();
        $b = $this->marked();
        $before = User::where('is_super_admin', true)->count();
        $service = app(SuperAdminService::class);

        // Each is asked by the other. The second to run finds one mark left, because withdrawing locks every marked account.
        $service->withdraw($b, $a);
        try {
            $service->withdraw($a, $b);
            $this->fail('Both marks were withdrawn.');
        } catch (DomainException) {
            $this->assertSame($before - 1, User::where('is_super_admin', true)->count());
            $this->assertTrue($a->fresh()->isSuperAdmin());
            $this->assertFalse($b->fresh()->isSuperAdmin());
        }
    }

    public function test_a_super_admin_opens_a_suspended_organisation(): void
    {
        $suspended = $this->tenant('leakage-suspended');
        $this->assertSame('suspended', $suspended->status);
        $user = $this->marked();

        $this->actingAs($user)->get('/admin/leakage-suspended')->assertOk();
        $member = User::factory()->create();
        $this->addMember($suspended, $member);
        $this->actingAs($member)->get('/admin/leakage-suspended')->assertNotFound();
    }

    public function test_opening_an_organisation_you_do_not_belong_to_is_recorded_once_per_session(): void
    {
        $other = $this->tenant('leakage-two');
        $user = $this->marked();

        $this->actingAs($user)->get('/admin/leakage-two')->assertOk();
        $this->get('/admin/leakage-two')->assertOk();
        $this->get('/admin/leakage-two/members')->assertOk();

        $events = $this->eventsSince('tenant.opened');
        $this->assertCount(1, $events);
        $this->assertSame($other->id, $events[0]->tenant_id);
        $this->assertSame('tenant', $events[0]->subject_type);
        $this->assertSame($other->id, $events[0]->subject_id);
        $this->assertSame($user->id, $events[0]->actor_user_id);
        $this->assertSame('user', $events[0]->actor_kind);
        $this->assertSame([], $events[0]->metadata);

        // Another organisation is another event, and a new session is another.
        $this->get('/admin/leakage-suspended')->assertOk();
        $this->assertCount(2, $this->eventsSince('tenant.opened'));
        $this->flushSession();
        $this->actingAs($user)->get('/admin/leakage-two')->assertOk();
        $this->assertCount(3, $this->eventsSince('tenant.opened'));
    }

    public function test_the_first_request_of_a_session_may_be_an_update(): void
    {
        $user = $this->marked();
        $snapshot = $this->actingAs($user)->snapshotAt('/admin/leakage-two/members');
        $this->assertCount(1, $this->eventsSince('tenant.opened'));

        $this->flushSession();
        $this->actingAs($user);
        $this->updateWith($snapshot)->assertOk();
        $this->updateWith($snapshot)->assertOk();

        $this->assertCount(2, $this->eventsSince('tenant.opened'));
    }

    public function test_your_own_organisation_is_not_recorded(): void
    {
        $user = $this->marked();
        $this->addMember($this->tenant(), $user, 'agent');

        $this->actingAs($user)->get('/admin/injazedu')->assertOk();

        $this->assertSame([], $this->eventsSince('tenant.opened'));
    }

    public function test_an_ordinary_member_is_never_recorded(): void
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user, 'admin');

        $this->actingAs($user)->get('/admin/injazedu')->assertOk();

        $this->assertSame([], $this->eventsSince('tenant.opened'));
    }
}
