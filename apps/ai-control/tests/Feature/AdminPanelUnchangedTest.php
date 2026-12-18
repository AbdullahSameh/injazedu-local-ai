<?php

namespace Tests\Feature;

use App\Filament\Pages\Alerts;
use App\Filament\Pages\ClassificationAccuracy;
use App\Filament\Pages\LiveAttentionQueue;
use App\Filament\Pages\PossibleViolations;
use App\Filament\Resources\AlertRules\AlertRuleResource;
use App\Filament\Resources\Incidents\IncidentResource;
use App\Filament\Resources\ModelProfiles\ModelProfileResource;
use App\Filament\Resources\Moderators\ModeratorResource;
use App\Filament\Resources\TelegramChats\TelegramChatResource;
use App\Filament\Resources\Users\UserResource;
use App\Models\AttentionItem;
use App\Models\Moderator;
use App\Models\ModeratorGroupAssignment;
use App\Models\TelegramChat;
use App\Models\TelegramMessage;
use App\Models\TelegramUser;
use App\Models\User;
use Filament\Facades\Filament;
use Filament\Pages\Dashboard;
use Filament\Widgets\AccountWidget;
use Filament\Widgets\FilamentInfoWidget;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Route;
use Illuminate\Testing\TestResponse;
use Livewire\Livewire;
use Tests\TestCase;

/**
 * PF-M3 US6 and C-10: `/admin` keeps every screen, address and navigation entry it had before
 * PF-M3, and gains only the MFA step. The moderator ↔ panel-account link still credits a panel
 * act to its moderator. The /admin requests here are real HTTP requests, so PF-M3's middleware
 * (MFA and the empty-tenant-context assertion) runs.
 */
class AdminPanelUnchangedTest extends TestCase
{
    use DatabaseTransactions;

    private const RESOURCES = [
        AlertRuleResource::class,
        IncidentResource::class,
        ModelProfileResource::class,
        ModeratorResource::class,
        TelegramChatResource::class,
        UserResource::class,
    ];

    private const PAGES = [
        Dashboard::class,
        Alerts::class,
        ClassificationAccuracy::class,
        LiveAttentionQueue::class,
        PossibleViolations::class,
    ];

    /** The navigation as it stood at main before PF-M3: [group, label, path]. */
    private const NAVIGATION = [
        [null, 'Dashboard', '/admin'],
        ['Moderation Intelligence', 'Alerts', '/admin/alerts'],
        ['Moderation Intelligence', 'Classification Accuracy', '/admin/classification-accuracy'],
        ['Moderation Intelligence', 'Live Attention Queue', '/admin/live-attention-queue'],
        ['Moderation Intelligence', 'Possible Violations', '/admin/possible-violations'],
        ['Moderation Intelligence', 'Alert Rules', '/admin/alert-rules'],
        ['Moderation Intelligence', 'Incidents', '/admin/incidents'],
        ['Moderation Intelligence', 'Moderators', '/admin/moderators'],
        ['Moderation Intelligence', 'Telegram Chats', '/admin/telegram-chats'],
        ['Platform', 'Model Profiles', '/admin/model-profiles'],
        ['Platform', 'Users', '/admin/users'],
    ];

    /** Every named /admin route before PF-M3. PF-M3 adds only the MFA set-up route. */
    private const ROUTES_BEFORE = [
        'filament.admin.auth.login',
        'filament.admin.auth.logout',
        'filament.admin.locale',
        'filament.admin.pages.alerts',
        'filament.admin.pages.classification-accuracy',
        'filament.admin.pages.dashboard',
        'filament.admin.pages.live-attention-queue',
        'filament.admin.pages.possible-violations',
        'filament.admin.resources.alert-rules.create',
        'filament.admin.resources.alert-rules.edit',
        'filament.admin.resources.alert-rules.index',
        'filament.admin.resources.incidents.index',
        'filament.admin.resources.incidents.view',
        'filament.admin.resources.model-profiles.create',
        'filament.admin.resources.model-profiles.edit',
        'filament.admin.resources.model-profiles.index',
        'filament.admin.resources.moderators.create',
        'filament.admin.resources.moderators.edit',
        'filament.admin.resources.moderators.index',
        'filament.admin.resources.telegram-chats.edit',
        'filament.admin.resources.telegram-chats.index',
        'filament.admin.resources.users.create',
        'filament.admin.resources.users.edit',
        'filament.admin.resources.users.index',
    ];

    public function test_the_panel_holds_the_pre_pf_m3_classes_and_no_inbox_class(): void
    {
        $panel = Filament::getPanel('admin');

        $this->assertEqualsCanonicalizing(self::RESOURCES, $panel->getResources());
        $this->assertEqualsCanonicalizing(self::PAGES, $panel->getPages());
        $this->assertEqualsCanonicalizing([AccountWidget::class, FilamentInfoWidget::class], $panel->getWidgets());
        foreach ([...$panel->getResources(), ...$panel->getPages(), ...$panel->getWidgets()] as $class) {
            $this->assertStringNotContainsString('\\Inbox\\', $class);
        }
    }

    public function test_the_addresses_are_the_pre_pf_m3_set_plus_the_mfa_step(): void
    {
        $names = collect(Route::getRoutes()->getRoutes())
            ->map(fn ($route): ?string => $route->getName())
            ->filter(fn (?string $name): bool => str_starts_with((string) $name, 'filament.admin.'))
            ->values()
            ->all();

        $this->assertEqualsCanonicalizing(
            [...self::ROUTES_BEFORE, 'filament.admin.auth.multi-factor-authentication.set-up-required'],
            $names,
        );
    }

