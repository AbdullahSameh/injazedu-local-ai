<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Filament\Pages\LiveAttentionQueue;
use App\Models\AttentionItem;
use App\Models\ModelProfile;
use App\Models\Moderator;
use App\Models\ModeratorGroupAssignment;
use App\Models\TelegramChat;
use App\Models\TelegramMessage;
use App\Models\TelegramUser;
use App\Models\User;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Route;
use Illuminate\Testing\TestResponse;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\BuildsIncidentWordingFixtures;
use Tests\Feature\Concerns\SeedsAlerts;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * Amended by PF-M3.1 (2026-12-20), FR-953, A1–A4. The 25 old addresses replace the
 * two-panel inventory. The linked moderator's dismissal still uses real HTTP and Livewire.
 *
 * Extended by PF-M3.1 (2026-12-20), T941–T942: the Platform menu gains Organisations and Permissions, in this order.
 * Extended by PF-M3.1 (2026-12-20), T948: the Organisation menu gains Roles, after Members.
 * Extended by PF-M3.1 (2026-12-20), T955–T956: Organisation gains Security, and Platform gains System security, after Permissions.
 * Extended by PF-M3.1 (2026-12-20), T961–T962: Platform gains Features, between Permissions and System security.
 * Extended by PF-M3.2 (2026-12-24), T1019, T1023, T1025: Platform gains System health and Audit history, after
 * System security, and Organisation gains Audit history, last.
 */
class OldAddressesTest extends TestCase
{
    use BuildsIncidentWordingFixtures;
    use DatabaseTransactions;
    use SeedsAlerts;
    use SignsIn;

    private const SCREENS = [
        'alert-rules' => 'resources.alert-rules.index',
        'alert-rules/create' => 'resources.alert-rules.create',
        'alert-rules/{id}/edit' => 'resources.alert-rules.edit',
        'alerts' => 'pages.alerts',
        'classification-accuracy' => 'pages.classification-accuracy',
        'incidents' => 'resources.incidents.index',
        'incidents/{id}' => 'resources.incidents.view',
        'live-attention-queue' => 'pages.live-attention-queue',
        'model-profiles' => 'resources.model-profiles.index',
        'model-profiles/create' => 'resources.model-profiles.create',
        'model-profiles/{id}/edit' => 'resources.model-profiles.edit',
        'moderators' => 'resources.moderators.index',
        'moderators/create' => 'resources.moderators.create',
        'moderators/{id}/edit' => 'resources.moderators.edit',
        'possible-violations' => 'pages.possible-violations',
        'telegram-chats' => 'resources.telegram-chats.index',
        'telegram-chats/{id}/edit' => 'resources.telegram-chats.edit',
        'users' => 'resources.users.index',
        'users/create' => 'resources.users.create',
        'users/{id}/edit' => 'resources.users.edit',
    ];

    public static function screens(): iterable
    {
        foreach (self::SCREENS as $path => $route) {
            yield $path => [$path, $route];
        }
    }

    private function recordId(string $path): int
    {
        return match (explode('/', $path)[0]) {
            'alert-rules' => $this->seedRule($this->makeGroup()),
            'incidents' => $this->makeIncidentWithEveryEvidenceKind()->id,
            'model-profiles' => ModelProfile::create([
                'name' => 'old-address-'.bin2hex(random_bytes(4)), 'provider' => 'fake',
                'model' => 'fake-model', 'role' => 'llm', 'params' => [], 'is_active' => false,
            ])->id,
            'moderators' => Moderator::create([
                'telegram_user_id' => $this->identity()->id, 'display_name' => 'Ahmed',
            ])->id,
            'telegram-chats' => $this->makeGroup()->id,
            'users' => User::factory()->create()->id,
        };
    }

    private function signInReturningTo(string $url): void
    {
        // Amended by PF-M3.1 (2026-12-20), T958: this account signs in with a code, so it holds an authenticator.
        $user = User::factory()->withAuthenticator()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        Livewire::test(Login::class)
            ->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors()
            ->set('data.multiFactor.app.code', AppAuthentication::make()->getCurrentCode($user))
            ->call('authenticate')->assertHasNoErrors()->assertRedirect(url($url));
        $this->assertAuthenticatedAs($user);
    }

    #[DataProvider('screens')]
    public function test_old_screen_before_and_after_sign_in(string $path, string $route): void
    {
        if (str_contains($path, '{id}')) {
            $path = str_replace('{id}', (string) $this->recordId($path), $path);
        }
        $path .= '?filters%5Bstatus%5D%5Bvalue%5D=open&search=a%20b';
        $old = "/admin/{$path}";
        $target = "/admin/injazedu/{$path}";

        $this->get($old)->assertStatus(302)->assertRedirect($target);
        $this->get($target)->assertStatus(302)->assertRedirect('/admin/login')
            ->assertSessionHas('url.intended', url($target));
        $this->signInReturningTo($target);
        $this->get($target)->assertOk();
        $this->assertSame("filament.admin.{$route}", Route::currentRouteName());

        $this->get($old)->assertStatus(302)->assertRedirect($target);
        $this->get($target)->assertOk();
        $this->assertSame("filament.admin.{$route}", Route::currentRouteName());
    }

