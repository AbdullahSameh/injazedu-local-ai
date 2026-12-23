<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Filament\Resources\Users\Pages\CreateUser;
use App\Filament\Resources\Users\Pages\EditUser;
use App\Filament\Resources\Users\Pages\ListUsers;
use App\Models\AuditEvent;
use App\Models\User;
use App\Support\SignInThrottle;
use Filament\Actions\Testing\TestAction;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use App\Filament\Auth\SetUpAuthenticator;
use App\Services\SignInStamp;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\Hash;
use Livewire\Livewire;
use Tests\TestCase;
use Tests\Feature\Concerns\ConfiguresSignIn;
use Tests\Support\SignsIn;

/**
 * `docs/plan/side/panel-users-and-sorting-plan.md` §3: panel accounts are added and edited from
 * the panel; the password is stored only as a hash and kept when left blank; an operator cannot
 * switch off their own access; access off means the panel refuses the account; nothing is
 * deletable.
 *
 * Amended by PF-M3.1 (2026-12-20), FR-902, FR-953. Sign-in needs membership. Follow the Users redirect.
 *
 * Amended by PF-M3.1 (2026-12-20), FR-953 and X2: this is a Platform screen, so the test signs in as the
 * super admin. The Admin role no longer opens it. No assertion changes.
 *
 * Amended by PF-M3.1 (2026-12-20), FR-916, B5 and P2 (T938): the "Panel access" switch is gone, and the two tests
 * about it now test the "Super admin" switch with the same two promises (your own cannot be switched off; an account
 * without access is refused by the panel). A new account starts without `is_panel_operator`.
 */
class UserResourceTest extends TestCase
{
    use ConfiguresSignIn;
    use SignsIn;

    use DatabaseTransactions;

    private const PASSWORD = 'a-long-enough-passphrase-42';


    private function uniqueEmail(): string
    {
        return 'operator-'.bin2hex(random_bytes(6)).'@example.test';
    }

    public function test_the_list_loads_and_shows_accounts(): void
    {
        $me = $this->signInAsSuperAdmin();

        $this->followingRedirects()->get('/admin/users')->assertOk();
        Livewire::test(ListUsers::class)->assertCanSeeTableRecords([$me]);
    }

    public function test_a_created_account_stores_a_hash_and_can_sign_in(): void
    {
        $this->signInAsSuperAdmin();
        $email = $this->uniqueEmail();

        Livewire::test(CreateUser::class)
            ->fillForm([
                'name' => 'New Operator',
                'email' => $email,
                'password' => self::PASSWORD,
                'passwordConfirmation' => self::PASSWORD,
            ])
            ->call('create')
            ->assertHasNoFormErrors();

        $created = User::where('email', $email)->firstOrFail();
        $this->assertNotSame(self::PASSWORD, $created->password);
        $this->assertTrue(Hash::check(self::PASSWORD, $created->password));
        $this->assertFalse($created->is_panel_operator);
        $this->assertFalse($created->isSuperAdmin());

        // Amended by PF-M3.1 (2026-12-20), T958: an Admin at level 1 needs no authenticator, so the organisation asks for level 3.
        $this->minimum($this->tenant(), 3);
        $this->addMember($this->tenant(), $created, 'admin');
        Auth::logout();
        Livewire::test(Login::class)
            ->fillForm(['email' => $email, 'password' => self::PASSWORD])
            ->call('authenticate')
            ->assertHasNoFormErrors();

        $this->assertAuthenticatedAs($created);
        // Amended by PF-M3 (2026-12-16): FR-820 requires enrolment before the first admin page.
        $this->get('/admin/injazedu')->assertRedirect(Filament::getSetUpRequiredMultiFactorAuthenticationUrl());
    }