    public function test_an_enrolled_operator_sees_the_same_navigation_and_reaches_every_screen(): void
    {
        $operator = User::factory()->create();
        $this->assertTrue($operator->is_panel_operator);
        $this->assertNotNull($operator->app_authentication_secret);
        $this->actingAs($operator);

        $this->get('/admin')->assertOk()->assertDontSee('/inbox');
        $navigation = [];
        foreach (Filament::getNavigation() as $group) {
            foreach ($group->getItems() as $item) {
                $navigation[] = [$group->getLabel(), $item->getLabel(), parse_url($item->getUrl(), PHP_URL_PATH)];
            }
        }
        $this->assertSame(self::NAVIGATION, $navigation);

        foreach (self::NAVIGATION as [, $label, $path]) {
            $this->get($path)->assertOk();
        }
        foreach (self::RESOURCES as $resource) {
            $this->get($resource::getUrl('index'))->assertOk();
        }
    }

    public function test_a_linked_operators_dismissal_is_credited_to_their_moderator(): void
    {
        $chat = TelegramChat::forceCreate([
            'chat_id' => -random_int(10_000_000, 2_000_000_000),
            'chat_type' => 'group',
            'title' => 'Unchanged Group',
            'is_monitored' => true,
            'bot_status' => 'administrator',
        ]);
        $moderator = Moderator::create([
            'telegram_user_id' => $this->identity()->id,
            'display_name' => 'Ahmed',
        ]);
        ModeratorGroupAssignment::create([
            'telegram_chat_id' => $chat->id,
            'moderator_id' => $moderator->id,
            'assignment_role' => 'primary',
            'valid_from' => now()->subDay()->format('Y-m-d H:i:s.u'),
        ]);
        $operator = User::factory()->create();
        $moderator->forceFill(['user_id' => $operator->id])->save();
        $item = $this->openItem($chat);
        $this->actingAs($operator->fresh());

        $snapshot = $this->snapshotOf('/admin/live-attention-queue', LiveAttentionQueue::class);
        $mounted = $this->livewireCall($snapshot, 'mountAction', [
            'dismiss_member_discussion', [], ['table' => true, 'recordKey' => $item->id],
        ])->assertOk();
        $this->livewireCall($this->returnedSnapshot($mounted), 'callMountedAction', [])->assertOk();

        $item->refresh();
        $this->assertSame('dismissed', $item->status);
        $this->assertSame($operator->id, (int) $item->closed_by_user_id);
        $this->assertSame($moderator->id, (int) $item->closed_by_moderator_id);
        $assignee = DB::table('attention_item_assignee')->where('attention_item_id', $item->id)->first();
        $this->assertSame($moderator->id, (int) $assignee->assigned_moderator_id);
        $this->assertSame('dismissal', $assignee->assigned_via);
    }

    private function identity(): TelegramUser
    {
        return TelegramUser::forceCreate([
            'tg_user_id' => random_int(10_000_000, 2_000_000_000),
            'is_bot' => false,
        ]);
    }

    private function openItem(TelegramChat $chat): AttentionItem
    {
        $update = DB::table('telegram_updates')->insertGetId([
            'bot_id' => random_int(10_000_000, 2_000_000_000),
            'update_id' => random_int(10_000_000, 2_000_000_000),
            'update_type' => 'message',
            'chat_id' => $chat->chat_id,
            'payload' => json_encode(['message' => []]),
            'received_at' => now(),
        ]);
        $message = TelegramMessage::forceCreate([
            'telegram_chat_id' => $chat->id,
            'message_id' => 1,
            'telegram_user_id' => $this->identity()->id,
            'sent_at' => now()->subMinutes(10),
            'is_service' => false,
            'is_from_moderator' => false,
            'original_text' => 'متى الاختبار؟',
            'normalized_text' => 'متى الاختبار؟',
            'entity_flags' => [],
            'source_update_id' => $update,
        ]);

        return AttentionItem::forceCreate([
            'telegram_chat_id' => $chat->id,
            'telegram_message_id' => $message->message_id,
            'opened_at' => $message->sent_at,
            'source' => 'rule',
            'rule_version' => 1,
            'status' => 'open',
        ]);
    }

    private function snapshotOf(string $path, string $component): array
    {
        $html = $this->get($path)->assertOk()->getContent();
        preg_match_all('/wire:snapshot="([^"]+)"/', $html, $matches);
        foreach ($matches[1] as $encoded) {
            $snapshot = json_decode(htmlspecialchars_decode($encoded, ENT_QUOTES), true, flags: JSON_THROW_ON_ERROR);
            if (app('livewire.factory')->resolveComponentClass($snapshot['memo']['name']) === $component) {
                return $snapshot;
            }
        }

        $this->fail("Missing {$component} snapshot.");
    }

    private function livewireCall(array $snapshot, string $method, array $params): TestResponse
    {
        Livewire::flushState();

        return $this->postJson(Livewire::getUpdateUri(), [
            'components' => [[
                'snapshot' => json_encode($snapshot, JSON_THROW_ON_ERROR),
                'updates' => [],
                'calls' => [['path' => '', 'method' => $method, 'params' => $params]],
            ]],
        ], ['X-Livewire' => 'true']);
    }

    private function returnedSnapshot(TestResponse $response): array
    {
        return json_decode($response->json('components.0.snapshot'), true, flags: JSON_THROW_ON_ERROR);
    }
}
