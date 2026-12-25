<?php

namespace Tests\Feature;

use App\Filament\Pages\Labelling;
use App\Filament\Pages\LabelRounds;
use App\Models\Feature;
use App\Models\TenantFeature;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Http\Request;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Support\SignsIn;
use Tests\TestCase;

/** DE-M1a T1126 (SC-1111, FR-1126, FR-1127; contracts/labelling.md X1, X2): by address, by update and in the menu. */
class LabellingAccessTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;

    private const SCREENS = ['labels.create' => ['labelling', Labelling::class], 'label_rounds.manage' => ['label-rounds', LabelRounds::class]];

    /** @param  list<string>  $open the permissions whose screens must open */
    private function assertOpens(array $open, string $why): void
    {
        foreach (self::SCREENS as $permission => [$slug, $page]) {
            $this->app->instance('request', Request::create('/'));
            $yes = in_array($permission, $open, true);
            $this->get("/admin/injazedu/{$slug}")->assertStatus($yes ? 200 : 403);
            $this->app->instance('request', Request::create('/'));
            $yes ? Livewire::test($page)->assertOk() : Livewire::test($page)->assertForbidden();
            $this->assertSame($yes, $page::canAccess(), "{$why}: {$slug} in the menu");
        }
    }

    /** @return array<string, array{0: string, 1: list<string>}> */
    public static function roles(): array
    {
        $both = ['labels.create', 'label_rounds.manage'];

        return ['owner' => ['owner', $both], 'admin' => ['admin', $both], 'agent' => ['agent', []], 'telegram moderator' => ['telegram_moderator', []]];
    }

    #[DataProvider('roles')]
    public function test_each_starting_role(string $role, array $open): void
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user, $role);
        $this->openPanel($user, $this->tenant());
        $this->assertOpens($open, $role);
    }

    public function test_each_permission_opens_its_own_screen_alone_and_a_super_admin_opens_both(): void
    {
        foreach (array_keys(self::SCREENS) as $permission) {
            $this->signInWith([$permission]);
            $this->assertOpens([$permission], $permission);
        }
        $this->signInWith(['attention.view', 'attention.manage', 'incidents.view', 'moderators.manage']);
        $this->assertOpens([], 'moderation permissions');
        $this->signInAsSuperAdmin();
        $this->assertOpens(array_keys(self::SCREENS), 'super admin');
    }

    public function test_the_switches_close_both_screens_for_everyone(): void
    {
        $this->signInAsSuperAdmin();
        foreach ([
            TenantFeature::where('tenant_id', $this->tenant()->id)->where('feature_key', 'labelling')->sole(),
            Feature::findOrFail('labelling'),
        ] as $switch) {
            $switch->forceFill(['enabled' => false])->saveOrFail();
            $this->assertOpens([], 'switched off');
            $switch->forceFill(['enabled' => true])->saveOrFail();
            $this->assertOpens(array_keys(self::SCREENS), 'switched on');
        }
    }

    public function test_no_other_organisation_has_the_screens_even_with_its_switch_on(): void
    {
        $two = $this->tenant('leakage-two');
        TenantFeature::forceCreate(['tenant_id' => $two->id, 'feature_key' => 'labelling', 'enabled' => true]);
        $owner = User::factory()->create();
        $this->addMember($two, $owner, 'owner');
        $this->openPanel($owner, $two);
        foreach (self::SCREENS as [$slug, $page]) {
            $this->get("/admin/leakage-two/{$slug}")->assertForbidden();
            $this->get("/admin/injazedu/{$slug}")->assertNotFound();
        }
        $this->get('/admin/leakage-two')->assertOk()->assertDontSee('/label-rounds')->assertDontSee('/labelling');
    }
}