    public function test_a_created_account_reaches_admin_after_enrolling(): void
    {
        $this->signInAsSuperAdmin();
        $email = $this->uniqueEmail();
        Livewire::test(CreateUser::class)
            ->fillForm([
                'name' => 'New Operator',
                'email' => $email,
                'password' => self::PASSWORD,
                'passwordConfirmation' => self::PASSWORD,
            ])
            ->call('create')->assertHasNoFormErrors();

        $created = User::where('email', $email)->sole();
        // Amended by PF-M3.1 (2026-12-20), T958: level 3 asks for the authenticator, and this session has signed in with the password alone.
        $this->minimum($this->tenant(), 3);
        $this->addMember($this->tenant(), $created, 'admin');
        $this->stampsSessions = false;
        $this->actingAs($created)->withSession([SignInStamp::SESSION_METHOD => 'password', SignInStamp::SESSION_MUST_SET_UP => true]);
        $this->get('/admin/injazedu')->assertRedirect(Filament::getSetUpRequiredMultiFactorAuthenticationUrl());
        $setup = Livewire::test(SetUpAuthenticator::class)
            ->mountAction(TestAction::make('setUpAppAuthentication')->schemaComponent('app', 'content'));
        $secret = decrypt($setup->get('mountedActions.0.arguments.encrypted'))['secret'];
        $setup->fillForm([
            'password' => self::PASSWORD,
            'code' => AppAuthentication::make()->getCurrentCode($created, $secret),
        ])->callMountedAction()->assertHasNoActionErrors();
        $this->assertTrue(AppAuthentication::make()->isEnabled($created->fresh()));
        $this->get('/admin/injazedu')->assertOk(); // Saving the authenticator raised this session to it.
    }

    public function test_a_password_is_required_and_must_match_its_confirmation_on_create(): void
    {
        $this->signInAsSuperAdmin();

        Livewire::test(CreateUser::class)
            ->fillForm(['name' => 'No Password', 'email' => $this->uniqueEmail()])
            ->call('create')
            ->assertHasFormErrors(['password' => 'required']);

        Livewire::test(CreateUser::class)
            ->fillForm([
                'name' => 'Mismatch',
                'email' => $this->uniqueEmail(),
                'password' => self::PASSWORD,
                'passwordConfirmation' => 'something-else-entirely',
            ])
            ->call('create')
            ->assertHasFormErrors(['password']);
    }

    public function test_a_duplicate_email_is_refused(): void
    {
        $this->signInAsSuperAdmin();
        $existing = User::factory()->create();

        Livewire::test(CreateUser::class)
            ->fillForm([
                'name' => 'Duplicate',
                'email' => $existing->email,
                'password' => self::PASSWORD,
                'passwordConfirmation' => self::PASSWORD,
            ])
            ->call('create')
            ->assertHasFormErrors(['email' => 'unique']);
    }

    public function test_editing_with_a_blank_password_keeps_the_current_hash(): void
    {
        $this->signInAsSuperAdmin();
        $other = User::factory()->create(['password' => self::PASSWORD]);
        $hash = $other->fresh()->password;

        Livewire::test(EditUser::class, ['record' => $other->getRouteKey()])
            ->fillForm(['name' => 'Renamed', 'password' => ''])
            ->call('save')
            ->assertHasNoFormErrors();

        $fresh = $other->fresh();
        $this->assertSame('Renamed', $fresh->name);
        $this->assertSame($hash, $fresh->password);
    }

    public function test_a_new_password_on_edit_replaces_the_hash(): void
    {
        $this->signInAsSuperAdmin();
        $other = User::factory()->create();

        Livewire::test(EditUser::class, ['record' => $other->getRouteKey()])
            ->fillForm(['password' => self::PASSWORD, 'passwordConfirmation' => self::PASSWORD])
            ->call('save')
            ->assertHasNoFormErrors();

        $this->assertTrue(Hash::check(self::PASSWORD, $other->fresh()->password));
    }

    public function test_your_own_super_admin_mark_cannot_be_switched_off(): void
    {
        $me = $this->signInAsSuperAdmin();
        $this->marked(); // Another mark exists, so the only refusal left is "your own".

        Livewire::test(EditUser::class, ['record' => $me->getRouteKey()])
            ->assertFormFieldIsDisabled('is_super_admin')
            ->fillForm(['is_super_admin' => false])
            ->call('save')
            ->assertHasFormErrors(['is_super_admin']);

        $this->assertTrue($me->fresh()->isSuperAdmin());
    }

