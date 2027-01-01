<?php

namespace Tests\Feature;

use App\Filament\Pages\ChannelNumberDetails;
use App\Filament\Pages\Channels;
use App\Filament\Pages\Labelling;
use App\Filament\Pages\LabelRoundDetails;
use App\Filament\Pages\LabelRounds;
use App\Filament\Pages\LiveAttentionQueue;
use App\Filament\Pages\MetaAppDetails;
use App\Filament\Pages\MetaApps;
use App\Filament\Pages\WhatsappAccountDetails;
use App\Filament\Resources\Incidents\Actions\AcknowledgeIncidentAction;
use App\Filament\Resources\Incidents\Actions\CloseFalsePositiveAction;
use App\Filament\Resources\Incidents\Actions\OpenIncidentAction;
use App\Filament\Resources\Incidents\Actions\ResolveIncidentAction;
use App\Filament\Resources\Members\MemberActions;
use App\Filament\Resources\Organisations\OrganisationActions;
use App\Filament\Resources\Users\UserActions;
use App\Filament\Resources\Moderators\Pages\EditModerator;
use App\Filament\Resources\TelegramChats\Pages\EditTelegramChat;
use App\Filament\Resources\TelegramChats\Tables\TelegramChatsTable;
use App\Filament\Support\TeamMembershipActions;
use App\Models\Moderator;
use App\Models\TelegramChat;
use App\Models\TelegramUser;
use App\Models\User;
use App\Support\Permission;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Http\Request;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use ReflectionMethod;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\Support\AccessMap;
use Tests\Support\LivewireRequests;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.1 T928 (SC-902, SC-904; X6, X7), driven by AccessMap: with one permission, and the one that shows its screen,
 * exactly that screen and action work. With all but that one, exactly that one is refused, by address, by action and
 * by a forged update. The menu shows only what can be opened, the Admin role keeps everything `/admin` offered
 * before except the Platform screens, and the Platform screens are refused to the owner.
 */
class PermissionMatrixTest extends TestCase
{
    use DatabaseTransactions;
    use LivewireRequests;
    use SeedsLabelRounds;
    use SeedsChannels;
    use SignsIn;
    use UsesTenancyFixtures;

    private function nextRequest(): void
    {
        $this->app->instance('request', Request::create('/'));
    }

    /** @return list<string> */
    private function allBut(string $permission): array
    {
        return array_values(array_diff(Permission::keys(), [$permission]));
    }

    /** @return list<string> */
    private function only(string $permission): array
    {
        return array_values(array_unique([$permission, Permission::from($permission)->screenPermission()->value]));
    }

    public static function screens(): array
    {
        return array_map(fn (string $path, ?string $permission): array => [$path, $permission], array_keys(AccessMap::SCREENS), AccessMap::SCREENS);
    }

    #[DataProvider('screens')]
    public function test_a_screen_opens_with_its_permission_alone_and_not_without_it(string $path, string $permission): void
    {
        $url = "/admin/injazedu{$path}";
        if ($permission === AccessMap::PLATFORM) {
            $this->signInAsSuperAdmin();
            $this->get($url)->assertOk();
            $this->signInWith(Permission::keys());
            $this->get($url)->assertForbidden();

            return;
        }

        $this->signInWith($this->only($permission));
        $this->get($url)->assertOk();

        foreach (AccessMap::SCREENS as $other => $otherPermission) {
            if ($other === $path || $otherPermission === AccessMap::PLATFORM || ! $this->isRefusedWith($permission, $otherPermission)) {
                continue;
            }
            $this->get("/admin/injazedu{$other}")->assertForbidden();
        }

        $this->signInWith($this->allBut($permission));
        $this->get($url)->assertForbidden();
    }

    /** True when the one permission cannot open that other screen: they are not the same, and it does not imply it. */
    private function isRefusedWith(string $given, string $other): bool
    {
        return $given !== $other && Permission::from($given)->screenPermission()->value !== $other;
    }

