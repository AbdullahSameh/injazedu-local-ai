<?php

namespace Tests\Feature;

use App\Filament\Pages\Channels;
use App\Filament\Pages\MetaAppDetails;
use App\Filament\Pages\MetaApps;
use App\Filament\Resources\Moderators\Pages\EditModerator;
use App\Filament\Resources\Moderators\Pages\ListModerators;
use App\Filament\Resources\Moderators\RelationManagers\AssignmentsRelationManager;
use App\Filament\Resources\TelegramChats\Pages\EditTelegramChat;
use App\Filament\Resources\TelegramChats\Pages\ListTelegramChats;
use App\Models\AuditEvent;
use App\Models\ChannelToken;
use App\Models\MetaApp;
use App\Models\MetaQuestion;
use App\Models\Moderator;
use App\Models\TelegramChat;
use App\Models\TelegramUser;
use App\Models\User;
use App\Models\WhatsappConnection;
use Filament\Actions\Testing\TestAction;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Bus;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Queue;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Support\AccessMap;
use Tests\TestCase;
use Tests\Support\SignsIn;

/**
 * T056 (US5): standing prohibitions, restated because this milestone triples the panel's
 * surface (`control-panel-moderation.md` §4, FR-050, SC-022) — no platform call, no model call,
 * no bulk-derivation action anywhere in the panel.
 */
class PanelModerationGuardsTest extends TestCase
{
    use SeedsChannels;
    use SignsIn;

    use DatabaseTransactions;


    private function makeChat(array $overrides = []): TelegramChat
    {
        return TelegramChat::forceCreate(array_merge([
            'chat_id' => -random_int(10_000_000, 2_000_000_000),
            'chat_type' => 'group',
            'title' => 'Guarded Group',
            'is_monitored' => false,
        ], $overrides));
    }

    private function makeModerator(): Moderator
    {
        $identity = TelegramUser::forceCreate([
            'tg_user_id' => random_int(10_000_000, 2_000_000_000),
            'is_bot' => false,
            'first_seen_at' => now(),
            'last_seen_at' => now(),
        ]);

        return Moderator::create([
            'telegram_user_id' => $identity->id,
            'display_name' => 'Guarded Moderator',
        ]);
    }

    /** @return array<int, string> */
    private function forbiddenActionNames(): array
    {
        return ['derive', 'rederive', 'derive_messages', 'bulk_derive', 'sync', 'run_command'];
    }

    public function test_no_bulk_derivation_action_exists_on_the_groups_screens(): void
    {
        $this->signInAsModerator();
        $chat = $this->makeChat();

        $list = Livewire::test(ListTelegramChats::class);
        $edit = Livewire::test(EditTelegramChat::class, ['record' => $chat->getRouteKey()]);

        foreach ($this->forbiddenActionNames() as $name) {
            $list->assertTableActionDoesNotExist($name);
            $edit->assertActionDoesNotExist($name);
        }
    }

    public function test_no_bulk_derivation_action_exists_on_the_moderators_screens(): void
    {
        $this->signInAsModerator();
        $moderator = $this->makeModerator();

        $list = Livewire::test(ListModerators::class);
        $edit = Livewire::test(EditModerator::class, ['record' => $moderator->getRouteKey()]);
        $assignments = Livewire::test(AssignmentsRelationManager::class, [
            'ownerRecord' => $moderator,
            'pageClass' => EditModerator::class,
        ]);

        foreach ($this->forbiddenActionNames() as $name) {
            $list->assertTableActionDoesNotExist($name);
            $edit->assertActionDoesNotExist($name);
            $assignments->assertTableActionDoesNotExist($name);
        }
    }

    public function test_switching_measurement_makes_no_platform_call_and_starts_no_job(): void
    {
        $this->signInAsModerator();
        Http::preventStrayRequests();
        Queue::fake();

        $chat = $this->makeChat();

        Livewire::test(EditTelegramChat::class, ['record' => $chat->getRouteKey()])
            ->fillForm(['is_monitored' => true])
            ->call('save')
            ->assertHasNoFormErrors();

        Http::assertNothingSent();
        Queue::assertNothingPushed();
    }