    public function test_an_account_without_access_is_refused_by_the_panel_and_the_switch_gives_it(): void
    {
        $this->signInAsSuperAdmin();
        $other = User::factory()->create();
        $this->actingAs($other)->get('/admin')->assertForbidden();
        $this->signInAsSuperAdmin();

        Livewire::test(EditUser::class, ['record' => $other->getRouteKey()])
            ->assertFormFieldIsEnabled('is_super_admin')
            ->fillForm(['is_super_admin' => true])
            ->call('save')
            ->assertHasNoFormErrors();
        $this->assertTrue($other->fresh()->isSuperAdmin());
        $this->assertSame(1, AuditEvent::where('action', 'super_admin.given')->where('subject_id', $other->id)->count());
        $this->actingAs($other->fresh())->get('/admin')->assertRedirect();

        $this->signInAsSuperAdmin();
        Livewire::test(EditUser::class, ['record' => $other->getRouteKey()])
            ->fillForm(['is_super_admin' => false])
            ->call('save')
            ->assertHasNoFormErrors();
        $this->assertFalse($other->fresh()->isSuperAdmin());
        $this->actingAs($other->fresh())->get('/admin')->assertForbidden();
    }

    public function test_the_mark_and_the_other_fields_are_saved_together(): void
    {
        $this->signInAsSuperAdmin();
        $other = $this->marked();

        Livewire::test(EditUser::class, ['record' => $other->getRouteKey()])
            ->fillForm(['name' => 'Renamed in one go', 'is_super_admin' => false])
            ->call('save')->assertHasNoFormErrors();

        $fresh = $other->fresh();
        $this->assertSame('Renamed in one go', $fresh->name);
        $this->assertFalse($fresh->isSuperAdmin());
        // The last mark is protected by the service, as SuperAdminTest shows. From this form it can never be reached,
        // because the person withdrawing a mark is a super admin and is never the account they withdraw.
    }

    public function test_a_new_account_can_be_given_the_mark_as_it_is_created(): void
    {
        $this->signInAsSuperAdmin();
        $email = $this->uniqueEmail();

        Livewire::test(CreateUser::class)
            ->fillForm(['name' => 'Second Admin', 'email' => $email, 'password' => self::PASSWORD,
                'passwordConfirmation' => self::PASSWORD, 'is_super_admin' => true])
            ->call('create')->assertHasNoFormErrors();

        $this->assertTrue(User::where('email', $email)->sole()->isSuperAdmin());
    }

    public function test_the_list_shows_organisations_the_mark_the_authenticator_and_the_lock(): void
    {
        $me = $this->signInAsSuperAdmin();
        // Amended by PF-M3.1 (2026-12-20), T958: an account starts with no authenticator, so this one sets one up.
        $member = User::factory()->withAuthenticator()->create();
        $this->addMember($this->tenant(), $member, 'agent');
        $this->addMember($this->tenant('leakage-two'), $member, 'agent');
        $loner = User::factory()->withoutMultiFactor()->create();

        $list = Livewire::test(ListUsers::class);
        $list->assertTableColumnStateSet('organisation_names', $this->tenant()->name.', '.$this->tenant('leakage-two')->name, $member)
            ->assertTableColumnStateSet('sign_in_state', null, $member)
            ->assertTableColumnStateSet('sign_in_state', 'Cannot sign in yet', $loner)
            ->assertTableColumnStateSet('sign_in_state', null, $me)
            ->assertTableColumnStateSet('is_super_admin', true, $me)
            ->assertTableColumnStateSet('is_super_admin', false, $member)
            ->assertTableColumnStateSet('authenticator', true, $member)
            ->assertTableColumnStateSet('authenticator', false, $loner)
            ->assertTableColumnStateSet('locked', false, $member);

        $throttle = new SignInThrottle($member->email);
        for ($i = 0; $i < 5; $i++) {
            $throttle->fail();
        }
        Livewire::test(ListUsers::class)->assertTableColumnStateSet('locked', true, $member);
        $throttle->clear();
    }

