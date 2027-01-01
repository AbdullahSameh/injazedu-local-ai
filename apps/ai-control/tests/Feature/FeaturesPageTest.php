<?php

namespace Tests\Feature;

use App\Filament\Pages\Features;
use App\Filament\Resources\TelegramChats\Pages\ListTelegramChats;
use App\Filament\Resources\TelegramChats\TelegramChatResource;
use App\Models\AuditEvent;
use App\Models\Feature;
use App\Models\TenantFeature;
use App\Models\User;
use App\Services\FeatureRefused;
use App\Services\FeatureService;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Livewire\Livewire;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.1 T961 (SC-913, FR-931, FR-932, F1–F3, R-12): the Features screen. A switch hides a feature's screens and refuses
 * its addresses from the next request; the confirmation says the bot carries on; another organisation is "not available yet"
 * and refuses a forged switch; every change is audited once.
 */
class FeaturesPageTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;

    private const TELEGRAM = 'telegram_moderation';

    private const SCREEN = '/admin/injazedu/telegram-chats';

    /** A new request reads the switches again (X9). */
    private function nextRequest(): void
    {
        $this->app->instance('request', Request::create('/'));
    }

    /** A member who may see the Telegram groups. */
    private function member(): User
    {
        return $this->signInWith(['telegram_groups.view']);
    }

    private function asSuperAdmin(): User
    {
        $admin = User::factory()->create();
        $admin->forceFill(['is_super_admin' => true])->saveOrFail();

        return $this->openPanel($admin, $this->tenant());
    }

    private function switchEvents(): int
    {
        return AuditEvent::where('action', 'feature.switched')->count();
    }

    public function test_only_a_super_admin_reaches_the_features_screen(): void
    {
        $this->signInWith(['security.manage', 'members.manage', 'role_permissions.manage']);

        $this->get('/admin/injazedu/features')->assertForbidden();
    }

    public function test_the_screen_lists_the_feature_and_every_organisation_with_its_state(): void
    {
        $this->asSuperAdmin();

        Livewire::test(Features::class)
            ->assertSee(__('Telegram moderation screens'))
            ->assertSee($this->tenant()->name)
            ->assertSee($this->tenant('leakage-two')->name)
            ->assertSee(__('On'))
            ->assertSee(__('Not available yet'));
    }

    public function test_off_for_the_system_wins_and_the_group_disappears_from_the_next_request(): void
    {
        $member = $this->member();
        $this->get(self::SCREEN)->assertOk();
        $this->assertTrue(TelegramChatResource::canAccess());

        $this->asSuperAdmin();
        Livewire::test(Features::class)
            ->callAction('switch_system_feature', ['feature' => self::TELEGRAM, 'enabled' => false])->assertNotified(__('Saved'));

        $this->openPanel($member, $this->tenant());
        $this->nextRequest();
        $this->get(self::SCREEN)->assertForbidden();
        $this->nextRequest();
        // Filament builds its menu once per process, and a test is one process; each menu item shows only if canAccess() says yes.
        $this->assertFalse(TelegramChatResource::canAccess(), 'The group is gone from the menu.');
        $this->nextRequest();
        Livewire::test(ListTelegramChats::class)->assertForbidden();
        $this->assertTrue((bool) TenantFeature::where('tenant_id', $this->tenant()->id)->where('feature_key', self::TELEGRAM)->value('enabled'),
            'The organisation kept its own choice: it is on, and still off.');

        // Back on, and the organisation is as it was.
        $this->asSuperAdmin();
        Livewire::test(Features::class)
            ->callAction('switch_system_feature', ['feature' => self::TELEGRAM, 'enabled' => true]);
        $this->openPanel($member, $this->tenant());
        $this->nextRequest();
        $this->get(self::SCREEN)->assertOk();
    }

    public function test_off_for_one_organisation_alone_leaves_the_system_switch_on(): void
    {
        $member = $this->member();
        $injazedu = $this->tenant();
        $this->asSuperAdmin();

        Livewire::test(Features::class)
            ->callTableAction('switch_organisation_feature', $injazedu, ['feature' => self::TELEGRAM, 'enabled' => false])->assertNotified(__('Saved'));

        $this->assertTrue((bool) Feature::findOrFail(self::TELEGRAM)->enabled);
        $this->assertFalse((bool) TenantFeature::where('tenant_id', $injazedu->id)->where('feature_key', self::TELEGRAM)->value('enabled'));
        $this->openPanel($member, $injazedu);
        $this->nextRequest();
        $this->get(self::SCREEN)->assertForbidden();

        $this->asSuperAdmin();
        Livewire::test(Features::class)
            ->callTableAction('switch_organisation_feature', $injazedu, ['feature' => self::TELEGRAM, 'enabled' => true]);
        $this->openPanel($member, $injazedu);
        $this->nextRequest();
        $this->get(self::SCREEN)->assertOk();
    }

    public function test_the_confirmation_says_the_bot_keeps_recording_and_sending_alerts(): void
    {
        $this->asSuperAdmin();
        $said = __('The bot keeps recording messages and sending alerts');

        // The modal's text is in the action itself: the page renders it into the browser's modal.
        $system = Livewire::test(Features::class)->mountAction('switch_system_feature')->instance()->getMountedAction();
        $this->assertStringContainsString($said, (string) $system->getModalDescription());
        $row = Livewire::test(Features::class)->mountTableAction('switch_organisation_feature', $this->tenant())->instance()->getMountedAction();
        $this->assertStringContainsString($said, (string) $row->getModalDescription());
    }

    public function test_another_organisation_shows_not_available_yet_and_refuses_a_forged_switch(): void
    {
        $two = $this->tenant('leakage-two');
        $this->asSuperAdmin();
        $before = $this->switchEvents();
        $service = app(FeatureService::class);

        // Amended by DE-M1a (2026-12-25), FR-1127: the screen lists two features, and neither is offered here.
        // Amended by PF-M4b (2026-12-28), FR-1438: "Channels" is the third. It is on for InjazEdu, and off here.
        $this->assertSame([self::TELEGRAM, 'labelling', 'channels', 'inbox'], $service->features()->pluck('key')->all());
        $this->assertSame(FeatureService::OFF, $service->stateOf($two, 'channels'));
        $this->assertSame(FeatureService::ON, $service->stateOf($this->tenant(), 'channels'));
        // Amended by CM-M3 (2027-01-01), FR-1650: "Inbox" is the fourth, on for InjazEdu and off here.
        $this->assertSame(FeatureService::OFF, $service->stateOf($two, 'inbox'));
        $this->assertSame(FeatureService::ON, $service->stateOf($this->tenant(), 'inbox'));
        $this->assertSame(FeatureService::UNAVAILABLE, $service->stateOf($two, self::TELEGRAM));
        $this->assertSame(FeatureService::UNAVAILABLE, $service->stateOf($two, 'labelling'));
        $this->assertSame(FeatureService::ON, $service->stateOf($this->tenant(), 'labelling'));
        // The row action has no switch for it: the page offers no feature there.
        // Amended by PF-M4b (2026-12-28), FR-1438: it offers the one feature that this organisation can have.
        $offered = Livewire::test(Features::class)->mountTableAction('switch_organisation_feature', $two);
        $html = $offered->getMountedActionModalHtml();
        $this->assertStringContainsString('Channels', $html);
        $this->assertStringNotContainsString('Telegram moderation screens', $html);
        // A forged call is refused by the service itself, and nothing is written.
        foreach ([self::TELEGRAM, 'labelling'] as $feature) {
            try {
                $service->switchOrganisation(Filament::auth()->user(), $two, $feature, true);
                $this->fail('A forged switch must be refused.');
            } catch (FeatureRefused $e) {
                $this->assertSame(__('This feature is not available to this organisation yet.'), $e->getMessage());
            }
        }
        $this->assertSame(0, TenantFeature::where('tenant_id', $two->id)->count());
        $this->assertSame($before, $this->switchEvents());
    }

    public function test_every_change_is_audited_once_and_a_repeat_writes_nothing(): void
    {
        $admin = $this->asSuperAdmin();
        $injazedu = $this->tenant();
        $before = $this->switchEvents();

        $page = Livewire::test(Features::class);
        $page->callAction('switch_system_feature', ['feature' => self::TELEGRAM, 'enabled' => false]);
        $page->callAction('switch_system_feature', ['feature' => self::TELEGRAM, 'enabled' => false]);
        $page->callTableAction('switch_organisation_feature', $injazedu, ['feature' => self::TELEGRAM, 'enabled' => false]);
        $page->callTableAction('switch_organisation_feature', $injazedu, ['feature' => self::TELEGRAM, 'enabled' => false]);

        $this->assertSame($before + 2, $this->switchEvents());
        [$system, $organisation] = AuditEvent::where('action', 'feature.switched')->orderBy('id')->get()->slice(-2)->values()->all();
        $this->assertNull($system->tenant_id);
        $this->assertSame($injazedu->id, (int) $organisation->tenant_id);
        $this->assertEquals(['feature' => self::TELEGRAM, 'enabled' => false], $system->metadata);
        $this->assertEquals(['feature' => self::TELEGRAM, 'enabled' => false], $organisation->metadata);
        $this->assertSame($admin->id, (int) $organisation->actor_user_id);
    }

    public function test_an_unknown_feature_and_a_person_who_is_not_a_super_admin_are_refused(): void
    {
        $service = app(FeatureService::class);
        $admin = $this->asSuperAdmin();
        $before = $this->switchEvents();

        try {
            $service->switchSystem($admin, 'nothing_like_it', false);
            $this->fail('An unknown feature must be refused.');
        } catch (FeatureRefused $e) {
            $this->assertSame(__('Unknown feature.'), $e->getMessage());
        }

        $member = $this->member();
        foreach ([
            fn () => $service->switchSystem($member, self::TELEGRAM, false),
            fn () => $service->switchOrganisation($member, $this->tenant(), self::TELEGRAM, false),
        ] as $forged) {
            try {
                $forged();
                $this->fail('Only a super admin may switch a feature.');
            } catch (FeatureRefused $e) {
                $this->assertSame(__('Only a super admin can switch a feature.'), $e->getMessage());
            }
        }
        $this->assertTrue((bool) Feature::findOrFail(self::TELEGRAM)->enabled);
        $this->assertSame($before, $this->switchEvents());
    }

    public function test_a_person_who_is_not_a_super_admin_cannot_replay_the_switch_on_the_page(): void
    {
        $this->member();

        $this->get('/admin/injazedu/features')->assertForbidden();
        Livewire::test(Features::class)->assertForbidden();
        $this->assertTrue((bool) Feature::findOrFail(self::TELEGRAM)->enabled);
    }

    public function test_a_switch_is_read_from_the_database_on_every_render(): void
    {
        $this->asSuperAdmin();
        $page = Livewire::test(Features::class)->assertSee(__('Telegram moderation screens for the whole system: :state', ['state' => __('on')]));

        DB::table('features')->where('key', self::TELEGRAM)->update(['enabled' => false]);

        $page->call('$refresh')->assertSee(__('Telegram moderation screens for the whole system: :state', ['state' => __('off')]))
            ->assertSee(__('Off for the whole system'));
    }
}