    public function test_the_old_dashboard_lands_on_home_and_inbox_only_redirects(): void
    {
        $this->assertSame(['admin'], array_keys(Filament::getPanels()));
        $this->assertSame([], Filament::getPanel('admin')->getWidgets());
        $inbox = ['/inbox', '/inbox/injazedu', '/inbox/injazedu/members', '/inbox/login'];
        foreach ($inbox as $path) {
            $this->get($path)->assertStatus(302)->assertRedirect('/admin');
        }

        $this->post('/inbox/logout')->assertStatus(302)->assertRedirect('/admin');
        $this->post('/inbox/locale/ar')->assertStatus(302)->assertRedirect('/admin');
        $this->get('/inbox/injazedu/members?tab=one')->assertStatus(302)->assertRedirect('/admin?tab=one');
        $this->get('/admin?tab=one')->assertRedirect('/admin/login');
        $this->signInReturningTo('/admin?tab=one');
        $this->get('/admin?tab=one')->assertStatus(302)->assertRedirect('/admin/injazedu?tab=one');
        // Amended by CM-M3 (2027-01-01), P1: the organisation's own inbox is in the menu now. The old panel's address is not.
        $this->get('/admin/injazedu?tab=one')->assertOk()->assertSee('Home')->assertDontSee(url('/inbox'))->assertSee('/admin/injazedu/inbox');
        foreach ($inbox as $path) {
            $this->get($path)->assertStatus(302)->assertRedirect('/admin');
        }
    }

    public function test_the_four_non_tenant_addresses_keep_their_paths_and_methods(): void
    {
        foreach ([
            'auth.login' => ['GET', 'login'],
            'auth.logout' => ['POST', 'logout'],
            'locale' => ['POST', 'locale/{locale}'],
            'auth.multi-factor-authentication.set-up-required' => ['GET', 'multi-factor-authentication/set-up'],
        ] as $name => [$method, $path]) {
            $route = Route::getRoutes()->getByName("filament.admin.{$name}");
            $this->assertSame("admin/{$path}", $route->uri());
            $this->assertContains($method, $route->methods());
        }

        $this->get('/admin/login?tab=one')->assertOk();
        $this->get('/admin/multi-factor-authentication/set-up?tab=one')->assertRedirect('/admin/login');
        $this->post('/admin/locale/ar?tab=one')->assertRedirect('/admin/login');
        $this->post('/admin/logout?tab=one')->assertRedirect('/admin/login');
        $this->signInAsModerator();
        $this->get('/admin/login?tab=one')->assertRedirect();
        // Amended by PF-M3.1 (2026-12-20), T954: the set-up page opens only for someone who must set up, so an Admin at level 1 is sent on.
        $this->get('/admin/multi-factor-authentication/set-up?tab=one')->assertRedirect('/admin/injazedu');
        $this->post('/admin/locale/ar?tab=one')->assertCookie('panel_locale', 'ar');
        $this->post('/admin/logout?tab=one')->assertRedirect('/admin/login');
        $this->assertGuest();
    }

    public function test_the_moved_screens_are_in_menu_order(): void
    {
        $this->signInAsSuperAdmin();
        $this->get('/admin/injazedu')->assertOk();

        $menu = [];
        foreach (Filament::getNavigation() as $group) {
            foreach ($group->getItems() as $item) {
                $menu[(string) $group->getLabel()][] = parse_url($item->getUrl(), PHP_URL_PATH);
            }
        }
        $this->assertSame([
            '' => ['/admin/injazedu'],
            // Amended by CM-M3 (2027-01-01), FR-1601: the Inbox group, between Home and the moderation groups.
            'Inbox' => ['/admin/injazedu/inbox'],
            'Telegram groups' => [
                '/admin/injazedu/live-attention-queue', '/admin/injazedu/incidents',
                '/admin/injazedu/possible-violations', '/admin/injazedu/classification-accuracy',
                '/admin/injazedu/telegram-chats', '/admin/injazedu/moderators',
                '/admin/injazedu/alerts', '/admin/injazedu/alert-rules',
            ],
            // Amended by DE-M1a (2026-12-25), FR-1126: the Labelling group.
            'Labelling' => ['/admin/injazedu/labelling', '/admin/injazedu/label-rounds'],
            // Amended by PF-M4b (2026-12-28), FR-1427: Channels, and Meta apps under Platform.
            'Organisation' => ['/admin/injazedu/members', '/admin/injazedu/roles', '/admin/injazedu/security', '/admin/injazedu/audit-history', '/admin/injazedu/channels'],
            'Platform' => [
                '/admin/injazedu/organisations', '/admin/injazedu/users', '/admin/injazedu/meta-apps',
                '/admin/injazedu/permissions', '/admin/injazedu/features', '/admin/injazedu/system-security',
                '/admin/injazedu/system-health', '/admin/injazedu/system-audit-history', '/admin/injazedu/model-profiles',
            ],
        ], $menu);
    }

    public function test_every_alert_link_is_in_the_screen_inventory(): void
    {
        $source = file_get_contents(base_path('../ai-api/app/application/moderation/alert_render.py'));
        preg_match_all('~["\'](/admin/[^"\']+)["\']~', $source, $links);
        $this->assertEqualsCanonicalizing([
            '/admin/incidents/{id}', '/admin/live-attention-queue', '/admin/telegram-chats/{id}/edit',
        ], $links[1]);
        foreach ($links[1] as $path) {
            $this->assertArrayHasKey(substr($path, strlen('/admin/')), self::SCREENS);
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
        $operator = $this->signInAsModerator();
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
        $html = $this->followingRedirects()->get($path)->assertOk()->getContent();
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