    public function test_reset_authenticator_and_unlock_do_what_the_commands_do_and_audit_the_super_admin(): void
    {
        $me = $this->signInAsSuperAdmin();
        // Amended by PF-M3.1 (2026-12-20), T958: an account starts with no authenticator, so this one has one to reset.
        $target = User::factory()->withAuthenticator()->create();
        $this->addMember($this->tenant(), $target, 'admin');
        $this->assertNotNull($target->fresh()->getRawOriginal('app_authentication_secret'));
        $last = AuditEvent::max('id') ?? 0;

        Livewire::test(ListUsers::class)
            ->assertTableActionHidden('unlock_sign_in', $target)
            ->callTableAction('reset_authenticator', $target)->assertHasNoTableActionErrors();
        $fresh = $target->fresh();
        $this->assertNull($fresh->getRawOriginal('app_authentication_secret'));
        $this->assertNull($fresh->getRawOriginal('app_authentication_recovery_codes'));
        $event = AuditEvent::where('id', '>', $last)->where('action', 'mfa.reset')->sole();
        $this->assertSame($me->id, $event->actor_user_id);
        $this->assertSame('user', $event->actor_kind);
        $this->assertSame($target->id, $event->subject_id);
        $this->assertSame([], $event->metadata);
        Livewire::test(ListUsers::class)->assertTableActionHidden('reset_authenticator', $target);

        $throttle = new SignInThrottle($target->email);
        for ($i = 0; $i < 5; $i++) {
            $throttle->fail();
        }
        $this->assertTrue($throttle->locked());
        Livewire::test(ListUsers::class)->callTableAction('unlock_sign_in', $target)->assertHasNoTableActionErrors();
        $this->assertFalse((new SignInThrottle($target->email))->locked());
        $unlocked = AuditEvent::where('id', '>', $last)->where('action', 'sign_in.unlocked')->sole();
        $this->assertSame($me->id, $unlocked->actor_user_id);
        $this->assertSame($target->id, $unlocked->subject_id);
    }

    public function test_a_password_set_by_the_super_admin_is_audited_without_the_password(): void
    {
        $me = $this->signInAsSuperAdmin();
        $other = User::factory()->create();
        $last = AuditEvent::max('id') ?? 0;

        Livewire::test(EditUser::class, ['record' => $other->getRouteKey()])
            ->fillForm(['password' => self::PASSWORD, 'passwordConfirmation' => self::PASSWORD])
            ->call('save')->assertHasNoFormErrors();

        $event = AuditEvent::where('id', '>', $last)->where('action', 'password.changed')->sole();
        $this->assertSame($me->id, $event->actor_user_id);
        $this->assertSame($other->id, $event->subject_id);
        $this->assertSame([], $event->metadata);
    }

    public function test_the_panel_access_switch_is_gone_and_is_not_mass_assignable(): void
    {
        $this->signInAsSuperAdmin();
        $other = User::factory()->create();

        Livewire::test(EditUser::class, ['record' => $other->getRouteKey()])
            ->assertFormFieldDoesNotExist('is_panel_operator');
        $this->assertNotContains('is_panel_operator', (new User)->getFillable());
        $this->assertNotContains('is_super_admin', (new User)->getFillable());
    }

    private function marked(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $user;
    }

    public function test_no_delete_or_bulk_action_exists(): void
    {
        $this->signInAsSuperAdmin();
        $other = User::factory()->create();

        Livewire::test(ListUsers::class)
            ->assertTableActionDoesNotExist('delete', record: $other)
            ->assertTableBulkActionDoesNotExist('delete');
        Livewire::test(EditUser::class, ['record' => $other->getRouteKey()])
            ->assertActionDoesNotExist('delete');
    }
}
