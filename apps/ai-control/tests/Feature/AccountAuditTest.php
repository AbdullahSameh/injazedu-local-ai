<?php

namespace Tests\Feature;

use App\Filament\Resources\Members\Pages\ListMembers;
use App\Filament\Resources\Users\Pages\CreateUser;
use App\Filament\Resources\Users\Pages\EditUser;
use App\Models\AuditEvent;
use App\Models\User;
use App\Services\MembershipService;
use DomainException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Artisan;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Facades\Log;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use RuntimeException;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.2 T1027 (FR-1021, FR-1022; contracts/audit-history.md E1–E4): an account that is created, renamed or given another
 * address leaves one event, by every route, in the transaction of the change, and the event holds neither value.
 */
class AccountAuditTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;

    private const PASSWORD = 'correct horse battery 9';

    private User $actor;

    private int $last;

    private string $address;

    protected function setUp(): void
    {
        parent::setUp();
        $this->actor = $this->signInAsSuperAdmin();
        $this->address = 'account-'.bin2hex(random_bytes(6)).'@example.test';
        $this->mark();
    }

    protected function tearDown(): void
    {
        unset($_SERVER['ADMIN_EMAIL'], $_SERVER['ADMIN_PASSWORD']);
        parent::tearDown();
    }

    private function mark(): void
    {
        $this->last = AuditEvent::max('id') ?? 0;
    }

    /** @return list<array{0: string, 1: int|null, 2: string, 3: int, 4: array<string, mixed>}> the events since the mark */
    private function events(): array
    {
        return AuditEvent::where('id', '>', $this->last)->orderBy('id')->get()->map(function (AuditEvent $event): array {
            if (str_starts_with($event->action, 'user.') || $event->action === 'password.changed') {
                $this->assertNull($event->tenant_id, $event->action);
                $this->assertSame('user', $event->subject_type);
            }

            return [$event->action, $event->actor_user_id, $event->actor_kind, $event->subject_id, $event->metadata];
        })->all();
    }

    private function edit(User $user, array $data): Testable
    {
        $page = Livewire::test(EditUser::class, ['record' => $user->id]);

        // `fillForm([])` would empty the form; no data means that the page is saved as it was opened.
        return ($data === [] ? $page : $page->fillForm($data))->call('save');
    }

    public function test_an_account_created_on_the_users_screen(): void
    {
        Livewire::test(CreateUser::class)->fillForm([
            'name' => 'Nadia New', 'email' => $this->address, 'password' => self::PASSWORD, 'passwordConfirmation' => self::PASSWORD,
        ])->call('create')->assertHasNoFormErrors();

        $user = User::where('email', $this->address)->sole();
        $this->assertSame([['user.created', $this->actor->id, 'user', $user->id, []]], $this->events());
    }

    public function test_the_creation_comes_before_the_mark_that_is_given_with_it(): void
    {
        Livewire::test(CreateUser::class)->fillForm([
            'name' => 'Nadia New', 'email' => $this->address, 'password' => self::PASSWORD, 'passwordConfirmation' => self::PASSWORD,
            'is_super_admin' => true,
        ])->call('create')->assertHasNoFormErrors();

        $this->assertSame(['user.created', 'super_admin.given'], array_column($this->events(), 0));
    }

    public function test_an_edit_says_which_of_the_two_changed_and_the_same_values_say_nothing(): void
    {
        $user = User::factory()->create(['name' => 'Nadia Old']);
        $updated = fn (bool $name, bool $email): array => [['user.updated', $this->actor->id, 'user', $user->id, ['name' => $name, 'email' => $email]]];

        foreach ([
            [['name' => 'Nadia New'], $updated(true, false)],
            [['email' => $this->address], $updated(false, true)],
            [['name' => 'Nadia Third', 'email' => 'x'.$this->address], $updated(true, true)],
            [['name' => 'Nadia Third', 'email' => 'x'.$this->address], []],
            [[], []],
        ] as [$data, $expected]) {
            $this->mark();
            $this->edit($user, $data)->assertHasNoFormErrors();
            $this->assertEquals($expected, $this->events(), json_encode($data));
        }
    }

    public function test_a_name_and_a_password_changed_together_are_two_events(): void
    {
        $user = User::factory()->create();
        $this->edit($user, ['name' => 'Nadia New', 'password' => self::PASSWORD, 'passwordConfirmation' => self::PASSWORD])->assertHasNoFormErrors();

        $this->assertEqualsCanonicalizing(['user.updated', 'password.changed'], array_column($this->events(), 0));
    }

    public function test_an_account_created_by_adding_a_member_and_none_for_an_existing_one(): void
    {
        $page = fn (array $data) => Livewire::test(ListMembers::class)
            ->callAction('addMember', data: ['role' => $this->startingRole($this->tenant(), 'agent')->id, ...$data])->assertHasNoActionErrors();
        $page(['email' => $this->address, 'name' => 'Nadia New', 'password' => self::PASSWORD, 'passwordConfirmation' => self::PASSWORD]);
        $user = User::where('email', $this->address)->sole();
        $events = $this->events();
        $this->assertSame(['user.created', 'membership.created'], array_column($events, 0));
        $this->assertSame(['user.created', $this->actor->id, 'user', $user->id, []], $events[0]);

        $this->mark();
        $page(['email' => User::factory()->create()->email]);
        $this->assertSame(['membership.created'], array_column($this->events(), 0));
    }

    public function test_the_command_records_a_new_account_and_what_it_changes_on_an_existing_one(): void
    {
        [$_SERVER['ADMIN_EMAIL'], $_SERVER['ADMIN_PASSWORD']] = [$this->address, self::PASSWORD];
        $this->assertSame(0, Artisan::call('app:seed-admin'));
        $user = User::where('email', $this->address)->sole();
        $this->assertTrue(Hash::check(self::PASSWORD, $user->password));
        $this->assertSame([['user.created', null, 'system', $user->id, []]], $this->events());

        // The same account again: its password is set, and its name was "Admin" already.
        $this->mark();
        $this->assertSame(0, Artisan::call('app:seed-admin'));
        $this->assertSame([['password.changed', null, 'system', $user->id, []]], $this->events());

        $user->forceFill(['name' => 'Nadia New'])->save();
        $this->mark();
        $this->assertSame(0, Artisan::call('app:seed-admin'));
        $this->assertSame('Admin', $user->fresh()->name);
        $this->assertEquals([
            ['user.updated', null, 'system', $user->id, ['name' => true, 'email' => false]],
            ['password.changed', null, 'system', $user->id, []],
        ], $this->events());
    }

    public function test_a_refused_save_leaves_neither_the_change_nor_an_event(): void
    {
        // The person's own mark cannot be withdrawn, so the name beside it is not saved either.
        $before = $this->actor->name;
        $this->edit($this->actor, ['name' => 'Nadia New', 'is_super_admin' => false])->assertHasFormErrors(['is_super_admin']);
        $this->assertSame($before, $this->actor->fresh()->name);
        $this->assertSame([], $this->events());

        // A new account whose mark is refused.
        AuditEvent::creating(static fn (AuditEvent $event) => $event->action === 'super_admin.given' ? throw new DomainException('Refused') : null);
        Livewire::test(CreateUser::class)->fillForm([
            'name' => 'Nadia New', 'email' => $this->address, 'password' => self::PASSWORD, 'passwordConfirmation' => self::PASSWORD,
            'is_super_admin' => true,
        ])->call('create')->assertHasErrors(['data.is_super_admin']);
        $this->assertFalse(User::where('email', $this->address)->exists());
        $this->assertSame([], $this->events());
    }

    public function test_when_the_event_cannot_be_written_nothing_is_changed(): void
    {
        $user = User::factory()->create(['name' => 'Nadia Old']);
        [$_SERVER['ADMIN_EMAIL'], $_SERVER['ADMIN_PASSWORD']] = [$this->address, self::PASSWORD];
        AuditEvent::creating(static fn () => throw new RuntimeException('Audit unavailable'));

        foreach ([
            fn () => $this->edit($user, ['name' => 'Nadia New']),
            fn () => app(MembershipService::class)->addMember($this->tenant(), $this->actor, $this->address, 'agent', 'Nadia New', self::PASSWORD),
            fn () => Artisan::call('app:seed-admin'),
        ] as $change) {
            try {
                $change();
                $this->fail('The change was accepted without its event.');
            } catch (RuntimeException $e) {
                $this->assertSame('Audit unavailable', $e->getMessage());
            }
        }
        $this->assertSame('Nadia Old', $user->fresh()->name);
        $this->assertFalse(User::where('email', $this->address)->exists());
    }

    public function test_no_name_address_or_password_is_in_a_row_or_a_log_line(): void
    {
        Log::spy();
        [$_SERVER['ADMIN_EMAIL'], $_SERVER['ADMIN_PASSWORD']] = [$this->address, self::PASSWORD];
        Artisan::call('app:seed-admin');
        $user = User::where('email', $this->address)->sole();
        $this->edit($user, ['name' => 'Nadia New', 'email' => 'x'.$this->address, 'password' => self::PASSWORD, 'passwordConfirmation' => self::PASSWORD])
            ->assertHasNoFormErrors();

        $leaks = function (...$values): bool {
            $text = json_encode($values, JSON_THROW_ON_ERROR);

            return str_contains($text, $this->address) || str_contains($text, 'Nadia New') || str_contains($text, self::PASSWORD);
        };
        $rows = DB::table('audit_events')->where('id', '>', $this->last)->get();
        $this->assertCount(3, $rows);
        $this->assertFalse($leaks($rows), 'Sensitive value in an audit row.');
        foreach (['emergency', 'alert', 'critical', 'error', 'warning', 'notice', 'info', 'debug', 'log', 'write', 'withContext', 'shareContext'] as $method) {
            Log::shouldNotHaveReceived($method, $leaks);
        }
    }
}