    #[DataProvider('screens')]
    public function test_a_forged_update_is_refused_to_a_person_without_the_permission(string $path, string $permission): void
    {
        $this->signInAsSuperAdmin();
        $snapshot = $this->snapshotAt("/admin/injazedu{$path}", AccessMap::SCREEN_PAGES[$path]);

        $this->signInWith($permission === AccessMap::PLATFORM ? Permission::keys() : $this->allBut($permission));

        $this->updateWith($snapshot)->assertForbidden();
    }

    public function test_the_menu_shows_only_what_can_be_opened(): void
    {
        $this->signInWith([Permission::IncidentsView->value]);

        $html = $this->get('/admin/injazedu')->assertOk()->getContent();

        $this->assertStringContainsString('/admin/injazedu/incidents', $html);
        foreach (array_keys(AccessMap::SCREENS) as $path) {
            if ($path !== '/incidents') {
                $this->assertStringNotContainsString("/admin/injazedu{$path}", $html, $path);
            }
        }
    }

    public function test_the_admin_role_opens_everything_but_the_platform_screens(): void
    {
        $this->signInAsModerator();

        foreach (AccessMap::SCREENS as $path => $permission) {
            $response = $this->get("/admin/injazedu{$path}");
            $permission === AccessMap::PLATFORM ? $response->assertForbidden() : $response->assertOk();
        }
    }

    public function test_the_owner_is_refused_the_platform_screens(): void
    {
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $this->actingAs($owner);

        foreach (AccessMap::SCREENS as $path => $permission) {
            $response = $this->get("/admin/injazedu{$path}");
            $permission === AccessMap::PLATFORM ? $response->assertForbidden() : $response->assertOk();
        }
    }

    /** @return array<string, Action> */
    private function actions(): array
    {
        $this->signInAsSuperAdmin();
        $table = fn (string $page): \Filament\Tables\Table => Livewire::test($page)->instance()->getTable();
        $queue = $table(LiveAttentionQueue::class);
        $chats = new ReflectionMethod(TelegramChatsTable::class, 'useAsDestination');
        $stop = new ReflectionMethod(TelegramChatsTable::class, 'stopUsingAsDestination');
        // Amended by DE-M1a (2026-12-25), FR-1126: the labelling actions. One round is enough for its own page.
        $round = Livewire::test(LabelRoundDetails::class, ['round' => (string) $this->labelRound('closed')->number])->instance();
        // Amended by CM-M2 (2026-12-30), 023 A5, R8: the acts that are on the page of a number or an account only.
        $owner = $this->managerOf($this->tenant());
        $number = $this->number($owner, $this->tenant(), $this->account($owner, $this->tenant(), $this->app_($this->tenant(), $owner)));
        $this->signInAsSuperAdmin();
        $details = Livewire::test(ChannelNumberDetails::class, ['number' => (string) $number->id]);
        $accountPage = Livewire::test(WhatsappAccountDetails::class, ['account' => (string) $number->whatsapp_account_id]);

        return [
            'dismiss_not_a_question' => $queue->getAction('dismiss_not_a_question'),
            'dismiss_member_discussion' => $queue->getAction('dismiss_member_discussion'),
            'dismiss_member_answered' => $queue->getAction('dismiss_member_answered'),
            'dismiss_message_removed' => $queue->getAction('dismiss_message_removed'),
            'open_item_by_hand' => $queue->getAction('open_item_by_hand'),
            'open_incident' => OpenIncidentAction::forQueueRow(),
            'flag_message' => OpenIncidentAction::forPossibleViolationRow(),
            'acknowledge_incident' => AcknowledgeIncidentAction::make(),
            'resolve_incident' => ResolveIncidentAction::make(),
            'close_false_positive' => CloseFalsePositiveAction::make(),
            'use_as_alert_destination' => $chats->invoke(null),
            'stop_using_as_alert_destination' => $stop->invoke(null),
            'add_member' => TeamMembershipActions::add('add_member', 'Add', fn (): array => []),
            'add_to_group' => TeamMembershipActions::add('add_to_group', 'Add', fn (): array => []),
            'end_membership' => TeamMembershipActions::end(),
            'replace_membership' => TeamMembershipActions::replace(),
            'addMember' => MemberActions::addMember(),
            'start_label_round' => Livewire::test(LabelRounds::class)->instance()->getAction('start_label_round'),
            'settle_disagreement' => $round->getTable()->getAction('settle_disagreement'),
            'export_label_counts' => $round->getAction('export_label_counts'),
            'close_label_round' => $round->getAction('close_label_round'),
            'correct_last_label' => Livewire::test(Labelling::class)->instance()->getAction('correct_last_label'),
            // Amended by PF-M4b (2026-12-28), FR-1437: every act of the Channels page.
            ...$this->channelActions(Livewire::test(Channels::class), array_values(array_diff(array_keys(AccessMap::ACTIONS, 'channels.manage', true), ['send_test_message', 'more_templates']))),
            ...$this->channelActions($details, ['send_test_message']),
            ...$this->channelActions($accountPage, ['more_templates']),
        ];
    }

