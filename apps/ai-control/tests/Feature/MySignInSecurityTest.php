<?php

namespace Tests\Feature;

use App\Filament\Auth\AppMethod;
use App\Filament\Auth\MySignInSecurity;
use App\Models\AuditEvent;
use App\Models\User;
use Filament\Actions\Testing\TestAction;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Support\Exceptions\Halt;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;
use Livewire\Livewire;
use Tests\Feature\Concerns\ConfiguresSignIn;
use Tests\TestCase;

/**
 * PF-M3.1 T957 (SC-914, FR-945, EC-1; contract S11, S14). Everyone's own page: set up an authenticator, new recovery
 * codes, remove it (refused while the person's level needs it, forged or not) and change the password by giving the
 * current one. A new password signs the other browsers out and is audited without any value.
 */
class MySignInSecurityTest extends TestCase
{
    use ConfiguresSignIn;
    use DatabaseTransactions;

    private function secretOf(User $user): ?string
    {
        return $user->fresh()->getRawOriginal('app_authentication_secret');
    }

    public function test_an_agent_changes_the_password_by_giving_the_current_one(): void
    {
        $user = $this->member('agent');
        $this->actingAs($user);
        $before = $user->password;

        Livewire::test(MySignInSecurity::class)
            ->fillForm(['currentPassword' => 'wrong', 'password' => 'a-new-Password-1', 'passwordConfirmation' => 'a-new-Password-1'])
            ->call('save')->assertHasFormErrors(['currentPassword']);
        $this->assertSame($before, $user->fresh()->password);

        Livewire::test(MySignInSecurity::class)
            ->fillForm(['currentPassword' => 'password', 'password' => 'a-new-Password-1', 'passwordConfirmation' => 'a-new-Password-1'])
            ->call('save')->assertHasNoFormErrors();

        $this->assertTrue(Hash::check('a-new-Password-1', $user->fresh()->password));
    }

    public function test_the_new_password_must_match_its_confirmation(): void
    {
        $user = $this->member('agent');
        $this->actingAs($user);

        Livewire::test(MySignInSecurity::class)
            ->fillForm(['currentPassword' => 'password', 'password' => 'a-new-Password-1', 'passwordConfirmation' => 'another'])
            ->call('save')->assertHasFormErrors(['password']);
        $this->assertTrue(Hash::check('password', $user->fresh()->password));
    }

    public function test_a_password_change_is_audited_without_any_value_and_signs_other_browsers_out(): void
    {
        $user = $this->member('agent');
        $oldHash = $user->password;
        $this->actingAs($user);

        Livewire::test(MySignInSecurity::class)
            ->fillForm(['currentPassword' => 'password', 'password' => 'a-new-Password-1', 'passwordConfirmation' => 'a-new-Password-1'])
            ->call('save')->assertHasNoFormErrors();

        $row = AuditEvent::where('action', 'password.changed')->sole();
        $this->assertSame($user->id, (int) $row->actor_user_id);
        $dump = json_encode($row->getAttributes());
        foreach (['a-new-Password-1', 'password', $oldHash, $user->fresh()->password] as $secret) {
            $this->assertStringNotContainsString($secret, str_replace('password.changed', '', $dump));
        }

        // Another browser holds the session of the old password: the next request there is refused.
        auth()->logout();
        $other = $this->withSession(['password_hash_web' => $oldHash]);
        $this->actingAs($user->fresh());
        $other->withSession(['password_hash_web' => $oldHash, 'sign_in.method' => 'app'])
            ->get('/admin/injazedu')->assertRedirect('/admin/login');
    }

    public function test_the_page_shows_the_authenticator_only_when_the_method_is_on(): void
    {
        $user = $this->member('agent');
        $this->actingAs($user);
        $this->switches(true, false);
        $this->get('/admin/my-sign-in-security')->assertOk()->assertSee(__('Set up'));

        $this->switches(false, false);
        $this->get('/admin/my-sign-in-security')->assertOk()->assertDontSee(__('Set up'));
    }

    public function test_an_authenticator_can_be_set_up_removed_and_given_new_recovery_codes(): void
    {
        $user = $this->member('agent');
        $this->actingAs($user);
        $this->switches(true, false);
        $this->minimum($this->tenant(), 1);

        $setup = Livewire::test(MySignInSecurity::class)
            ->mountAction(TestAction::make('setUpAppAuthentication')->schemaComponent('app', 'content'));
        $secret = decrypt($setup->get('mountedActions.0.arguments.encrypted'))['secret'];
        $setup->fillForm([
            'password' => 'password',
            'code' => AppAuthentication::make()->getCurrentCode($user, $secret),
        ])->callMountedAction()->assertHasNoActionErrors();
        $this->assertNotNull($this->secretOf($user));
        $this->assertTrue(AuditEvent::where('action', 'mfa.enrolled')->exists());

        Cache::flush(); // A code is accepted once; the time source of the codes is the real clock, so the used-code record is cleared instead.
        $page = Livewire::test(MySignInSecurity::class);
        $page->callAction(TestAction::make('regenerateAppAuthenticationRecoveryCodes')->schemaComponent('app', 'content'), ['password' => 'password', 'code' => AppAuthentication::make()->getCurrentCode($user->fresh())])
            ->assertHasNoActionErrors();

        Cache::flush();
        $page = Livewire::test(MySignInSecurity::class);
        $page->callAction(TestAction::make('disableAppAuthentication')->schemaComponent('app', 'content'), ['password' => 'password', 'code' => AppAuthentication::make()->getCurrentCode($user->fresh())])
            ->assertHasNoActionErrors();
        $this->assertNull($this->secretOf($user));
        $this->assertTrue(AuditEvent::where('action', 'mfa.disabled')->exists());
    }

    public function test_removal_is_refused_while_the_level_needs_the_authenticator_even_when_forged(): void
    {
        $user = $this->member('agent', true);
        $this->minimum($this->tenant(), 3);
        $this->switches(true, false);
        $this->actingAs($user);
        $secret = $this->secretOf($user);

        // Not offered on the page...
        try {
            Livewire::test(MySignInSecurity::class)
                ->callAction(TestAction::make('disableAppAuthentication')->schemaComponent('app', 'content'), ['code' => AppAuthentication::make()->getCurrentCode($user)]);
            $this->fail('The removal was offered.');
        } catch (\Filament\Actions\Exceptions\ActionNotResolvableException) {
            $this->addToAssertionCount(1);
        }

        // ...and refused when called anyway.
        try {
            AppMethod::make()->saveSecret($user, null);
        } catch (Halt) {
            // Refused.
        }
        $this->assertSame($secret, $this->secretOf($user));
    }

    public function test_removal_is_allowed_again_once_the_level_no_longer_needs_it(): void
    {
        $user = $this->member('agent', true);
        $this->minimum($this->tenant(), 1);
        $this->actingAs($user);

        AppMethod::make()->saveSecret($user, null);

        $this->assertNull($this->secretOf($user));
    }

    public function test_the_page_has_no_name_or_address_to_edit(): void
    {
        $user = $this->member('agent');
        $this->actingAs($user);

        Livewire::test(MySignInSecurity::class)->assertFormFieldDoesNotExist('name')->assertFormFieldDoesNotExist('email');
        $this->assertSame($user->email, $user->fresh()->email);
        $this->assertNotNull(DB::table('users')->where('id', $user->id)->value('id'));
    }
}
