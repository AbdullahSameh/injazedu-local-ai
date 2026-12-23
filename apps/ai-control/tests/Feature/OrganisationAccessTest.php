<?php

namespace Tests\Feature;

use App\Models\Capability;
use App\Models\Feature;
use App\Models\Tenant;
use App\Models\TenantFeature;
use App\Models\TenantRole;
use App\Models\TenantRoleCapability;
use App\Models\User;
use App\Support\OrganisationAccess;
use App\Support\Permission;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Gate;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\Support\SignsIn;
use Tests\TestCase;

/** PF-M3.1 T926 (D-PF-70; X4, X5, X9; SC-906): one way to ask "may they?". */
class OrganisationAccessTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;
    use UsesTenancyFixtures;

    /** A new request is a new read of the person's set and of the switches (X9). */
    private function nextRequest(): void
    {
        $this->app->instance('request', Request::create('/'));
    }

    private function may(User $user, Permission $permission): bool
    {
        $this->nextRequest();

        return Gate::forUser($user)->allows($permission->value);
    }

    public function test_no_open_organisation_gives_no_to_a_super_admin_too(): void
    {
        $admin = $this->signInAsSuperAdmin();
        $this->assertTrue($this->may($admin, Permission::IncidentsView));

        Filament::setTenant(null);

        foreach (Permission::cases() as $permission) {
            $this->assertFalse($this->may($admin, $permission), $permission->value);
        }
        $this->assertFalse(Gate::forUser($admin)->allows('no_such.permission'), 'An unknown permission is a no.');
        $this->assertTrue(Gate::forUser($admin)->allows('platform'), 'The Platform ability is the mark itself.');
    }

    public function test_a_feature_off_for_the_system_or_the_organisation_or_with_no_row_gives_no(): void
    {
        $user = $this->signInWith([Permission::IncidentsView->value, Permission::MembersManage->value]);
        $this->assertTrue($this->may($user, Permission::IncidentsView));

        $row = TenantFeature::where('tenant_id', $this->tenant()->id)->where('feature_key', 'telegram_moderation')->sole();
        $row->enabled = false;
        $row->saveOrFail();
        $this->assertFalse($this->may($user, Permission::IncidentsView), 'Off for the organisation.');
        $this->assertTrue($this->may($user, Permission::MembersManage), 'A permission with no feature is unaffected.');

        $row->enabled = true;
        $row->saveOrFail();
        $feature = Feature::findOrFail('telegram_moderation');
        $feature->enabled = false;
        $feature->saveOrFail();
        $this->assertFalse($this->may($user, Permission::IncidentsView), 'Off for the system.');

        $feature->enabled = true;
        $feature->saveOrFail();
        $this->assertTrue($this->may($user, Permission::IncidentsView), 'Both switches on gives yes again.');
    }

    public function test_an_organisation_with_no_feature_row_has_the_feature_off(): void
    {
        // `ai_control` cannot delete a switch row, and `leakage-two` has none. The InjazEdu-only guard would refuse
        // it first, so the open organisation carries InjazEdu's slug and leakage-two's id: only the row is missing.
        $two = $this->tenant('leakage-two');
        $user = $this->signInWith([Permission::IncidentsView->value, Permission::MembersManage->value], $two);
        $this->assertSame(0, TenantFeature::where('tenant_id', $two->id)->count());
        $stand = $two->replicate();
        $stand->id = $two->id;
        $stand->slug = 'injazedu';
        Filament::setTenant($stand);

        $this->assertFalse($this->may($user, Permission::IncidentsView), 'No organisation row means off.');
        $this->assertTrue($this->may($user, Permission::MembersManage));
    }

    public function test_every_telegram_permission_is_refused_outside_injazedu_even_with_the_feature_on(): void
    {
        $two = $this->tenant('leakage-two');
        $telegram = Capability::where('feature_key', 'telegram_moderation')->pluck('key')->all();
        $this->assertNotEmpty($telegram);
        TenantFeature::forceCreate(['tenant_id' => $two->id, 'feature_key' => 'telegram_moderation', 'enabled' => true]);

        // A role that holds every one of them, a member of it, the organisation's owner and a super admin.
        $holder = $this->signInWith($telegram, $two);
        $owner = User::factory()->create();
        $this->addMember($two, $owner, 'owner');
        $admin = User::factory()->create();
        $admin->forceFill(['is_super_admin' => true])->saveOrFail();

        Filament::setTenant($two);
        foreach ([$holder, $owner, $admin] as $person) {
            foreach ($telegram as $key) {
                $this->assertFalse(Gate::forUser($person)->allows($key) && $this->may($person, Permission::from($key)), $key);
            }
        }
        // The governance permissions are not part of the Telegram feature, so the owner keeps them there.
        $this->assertTrue($this->may($owner, Permission::MembersManage));
        $this->assertTrue($this->may($admin, Permission::MembersManage));
    }

    public function test_a_permission_removed_from_a_role_is_refused_on_the_next_request(): void
    {
        $user = $this->signInWith([Permission::IncidentsView->value, Permission::AlertsView->value]);
        $this->assertTrue($this->may($user, Permission::IncidentsView));

        $role = TenantRole::where('tenant_id', $this->tenant()->id)
            ->whereIn('id', $user->memberships()->pluck('role_id'))->sole();
        TenantRoleCapability::where('role_id', $role->id)->where('capability_key', 'incidents.view')->delete();

        $this->assertFalse($this->may($user, Permission::IncidentsView));
        $this->assertTrue($this->may($user, Permission::AlertsView), 'Only the removed one goes.');
    }

    public function test_the_set_and_the_switches_are_read_once_per_request(): void
    {
        $user = $this->signInWith([Permission::IncidentsView->value, Permission::AlertsView->value, Permission::AttentionView->value]);
        $this->nextRequest();
        $queries = [];
        DB::listen(function ($query) use (&$queries): void {
            $queries[] = $query->sql;
        });

        foreach ([Permission::IncidentsView, Permission::AlertsView, Permission::AttentionView, Permission::IncidentsView, Permission::AlertsView] as $permission) {
            Gate::forUser($user)->allows($permission->value);
        }

        $count = fn (string $table): int => count(array_filter($queries, fn (string $sql): bool => str_contains($sql, $table)));
        $this->assertSame(1, $count('tenant_member_capabilities'), 'The person\'s set is read once.');
        $this->assertSame(1, $count('from "features"'), 'The switches are read once.');
        $this->assertSame(1, $count('from "capabilities"'), 'The catalogue is read once.');
        $this->assertTrue(OrganisationAccess::allows($user, 'incidents.view'));
    }
}