    /**
     * @param  list<string>  $names
     * @return array<string, Action>
     */
    private function channelActions(Testable $page, array $names): array
    {
        return array_combine($names, array_map(fn (string $name): Action => $page->instance()->getAction($name), $names));
    }

    public function test_each_action_works_with_its_permission_alone_and_not_without_it(): void
    {
        $actions = $this->actions();
        // The member and role row actions follow the policy's own rules (R, B), proved in the Members and Roles tests (T946, T945).
        $rowActions = ['changeRole', 'endMembership', 'makeOwner', 'reset_role', 'archive_role'];
        // The Platform actions follow one rule, tested in test_the_platform_actions_are_for_the_super_admin_alone.
        $platformActions = ['nameOwner', 'suspend', 'reactivate', 'reset_authenticator', 'unlock_sign_in', 'set_platform_minimum'];
        // The sign-in pages' header actions are proved on those pages (SecurityPagesTest, T956), and `resend` is a sign-in step (X3).
        $signInActions = ['switch_app', 'switch_email_code', 'send_test_email', 'confirm_test_email', 'set_super_admin_minimum', 'set_own_minimum', 'resend'];
        // CM-M3 (2027-01-01): the language in the user's menu is everybody's own choice, and needs no permission.
        $signInActions[] = 'locale';
        // PF-M3.1 T961 (2026-12-20): the two feature switches are Platform actions too, proved in FeaturesPageTest.
        $platformActions[] = 'switch_system_feature';
        $platformActions[] = 'switch_organisation_feature';
        // PF-M4b (2026-12-28): the acts of a super admin on channels and Meta apps, in the same test.
        array_push($platformActions, 'look_for_owner_again', 'suspend_account', 'resume_account', 'add_platform_app', 'give_app', 'withdraw_app');
        // DE-M1a (2026-12-25): `save_label` only submits the page's form. `LabelService` checks the person again, proved in LabellingPageTest.
        $formButtons = ['save_label'];
        $this->assertEqualsCanonicalizing(
            array_keys(AccessMap::ACTIONS), [...array_keys($actions), ...$rowActions, ...$platformActions, ...$signInActions, ...$formButtons],
        );

        foreach ($actions as $name => $action) {
            $permission = AccessMap::ACTIONS[$name];

            $this->signInWith($this->only($permission));
            $this->nextRequest();
            $this->assertTrue($action->getAuthorizationResponse()->allowed(), "{$name} with {$permission}");

            $this->signInWith($this->allBut($permission));
            $this->nextRequest();
            $this->assertFalse($action->getAuthorizationResponse()->allowed(), "{$name} without {$permission}");
        }
    }