    /** PF-M4b T1449 (P5, FR-1434, S3): a channel is only written down. Nothing is asked of Meta, and no job or event carries a secret. */
    public function test_connecting_a_channel_makes_no_call_and_starts_no_job(): void
    {
        $this->signInAsSuperAdmin();
        Http::preventStrayRequests();
        Queue::fake();
        Bus::fake();
        $before = AuditEvent::count();

        $this->submit(Livewire::test(MetaApps::class), 'add_platform_app', ['name' => 'Shared', 'meta_app_id' => $id = $this->metaId(), 'value' => self::APP_SECRET])->assertHasNoErrors();
        $app = MetaApp::where('meta_app_id', $id)->sole();
        $page = fn () => Livewire::test(MetaAppDetails::class, ['app' => (string) $app->id]);
        $this->submit($page(), 'give_app', ['organisation' => $this->tenant()->id])->assertHasNoErrors();
        $this->submit($page(), 'make_verify_token', [], ['address' => $app->mainAddress->id]);
        $this->submit(Livewire::test(Channels::class), 'add_access_token', ['app_id' => $app->id, 'value' => self::ACCESS_TOKEN])->assertHasNoErrors();
        $this->submit(Livewire::test(Channels::class), 'add_whatsapp_account', ['name' => 'Main', 'waba_id' => $this->metaId(), 'app_id' => $app->id])->assertHasNoErrors();
        $this->submit(Livewire::test(Channels::class), 'add_own_app', ['name' => 'Own', 'meta_app_id' => $this->metaId(), 'value' => self::APP_SECRET])->assertHasNoErrors();

        $this->assertGreaterThanOrEqual($before + 6, AuditEvent::count());
        Http::assertNothingSent();
        Queue::assertNothingPushed();
        Bus::assertNothingDispatched();
        // Amended by CM-M2 (2026-12-30), 023 N5: a question to Meta is a row, and the worker asks it. No job starts here either.
        $token = ChannelToken::where('app_id', $app->id)->sole();
        $connection = WhatsappConnection::where('app_id', $app->id)->sole();
        $this->submit(Livewire::test(Channels::class), 'choose_token', ['token_id' => $token->id], ['connection' => $connection->id])->assertHasNoErrors();
        $this->assertSame(['connection'], MetaQuestion::where('connection_id', $connection->id)->whereNull('answered_at')->pluck('kind')->all());
        $this->metaAnswered(MetaQuestion::where('connection_id', $connection->id)->sole()->id, 'ok', ago: 60);
        Livewire::test(Channels::class)->callAction(TestAction::make('test_connection')->arguments(['connection' => $connection->id]))->assertNotified('Asking Meta…');
        $this->assertSame(2, MetaQuestion::where('connection_id', $connection->id)->count());
        Http::assertNothingSent();
        Queue::assertNothingPushed();
        Bus::assertNothingDispatched();
        // Every action of the panel is in this list (AccessWalkTest), and none of these is there.
        foreach ($this->forbiddenActionNames() as $name) {
            $this->assertArrayNotHasKey($name, AccessMap::ACTIONS);
        }
    }

    public function test_mapping_a_moderator_makes_no_platform_call_and_starts_no_job(): void
    {
        $this->signInAsModerator();
        Http::preventStrayRequests();
        Queue::fake();

        $this->makeModerator();

        Http::assertNothingSent();
        Queue::assertNothingPushed();
    }

    public function test_adding_a_team_member_makes_no_platform_call_and_starts_no_job(): void
    {
        $this->signInAsModerator();
        Http::preventStrayRequests();
        Queue::fake();

        $moderator = $this->makeModerator();
        $chat = $this->makeChat(['is_monitored' => true]);

        Livewire::test(AssignmentsRelationManager::class, [
            'ownerRecord' => $moderator,
            'pageClass' => EditModerator::class,
        ])->callTableAction('add_to_group', null, ['telegram_chat_id' => $chat->id]);

        Http::assertNothingSent();
        Queue::assertNothingPushed();
    }
}
