<?php

namespace Tests\Feature;

use App\Filament\Pages\Channels;
use App\Models\ChannelToken;
use App\Models\MetaApp;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WebhookAddress;
use App\Models\WhatsappAccount;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Services\MetaAppService;
use App\Services\SecretService;
use App\Support\ChannelWarnings;
use App\Support\MetaWords;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M2 T1561 (FR-1551; specs/023 contracts/channels-panel.md R4): each warning appears and goes, only the own organisation's, and
 * all of them cost one query.
 */
class ChannelWarningsTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsChannelStatus;
    use SignsIn;

    private Tenant $tenant;

    private User $manager;

    private MetaApp $app_;

    private WhatsappAccount $account;

    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'channels', true);
        $this->manager = $this->managerOf($this->tenant);
        $this->app_ = $this->app_($this->tenant, $this->manager);
        $this->openPanel($this->manager, $this->tenant);
        $this->account = $this->connectedAccount($this->manager, $this->tenant, $this->app_);
    }

    /** @return list<string> without the marks around a name */
    private function warnings(?Tenant $tenant = null): array
    {
        $this->nextRequest();

        return str_replace(["\u{2068}", "\u{2069}"], '', ChannelWarnings::of($tenant ?? $this->tenant));
    }

    /** Once more what the worker writes about the account, with something else. */
    private function meta(array $more): void
    {
        $this->metaAnswers($this->account, ['subscribed_at' => $this->ago(3600), ...$more]);
    }

    private function token(array $row): string
    {
        $connection = $this->account->connections()->whereNull('ended_at')->sole();
        $secret = VaultSecret::where('token_id', $connection->token_id)->current()->sole();
        $this->changeRow('channel_tokens', $connection->token_id, ['checked_secret_id' => $secret->id, 'checked_at' => $this->ago(0), ...$row]);

        return $secret->fingerprint;
    }

    public function test_nothing_is_said_while_all_is_well(): void
    {
        $this->number($this->manager, $this->tenant, $this->account);
        $this->token(['expires_at' => now()->addDays(40)->toIso8601String()]);
        $this->assertSame([], $this->warnings());
        $this->assertNull(Channels::getNavigationBadge());
        Livewire::test(Channels::class)->assertDontSeeHtml('data-channel-warnings');
    }

    #[DataProvider('reasons')]
    public function test_a_blocked_account_says_why(string $reason): void
    {
        $this->meta(['blocked_reason' => $reason, 'blocked_since' => $this->ago(60)]);
        $this->assertSame(
            ['WhatsApp has blocked "Main account": '.MetaWords::reason($reason)],
            array_values(array_filter($this->warnings(), fn (string $line): bool => str_starts_with($line, 'WhatsApp has blocked'))),
        );
        $this->meta(['blocked_reason' => null, 'blocked_since' => null]);
        $this->assertSame([], $this->warnings());
    }

    public static function reasons(): array
    {
        return array_map(fn (string $reason): array => [$reason], array_combine(MetaWords::BLOCKS, MetaWords::BLOCKS));
    }

    public function test_what_is_not_in_use_needs_nobody(): void
    {
        $this->number($this->manager, $this->tenant, $this->account);
        $this->meta(['blocked_reason' => 'token_invalid', 'blocked_since' => $this->ago(60), 'payment_needed_since' => $this->ago(60), 'subscribed' => false]);
        $this->assertCount(3, $this->warnings());
        // One that a person has suspended is not what WhatsApp has to be asked about.
        app(ChannelService::class)->suspendAccount($this->superAdmin(), $this->account);
        $this->assertSame([], $this->warnings());
        // Nor one that was never connected.
        $waiting = $this->account($this->manager, $this->tenant, $this->app_, 'Waiting');
        $this->metaAnswers($waiting, ['blocked_reason' => 'no_access', 'blocked_since' => $this->ago(60), 'secret_id' => null]);
        $this->assertSame([], $this->warnings());
    }

    public function test_a_blocked_number(): void
    {
        $number = $this->number($this->manager, $this->tenant, $this->account);
        $this->metaLists($this->account, $number->external_id, ['blocked_reason' => 'number_banned', 'blocked_since' => $this->ago(60)]);
        $this->assertSame(['WhatsApp has blocked the number "Support".'], $this->warnings());
        app(ChannelService::class)->disconnect($this->manager, $this->tenant, $number->id);
        $this->assertSame([], $this->warnings());
    }

    public function test_our_app_is_not_listed_any_more(): void
    {
        // Nobody has subscribed it yet: then the steps of its page say what is missing.
        $this->metaAnswers($this->account, ['subscribed' => false, 'subscribed_at' => null]);
        $this->assertSame([], $this->warnings());
        $this->meta(['subscribed' => false]);
        $this->assertSame(['Meta does not deliver messages of "Main account" to us any more.'], $this->warnings());
        // A move to another app: deliveries come through the other one.
        $second = $this->app_($this->tenant, $this->manager, 'Second app');
        app(ChannelService::class)->connect($this->manager, $this->tenant, $this->account->id, $second->id);
        $this->assertSame([], $this->warnings());
        $through = $this->account->connections()->where('app_id', $second->id)->sole();
        $this->metaAnswers($this->account, ['subscribed' => false, 'secret_id' => null], through: $through);
        $this->assertCount(1, $this->warnings());
        $this->metaAnswers($this->account, ['subscribed' => true, 'secret_id' => null], through: $through);
        $this->assertSame([], $this->warnings());
    }

    public function test_a_wrong_app_secret_by_the_question(): void
    {
        $this->meta(['blocked_reason' => 'wrong_app_secret', 'blocked_since' => $this->ago(60)]);
        $this->assertContains('Meta does not accept the app secret of "Our app". Copy it again from Meta: App settings › Basic.', $this->warnings());
        $this->assertCount(2, $this->warnings());
    }

    public function test_a_wrong_app_secret_by_the_signatures(): void
    {
        $address = WebhookAddress::where('app_id', $this->app_->id)->sole();
        $doubt = ['signatures_refused_1h' => 10, 'last_delivery_at' => $this->ago(3700)];
        $this->addressStatus($address->id, more: $doubt);
        // It doesn't receive yet, so nothing right can come.
        $this->assertSame([], $this->warnings());
        foreach (['app_secret', 'verify_token'] as $kind) {
            $this->vaultCheck(VaultSecret::where('kind', $kind)->where(fn ($q) => $q->where('app_id', $this->app_->id)->orWhere('address_id', $address->id))->current()->value('id'), 'ingress');
        }
        app(MetaAppService::class)->switchReceiving($this->manager, $this->tenant, $address, true);
        $this->assertSame(['Meta does not accept the app secret of "Our app". Copy it again from Meta: App settings › Basic.'], $this->warnings());
        $this->addressStatus($address->id, more: ['signatures_refused_1h' => 9999, 'last_delivery_at' => $this->ago(60)]);
        $this->assertSame([], $this->warnings(), 'Strangers beside normal traffic.');
    }

    public function test_of_a_platform_app_only_the_own_account_is_named(): void
    {
        $platform = $this->superAdmin();
        $shared = $this->app_(null, $platform, 'Shared app');
        app(MetaAppService::class)->give($platform, $shared, $this->tenant);
        $this->account = $this->connectedAccount($this->manager, $this->tenant, $shared, 'Through the platform');
        $this->meta(['blocked_reason' => 'wrong_app_secret', 'blocked_since' => $this->ago(60)]);
        $this->writeRow('meta_app_load', ['app_id' => $shared->id, 'deliveries_24h' => 1, 'bytes_24h' => 1, 'over_since' => $this->ago(60), 'checked_at' => $this->ago(0)], 'app_id');
        $this->assertSame(['WhatsApp has blocked "Through the platform": '.MetaWords::reason('wrong_app_secret')], $this->warnings());
    }

    public function test_an_access_token_that_ends(): void
    {
        $token = $this->token(['expires_at' => now()->addDays(14)->addHour()->toIso8601String()]);
        $this->assertSame([], $this->warnings());
        $this->token(['expires_at' => now()->addDays(5)->addMinute()->toIso8601String()]);
        $this->assertSame(["The access token {$token} ends 5 days from now. Renewing it has not worked yet."], $this->warnings());
        $this->token(['expires_at' => now()->subMinute()->toIso8601String()]);
        $this->assertSame(["The access token {$token} has ended. Enter a new one."], $this->warnings());
        // What Meta said was about a value that is not used any more.
        $token = ChannelToken::findOrFail($this->account->connections()->whereNull('ended_at')->sole()->token_id);
        app(SecretService::class)->set($this->manager, $this->tenant, $token, 'a-new-value');
        $this->assertSame([], $this->warnings());
    }

    public function test_a_token_that_no_account_uses(): void
    {
        $this->token(['expires_at' => now()->addDay()->toIso8601String()]);
        $this->assertCount(1, $this->warnings());
        $this->changeRow('whatsapp_connections', $this->account->connections()->whereNull('ended_at')->sole()->id, ['ended_at' => $this->ago(0)]);
        $this->assertSame([], $this->warnings());
    }

    public function test_a_payment_method_is_missing(): void
    {
        $this->meta(['payment_needed_since' => $this->ago(60)]);
        $this->assertSame(['WhatsApp wants a payment method for "Main account".'], $this->warnings());
    }

    public function test_an_own_app_over_its_limit(): void
    {
        $load = ['app_id' => $this->app_->id, 'deliveries_24h' => 1, 'bytes_24h' => 1, 'over_since' => $this->ago(60), 'checked_at' => $this->ago(0)];
        $this->writeRow('meta_app_load', $load, 'app_id');
        $this->assertSame(['The app "Our app" gets more messages than allowed. They come later.'], $this->warnings());
        // A count that is too old limits nobody.
        $this->writeRow('meta_app_load', [...$load, 'checked_at' => $this->ago(400)], 'app_id');
        $this->assertSame([], $this->warnings());
    }

    /** SC-1514. */
    public function test_an_organisation_sees_only_its_own(): void
    {
        $this->number($this->manager, $this->tenant, $this->account);
        $this->token(['expires_at' => now()->addDay()->toIso8601String()]);
        $this->meta(['blocked_reason' => 'wrong_app_secret', 'blocked_since' => $this->ago(60), 'payment_needed_since' => $this->ago(60), 'subscribed' => false]);
        $this->assertCount(5, $this->warnings());
        $this->openPanel($this->managerOf($this->tenant()), $this->tenant());
        $this->assertSame([], $this->warnings($this->tenant()));
    }

    public function test_the_banner_the_badge_and_their_one_query(): void
    {
        $this->token(['expires_at' => now()->subMinute()->toIso8601String()]);
        $this->meta(['payment_needed_since' => $this->ago(60)]);
        $this->nextRequest();
        DB::enableQueryLog();
        $this->assertSame('2', Channels::getNavigationBadge());
        $this->assertSame('danger', Channels::getNavigationBadgeColor());
        $lines = ChannelWarnings::of($this->tenant);
        $this->assertCount(1, DB::getQueryLog());
        DB::disableQueryLog();
        // In the order of the contract.
        $this->assertStringContainsString('has ended', $lines[0]);

        $this->nextRequest();
        Livewire::test(Channels::class)->assertSeeHtml('data-channel-warnings')->assertSeeInOrder([...$lines, 'Numbers']);
    }

    /** Every page has the menu, and for somebody who may not open Channels nothing is even asked. */
    public function test_who_may_not_see_channels_asks_nothing(): void
    {
        $this->meta(['payment_needed_since' => $this->ago(60)]);
        $agent = User::factory()->create();
        $this->addMember($this->tenant, $agent, 'agent');
        $this->nextRequest();
        DB::enableQueryLog();
        $this->actingAs($agent)->get("/admin/{$this->tenant->slug}")->assertOk()->assertDontSee('payment method');
        $asked = array_filter(DB::getQueryLog(), fn (array $query): bool => str_contains($query['query'], 'doubted_app_secrets'));
        DB::disableQueryLog();
        $this->assertSame([], $asked);
    }

    public function test_in_arabic(): void
    {
        app()->setLocale('ar');
        $this->meta(['payment_needed_since' => $this->ago(60)]);
        $this->assertSame(['يطلب واتساب وسيلة دفع للحساب «Main account».'], $this->warnings());
    }
}