    /** PF-M3.1 T941–T942 (P1, P4, P6). No permission, and no role, can hold a Platform action. */
    public function test_the_platform_actions_are_for_the_super_admin_alone(): void
    {
        $tenant = $this->tenant('leakage-two');
        $target = User::factory()->create();
        // PF-M4b (2026-12-28), FR-1437: on a platform app, also the acts that a member may do on an own app.
        $this->signInAsSuperAdmin();
        $details = Livewire::test(MetaAppDetails::class, ['app' => (string) $this->app_(null)->id]);
        $channels = [
            ...$this->channelActions(Livewire::test(Channels::class), ['look_for_owner_again', 'suspend_account', 'resume_account']),
            ...$this->channelActions(Livewire::test(MetaApps::class), ['add_platform_app']),
            ...array_values($this->channelActions($details, [
                'give_app', 'withdraw_app', 'look_for_owner_again', 'rename_meta_app', 'switch_meta_app', 'set_app_secret', 'end_former_secret',
                'revoke_app_secret', 'make_verify_token', 'revoke_verify_token', 'switch_webhook_address', 'switch_receiving',
            ])),
        ];
        $actions = fn () => [
            ...$channels,
            MemberActions::nameOwner(),
            OrganisationActions::suspend()->record($tenant),
            OrganisationActions::reactivate()->record($tenant),
            UserActions::resetAuthenticator()->record($target),
            UserActions::unlock()->record($target),
            OrganisationActions::platformMinimum()->record($tenant),
        ];

        $this->signInWith(Permission::keys());
        $this->nextRequest();
        foreach ($actions() as $action) {
            $this->assertFalse($action->getAuthorizationResponse()->allowed(), $action->getName().' with every permission');
        }

        $this->signInAsSuperAdmin();
        $this->nextRequest();
        foreach ($actions() as $action) {
            $this->assertTrue($action->getAuthorizationResponse()->allowed(), $action->getName().' as the super admin');
        }
    }

    public function test_a_group_page_opens_for_viewers_and_saves_only_for_managers(): void
    {
        $chat = TelegramChat::forceCreate([
            'chat_id' => -random_int(10_000_000, 2_000_000_000), 'chat_type' => 'group',
            'title' => 'Read only group', 'is_monitored' => false, 'bot_status' => 'administrator',
        ]);
        $url = "/admin/injazedu/telegram-chats/{$chat->id}/edit";

        $this->signInWith([Permission::TelegramGroupsView->value]);
        $this->get($url)->assertOk();
        $snapshot = $this->snapshotAt($url, EditTelegramChat::class);
        $this->updateWith($snapshot, 'save')->assertForbidden();
        $this->updateWith($snapshot, 'saveFormComponentOnly', [null])->assertForbidden();

        $this->signInWith([Permission::TelegramGroupsView->value, Permission::TelegramGroupsManage->value]);
        $this->get($url)->assertOk();
        $this->updateWith($this->snapshotAt($url, EditTelegramChat::class), 'save')->assertOk();

        $this->signInWith($this->allBut(Permission::TelegramGroupsView->value));
        $this->get($url)->assertForbidden();
    }

    public function test_a_moderator_page_opens_for_viewers_and_saves_only_for_managers(): void
    {
        $moderator = Moderator::create([
            'telegram_user_id' => TelegramUser::forceCreate(['tg_user_id' => random_int(10_000_000, 2_000_000_000), 'is_bot' => false])->id,
            'display_name' => 'Read only moderator',
        ]);
        $url = "/admin/injazedu/moderators/{$moderator->id}/edit";

        $this->signInWith([Permission::ModeratorsView->value]);
        $this->get($url)->assertOk();
        $this->updateWith($this->snapshotAt($url, EditModerator::class), 'save')->assertForbidden();

        $this->signInWith([Permission::ModeratorsView->value, Permission::ModeratorsManage->value]);
        $this->updateWith($this->snapshotAt($url, EditModerator::class), 'save')->assertOk();
    }
}
