<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Models\MetaApp;
use App\Models\MetaQuestion;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WebhookAddress;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Services\ChannelService;
use App\Services\MetaAppService;
use App\Services\MetaQuestionService;
use App\Services\SecretService;
use App\Support\Vault;
use Illuminate\Database\QueryException;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;
use Illuminate\Support\Str;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * PF-M4b T1439 (FR-1405…FR-1411, FR-1439; specs/022 contracts/channels-panel.md A3–A7, A9).
 *
 * Amended by CM-M2 (2026-12-30), T1520: Meta's answer confirms an account and lists its numbers (FR-1503…FR-1506; specs/023
 * contracts/channels-panel.md A2, A3, D), and sending can be switched on (FR-1512).
 */
class ChannelServiceTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use UsesTenancyFixtures;

    private const NOT_HERE = 'You cannot manage channels here.';

    private ChannelService $channels;

    private Tenant $tenant;

    private Tenant $other;

    private User $actor;

    private User $stranger;

    private MetaApp $app_;

    protected function setUp(): void
    {
        parent::setUp();
        $this->channels = app(ChannelService::class);
        $this->tenant = $this->tenant();
        $this->other = $this->tenant('leakage-two');
        $this->actor = $this->managerOf($this->tenant);
        $this->stranger = $this->managerOf($this->other);
        $this->app_ = $this->app_($this->tenant, $this->actor);
    }

    private function connectionOf(WhatsappAccount $account): WhatsappConnection
    {
        return $account->connections()->whereNull('ended_at')->sole();
    }

    public function test_an_account_waits_for_its_confirmation_and_sends_through_its_app(): void
    {
        $token = $this->channels->addToken($this->actor, $this->tenant, $this->app_->id, self::ACCESS_TOKEN);
        $before = $this->lastEvent();
        $account = $this->channels->addAccount($this->actor, $this->tenant, 'Main', '123456789012345', $this->app_->id, $token->id);
        $this->assertSame([false, null, '123456789012345'], [$account->isConfirmed(), $account->confirmed_by, $account->waba_id]);
        $connection = $this->connectionOf($account);
        $this->assertSame([$this->app_->id, $token->id, true], [$connection->app_id, $connection->token_id, $connection->for_sending]);
        $this->assertOneEvent($before, 'whatsapp_account.added', $this->tenant->id, ['app_id' => $this->app_->id]);
        // Meta is asked about it at once, in the name of that person (023 Q5).
        $question = MetaQuestion::where('connection_id', $connection->id)->sole();
        $this->assertSame(['connection', $this->actor->id, null], [$question->kind, $question->asked_by_user_id, $question->answered_at]);

        // Without a token there is nothing to ask with. And a super admin's is not confirmed either (EC-9).
        $before = $this->lastEvent();
        $account = $this->channels->addAccount($this->superAdmin(), $this->tenant, 'Second', $this->metaId(), $this->app_->id);
        $this->assertFalse($account->isConfirmed());
        $this->assertSame(0, MetaQuestion::where('connection_id', $this->connectionOf($account)->id)->count());
        $this->assertOneEvent($before, 'whatsapp_account.added', $this->tenant->id, ['app_id' => $this->app_->id]);
    }

    public function test_an_app_or_a_token_that_is_not_the_organisations(): void
    {
        $theirs = $this->app_($this->other, $this->stranger);
        $shared = $this->app_(null, $superAdmin = $this->superAdmin());
        $sentence = 'Your organisation cannot use this app.';
        $add = fn (int $app, ?int $token = null) => fn () => $this->channels->addAccount($this->actor, $this->tenant, 'Main', $this->metaId(), $app, $token);
        foreach ([$theirs->id, $shared->id, 0] as $app) {
            $this->assertChannelRefused($add($app), $sentence, 'app_id');
            $this->assertChannelRefused(fn () => $this->channels->addToken($this->actor, $this->tenant, $app, 'token'), $sentence, 'app_id');
        }
        $theirToken = $this->channels->addToken($this->stranger, $this->other, $theirs->id, 'token');
        $this->assertChannelRefused($add($this->app_->id, $theirToken->id), 'This access token belongs to another app.', 'token_id');

        app(MetaAppService::class)->give($superAdmin, $shared, $this->tenant);
        $sharedToken = $this->channels->addToken($this->actor, $this->tenant, $shared->id, 'token');
        $this->assertChannelRefused($add($this->app_->id, $sharedToken->id), 'This access token belongs to another app.', 'token_id');
        $add($shared->id, $sharedToken->id)();
        app(MetaAppService::class)->withdraw($superAdmin, $shared, $this->tenant);
        $this->assertChannelRefused($add($shared->id), $sentence, 'app_id');
    }

    /** 022 A6, 023 N4: the sentence is the same wherever the other one is. */
    public function test_an_id_exists_once_among_the_confirmed(): void
    {
        $theirApp = $this->app_($this->other, $this->stranger);
        $theirs = $this->account($this->stranger, $this->other, $theirApp);
        $sentence = 'This account is already registered.';

        // Nobody has confirmed it, so it blocks nobody (022 EC-4).
        $ours = $this->channels->addAccount($this->actor, $this->tenant, 'Main', $theirs->waba_id, $this->app_->id);
        $this->assertChannelRefused(
            fn () => $this->channels->addAccount($this->actor, $this->tenant, 'Again', $ours->waba_id, $this->app_->id), $sentence, 'waba_id');
        // Whoever only says that an account is theirs takes no number of it (D-CM-79).
        $listed = $this->metaLists($ours);
        $this->assertChannelRefused(fn () => $this->channels->addNumber($this->actor, $this->tenant, 'Support', $listed, $ours->id, 'Asia/Riyadh'),
            'Connect the account first.', 'account');

        // The first confirmation takes it, and the second one is refused.
        $this->connectIt($this->actor, $ours);
        $this->assertTrue($this->number($this->actor, $this->tenant, $ours, id: $listed)->account_in_use);
        $this->assertChannelRefused(fn () => $this->number($this->actor, $this->tenant, $ours, id: $listed),
            'This number is already registered.', 'external_id');
        $this->assertChannelRefused(fn () => $this->channels->connectAccount($this->stranger, $this->other, $theirs->id, $theirs->waba_id),
            'Test the connection first. Meta must confirm the account, at most 15 minutes ago.');
        $connection = $this->connectionOf($theirs);
        $token = $this->channels->addToken($this->stranger, $this->other, $theirApp->id, self::ACCESS_TOKEN);
        $this->channels->chooseToken($this->stranger, $this->other, $connection->id, $token->id);
        $this->metaAnswers($theirs);
        $this->assertChannelRefused(fn () => $this->channels->connectAccount($this->stranger, $this->other, $theirs->id, $theirs->waba_id), $sentence, 'waba_id');
        $this->assertFalse($theirs->refresh()->isConfirmed());
        $this->assertChannelRefused(
            fn () => $this->channels->addAccount($this->stranger, $this->other, 'Again', $ours->waba_id, $theirApp->id), $sentence, 'waba_id');
    }

    /** FR-1505, FR-1506, N4: a number of Meta's list, in one organisation at a time, and nobody hears in which one. */
    public function test_a_number_that_meta_lists_exists_once(): void
    {
        $taken = 'This number is already registered.';
        $theirs = $this->connectedAccount($this->stranger, $this->other, $this->app_($this->other, $this->stranger));
        $first = $this->number($this->stranger, $this->other, $theirs, id: $id = $this->metaId());
        $this->assertTrue($first->account_in_use);
        $this->assertNotNull($first->confirmed_at);

        $ours = $this->connectedAccount($this->actor, $this->tenant, $this->app_);
        $add = fn (string $id) => $this->channels->addNumber($this->actor, $this->tenant, 'Support', $id, $ours->id, 'Asia/Riyadh');
        $listed = 'Meta does not list this number for the account. Test the connection to read the list again.';
        $this->assertChannelRefused(fn () => $add($id), $listed, 'external_id'); // Meta lists it for the other account only.
        $this->assertChannelRefused(fn () => $add('12345'), $listed, 'external_id');
        $this->metaLists($ours, $id);
        $this->assertChannelRefused(fn () => $add($id), $taken, 'external_id');

        // Meta moves a number after its former owner has let go of it.
        $this->channels->disconnect($this->stranger, $this->other, $first->id);
        $this->assertTrue($add($id)->account_in_use);
        $this->assertChannelRefused(fn () => $this->channels->connectAgain($this->stranger, $this->other, $first->id), $taken);
        $this->assertSame('disconnected', $first->refresh()->status);

        // One that Meta does not list any more is not connected again either.
        $other = $this->number($this->actor, $this->tenant, $ours);
        $this->channels->disconnect($this->actor, $this->tenant, $other->id);
        $this->metaLists($ours, $other->external_id, ['listed' => false]);
        $this->assertChannelRefused(fn () => $this->channels->connectAgain($this->actor, $this->tenant, $other->id), $listed);
    }

    /** EC-9, 022 A10: what the person has seen is what is connected. */
    public function test_a_confirmation_is_of_the_id_that_was_shown(): void
    {
        $token = $this->channels->addToken($this->actor, $this->tenant, $this->app_->id, self::ACCESS_TOKEN);
        $account = $this->account($this->actor, $this->tenant, $this->app_, token: $token->id);
        $connect = fn (string $id) => fn () => $this->channels->connectAccount($this->actor, $this->tenant, $account->id, $id);
        $shown = $account->waba_id;
        $this->metaAnswers($account);
        $this->channels->changeAccount($this->actor, $this->tenant, $account->id, 'Main account', $new = $this->metaId());
        foreach ([$shown, '', $shown.' '] as $id) {
            $this->assertChannelRefused($connect($id), 'The ID was changed in the meantime. Compare it again.');
        }
        // And what Meta said about the former ID says nothing about the new one.
        $this->assertChannelRefused($connect($new), 'Test the connection first. Meta must confirm the account, at most 15 minutes ago.');
        $this->assertFalse($account->refresh()->isConfirmed());
    }

    /** A9, FR-1446 (review R7): it waits for the messages that are being stored now, so after its commit there are none. */
    public function test_what_stops_receiving_waits_for_the_messages_on_their_way(): void
    {
        $superAdmin = $this->superAdmin();
        $shared = $this->app_(null, $superAdmin);
        app(MetaAppService::class)->give($superAdmin, $shared, $this->tenant);
        $account = $this->connectedAccount($superAdmin, $this->tenant, $shared);
        $this->number($superAdmin, $this->tenant, $account);
        $token = $this->channels->addToken($this->actor, $this->tenant, $shared->id, self::ACCESS_TOKEN);
        $new = $this->account($this->actor, $this->tenant, $shared, token: $token->id);
        $this->metaAnswers($new);
        $acts = [
            // Confirming stops nothing. But it changes numbers too, and in another order it could block one of the others.
            'whatsapp_accounts of confirmation' => fn () => $this->channels->connectAccount($this->actor, $this->tenant, $new->id, $new->waba_id),
            'whatsapp_connections' => fn () => $this->channels->endConnection($this->actor, $this->tenant, $this->connectionOf($account)->id),
            'whatsapp_accounts' => fn () => $this->channels->suspendAccount($superAdmin, $account),
            'meta_app_access' => fn () => app(MetaAppService::class)->withdraw($superAdmin, $shared, $this->tenant),
        ];
        $statements = [];
        DB::listen(function ($query) use (&$statements): void {
            $statements[] = $query->sql;
        });
        foreach ($acts as $table => $act) {
            $statements = [];
            $act();
            $update = 'update "'.strtok($table, ' ').'"';
            $change = array_find_key($statements, fn (string $sql): bool => str_starts_with($sql, $update));
            // All numbers of the organisation: a message may come through another account than the number's own (F6).
            $wait = array_search('select "id" from "channel_accounts" where "tenant_id" = ? order by "id" asc for no key update', $statements, true);
            $this->assertNotNull($change, $table);
            $this->assertIsInt($wait, $table);
            $this->assertLessThan($change, $wait, $table);
        }
    }

    /**
     * U3 (review S1): what waited may hold a customer's "stop". So whatever gives an organisation its deliveries asks for the next
     * look at once, at the addresses they come through, and at no other organisation's.
     */
    public function test_what_starts_receiving_asks_for_another_look(): void
    {
        $superAdmin = $this->superAdmin();
        $apps = app(MetaAppService::class);
        $shared = $this->app_(null, $superAdmin);
        $apps->give($superAdmin, $shared, $this->tenant);
        $apps->give($superAdmin, $shared, $this->other);
        // The page cannot add one before CM-M2.
        $dedicated = fn (Tenant $of): int => DB::table('webhook_addresses')->insertGetId(
            ['app_id' => $shared->id, 'tenant_id' => $of->id, 'path_key' => Str::random(32)]);
        [$own, $theirs] = [$dedicated($this->tenant), $dedicated($this->other)];
        $theirApp = $this->app_($this->other, $this->stranger);
        $token = $this->channels->addToken($this->actor, $this->tenant, $shared->id, self::ACCESS_TOKEN);
        $account = $this->account($this->actor, $this->tenant, $shared, token: $token->id);
        $second = $this->connectedAccount($this->actor, $this->tenant, $shared);
        $this->metaAnswers($account);
        $number = fn (): ChannelNumber => ChannelNumber::query()->where('tenant_id', $this->tenant->id)->latest('id')->firstOrFail();
        $asked = fn (): array => WebhookAddress::query()->whereNotNull('recheck_requested_at')->orderBy('id')->pluck('id')->all();
        $all = [$shared->mainAddress()->sole()->id, $this->app_->mainAddress()->sole()->id, $own];
        sort($all);
        $this->assertNotContains($theirs, $all);
        $this->assertNotContains($theirApp->mainAddress()->sole()->id, $all);
        $acts = [
            'connect the account' => [true, fn () => $this->channels->connectAccount($this->actor, $this->tenant, $account->id, $account->waba_id)],
            'add a number' => [true, fn () => $this->number($this->actor, $this->tenant, $account)],
            'suspend' => [false, fn () => $this->channels->suspendAccount($superAdmin, $account)],
            'resume' => [true, fn () => $this->channels->resumeAccount($superAdmin, $account)],
            'disconnect a number' => [false, fn () => $this->channels->disconnect($this->actor, $this->tenant, $number()->id)],
            'connect it again' => [true, fn () => $this->channels->connectAgain($this->actor, $this->tenant, $number()->id)],
            'pause it' => [false, fn () => $this->channels->pause($this->actor, $this->tenant, $number()->id)],
            'resume it' => [false, fn () => $this->channels->resume($this->actor, $this->tenant, $number()->id)],
            'rename it' => [false, fn () => $this->channels->changeNumber($this->actor, $this->tenant, $number()->id, 'New', $account->id, 'UTC')],
            'switch its sending on' => [false, fn () => $this->channels->switchSending($this->actor, $this->tenant, $number()->id, true)],
            'move it' => [true, fn () => $this->channels->changeNumber($this->actor, $this->tenant, $number()->id, 'New', $second->id, 'UTC')],
            'a second app' => [true, fn () => $this->channels->connect($this->actor, $this->tenant, $account->id, $this->app_->id)],
            'withdraw an app' => [false, fn () => $apps->withdraw($superAdmin, $shared, $this->tenant)],
            'give it back' => [true, fn () => $apps->give($superAdmin, $shared, $this->tenant)],
        ];
        foreach ($acts as $name => [$asks, $act]) {
            if ($name === 'move it') {
                $this->metaLists($second, $number()->external_id);
            }
            WebhookAddress::query()->update(['recheck_requested_at' => null]);
            $act();
            $this->assertSame($asks ? $all : [], $asked(), $name);
        }
    }

    /** A1 (review P8). */
    public function test_a_name_has_nothing_that_cannot_be_seen(): void
    {
        $account = $this->account($this->actor, $this->tenant, $this->app_);
        $named = function (string $name) use ($account): string {
            $this->channels->changeAccount($this->actor, $this->tenant, $account->id, $name, $account->waba_id);

            return $account->refresh()->name;
        };
        // A name could end its own isolation and go on as somebody else's.
        $this->assertSame('Main, InjazEdu', $named("Main\u{2069}, \u{2068}Injaz\u{200B}Edu\u{202E}\u{0007}"));
        // Persian needs the first of these, and a family of faces the second.
        foreach (["\u{0645}\u{06CC}\u{200C}\u{062E}", "\u{1F468}\u{200D}\u{1F469}", 'إنجاز', 'A–B'] as $good) {
            $this->assertSame($good, $named($good));
        }
        foreach (["\u{200B}\u{200B}", "\u{2069}", "\u{3164}\u{115F}\u{2800}", "\u{200D}\u{200C} ", "\u{FE0F}\u{034F}", "\u{17B4}\u{180B}\u{E0100}", "\u{0000}", "\xFF"] as $nothing) {
            $this->assertChannelRefused(fn () => $named($nothing), 'The name must be 1 to 80 characters.', 'name');
        }
    }

    /** FR-1503, SC-1502: Meta's good answer to this organisation's token, at most 15 minutes old, whoever asks. */
    public function test_nobody_connects_an_account_without_meta(): void
    {
        $sentence = 'Test the connection first. Meta must confirm the account, at most 15 minutes ago.';
        $token = $this->channels->addToken($this->actor, $this->tenant, $this->app_->id, self::ACCESS_TOKEN);
        $account = $this->account($this->actor, $this->tenant, $this->app_, token: $token->id);
        $connection = $this->connectionOf($account);
        $connect = fn (User $who) => fn () => $this->channels->connectAccount($who, $this->tenant, $account->id, $account->waba_id);
        $refused = function () use ($connect, $sentence): void {
            foreach ([$this->actor, $this->superAdmin()] as $who) {
                $this->assertChannelRefused($connect($who), $sentence);
            }
        };
        $refused();
        foreach (['token_invalid', 'no_access', 'account_disabled'] as $code) {
            $this->metaAnswers($account, ['code' => $code, 'blocked_reason' => $code, 'blocked_since' => $this->ago(0)]);
            $refused();
        }
        $this->metaAnswers($account, ['blocked_reason' => null, 'blocked_since' => null], ago: 15 * 60 + 5);
        $refused();
        $this->metaAnswers($account, ['waba_id' => $this->metaId()]);
        $refused();
        // An answer to a former token.
        $this->metaAnswers($account);
        app(SecretService::class)->set($this->actor, $this->tenant, $token, 'another-token');
        $refused();
        $this->assertFalse($account->refresh()->isConfirmed());

        $this->metaAnswers($account, ago: 14 * 60);
        MetaQuestion::query()->toBase()->where('connection_id', $connection->id)->pluck('id')->each(fn (int $id) => $this->metaAnswered($id, 'ok'));
        $before = $this->lastEvent();
        $connect($this->actor)();
        $this->assertSame(['meta', null], [$account->refresh()->confirmed_by, $account->confirmed_by_user_id]);
        $this->assertOneEvent($before, 'whatsapp_account.connected', $this->tenant->id, []);
        // C4: Meta is asked to deliver to us, and says afterwards whether it does.
        $this->assertSame(['subscribe'], MetaQuestion::where('connection_id', $connection->id)->whereNull('answered_at')->pluck('kind')->all());
        $this->assertChannelRefused($connect($this->actor), 'This account is already confirmed.');
    }

    /** With the panel's own login, past its services: neither Meta's answer nor its list can be written. */
    public function test_the_panel_cannot_play_meta(): void
    {
        $account = $this->account($this->actor, $this->tenant, $this->app_);
        $connection = $this->connectionOf($account);
        foreach ([
            fn () => WhatsappAccount::whereKey($account->id)->update(['confirmed_at' => now(), 'confirmed_by' => 'meta']),
            fn () => WhatsappAccount::whereKey($account->id)->update(['confirmed_at' => now(), 'confirmed_by' => 'super_admin', 'confirmed_by_user_id' => $this->actor->id]),
            fn () => DB::table('meta_connection_state')->insert(['tenant_id' => $this->tenant->id, 'connection_id' => $connection->id, 'tried_code' => 'ok']),
            fn () => DB::table('meta_numbers')->insert(['tenant_id' => $this->tenant->id, 'whatsapp_account_id' => $account->id, 'external_id' => '12345']),
            fn () => DB::table('channel_accounts')->insert(['tenant_id' => $this->tenant->id, 'provider' => 'whatsapp_cloud', 'external_id' => '12345', 'display_name' => 'X', 'whatsapp_account_id' => $account->id, 'account_in_use' => false]),
        ] as $n => $act) {
            try {
                DB::transaction($act);
                $this->fail("{$n}: it was saved.");
            } catch (QueryException $e) {
                $this->assertContains((string) $e->getCode(), ['42501', '23514'], (string) $n);
            }
        }
    }

    /** A6, D-PF-161: it receives and sends nothing for a while, and stays the organisation's. */
    public function test_a_confirmed_account_is_suspended_and_resumed(): void
    {
        $account = $this->account($this->actor, $this->tenant, $this->app_);
        $superAdmin = $this->superAdmin();
        $connect = fn () => $this->channels->connectAccount($this->actor, $this->tenant, $account->id, $account->waba_id);
        foreach (['suspendAccount', 'resumeAccount'] as $act) {
            $this->assertChannelRefused(fn () => $this->channels->{$act}($this->actor, $account), 'Only a super admin can do this.');
            $this->assertChannelRefused(fn () => $this->channels->{$act}($superAdmin, $account), 'This account is not confirmed.');
        }
        $number = $this->number($this->actor, $this->tenant, $this->connectIt($this->actor, $account));
        $this->assertChannelRefused(fn () => $this->channels->resumeAccount($superAdmin, $account), 'This account is not suspended.');
        $confirmed = $account->refresh()->only(['tenant_id', 'waba_id', 'confirmed_at', 'confirmed_by', 'confirmed_by_user_id']);

        $before = $this->lastEvent();
        $this->channels->suspendAccount($superAdmin, $account);
        $this->assertOneEvent($before, 'whatsapp_account.suspended', $this->tenant->id, []);
        $this->assertSame([true, true, false], [$account->refresh()->isConfirmed(), $account->isSuspended(), $account->in_use]);
        $this->assertFalse($number->refresh()->account_in_use);
        // One that is added meanwhile waits as well.
        $this->assertFalse($this->number($this->actor, $this->tenant, $account)->account_in_use);
        $this->assertChannelRefused(fn () => $this->channels->suspendAccount($superAdmin, $account), 'This account is already suspended.');
        $this->assertChannelRefused($connect, 'This account is already confirmed.');

        // Nobody else gets it meanwhile, not even through a super admin.
        $theirApp = $this->app_($this->other, $this->stranger);
        foreach ([$this->stranger, $superAdmin] as $who) {
            $this->assertChannelRefused(fn () => $this->channels->addAccount($who, $this->other, 'Main', $account->waba_id, $theirApp->id),
                'This account is already registered.', 'waba_id');
        }

        $before = $this->lastEvent();
        $this->channels->resumeAccount($superAdmin, $account);
        $this->assertOneEvent($before, 'whatsapp_account.resumed', $this->tenant->id, []);
        $this->assertTrue($account->refresh()->in_use);
        $this->assertTrue($number->refresh()->account_in_use);
        $this->assertEquals($confirmed, $account->only(array_keys($confirmed)));
    }

    /** D-PF-161, D-PF-162: with the panel's own login, past its services. */
    public function test_the_database_keeps_what_is_an_organisations_own(): void
    {
        $account = $this->connectedAccount($this->superAdmin(), $this->tenant, $this->app_);
        $refused = [
            'confirmed_account_fixed' => fn () => WhatsappAccount::query()->whereKey($account->id)->update(['confirmed_at' => null, 'confirmed_by' => null, 'confirmed_by_user_id' => null]),
            'own_app_is_its_owners' => fn () => DB::table('meta_app_access')->insert(['tenant_id' => $this->other->id, 'app_id' => $this->app_->id]),
        ];
        foreach ($refused as $name => $act) {
            try {
                DB::transaction($act);
                $this->fail("{$name}: it was saved.");
            } catch (QueryException $e) {
                $this->assertStringContainsString($name, $e->getMessage());
            }
        }
    }

    public function test_the_id_of_a_confirmed_account_is_fixed(): void
    {
        $account = $this->account($this->actor, $this->tenant, $this->app_);
        $change = fn (string $name, string $id) => $this->channels->changeAccount($this->actor, $this->tenant, $account->id, $name, $id);
        $before = $this->lastEvent();
        $this->assertNull($change('Main account', $account->waba_id));
        $this->assertSame($before, $this->lastEvent());
        $change('Main account', $new = $this->metaId());
        $this->assertOneEvent($before, 'whatsapp_account.changed', $this->tenant->id, ['waba_id' => true]);
        $this->connectIt($this->actor, $account);
        $this->assertChannelRefused(fn () => $change('Main account', $this->metaId()), 'The ID of a confirmed account cannot be changed.', 'waba_id');
        $before = $this->lastEvent();
        $change('Renamed', $new);
        $this->assertOneEvent($before, 'whatsapp_account.changed', $this->tenant->id, ['renamed' => true]);
    }

    /** A7: exactly one open connection sends. */
    public function test_moving_an_account_to_another_app(): void
    {
        $account = $this->account($this->actor, $this->tenant, $this->app_);
        $second = $this->app_($this->tenant, $this->actor, 'Second app');
        $before = $this->lastEvent();
        $this->channels->connect($this->actor, $this->tenant, $account->id, $second->id);
        $this->assertOneEvent($before, 'whatsapp_connection.added', $this->tenant->id, ['account_id' => $account->id, 'app_id' => $second->id]);
        $this->assertChannelRefused(fn () => $this->channels->connect($this->actor, $this->tenant, $account->id, $second->id),
            'The account is already connected through this app.', 'app_id');

        [$old, $new] = $account->connections()->orderBy('id')->get()->all();
        $this->assertSame([true, false], [$old->for_sending, $new->for_sending]);
        $this->assertNull($this->channels->chooseSending($this->actor, $this->tenant, $old->id));
        $this->assertChannelRefused(fn () => $this->channels->endConnection($this->actor, $this->tenant, $old->id),
            'Choose first through which other app it sends.', 'next_id');
        $this->assertChannelRefused(fn () => $this->channels->endConnection($this->actor, $this->tenant, $old->id, $old->id),
            'Choose first through which other app it sends.', 'next_id');

        $before = $this->lastEvent();
        $this->channels->chooseSending($this->actor, $this->tenant, $new->id);
        $this->assertOneEvent($before, 'whatsapp_connection.sending_chosen', $this->tenant->id, ['account_id' => $account->id, 'app_id' => $second->id]);
        $this->assertSame([false, true], [$old->refresh()->for_sending, $new->refresh()->for_sending]);

        // Ending the one that sends names the next one, and both facts are in the history.
        $before = $this->lastEvent();
        $this->channels->endConnection($this->actor, $this->tenant, $new->id, $old->id);
        $this->assertSame(['whatsapp_connection.sending_chosen', 'whatsapp_connection.ended'],
            \App\Models\AuditEvent::where('id', '>', $before)->orderBy('id')->pluck('action')->all());
        $this->assertTrue($old->refresh()->for_sending);
        $this->assertChannelRefused(fn () => $this->channels->chooseSending($this->actor, $this->tenant, $new->id), 'This connection has ended.');

        // The last one can end too, and the account can be connected again.
        $before = $this->lastEvent();
        $this->channels->endConnection($this->actor, $this->tenant, $old->id);
        $this->assertOneEvent($before, 'whatsapp_connection.ended', $this->tenant->id, ['account_id' => $account->id, 'app_id' => $this->app_->id]);
        $this->assertSame(0, $account->connections()->whereNull('ended_at')->count());
        $this->channels->connect($this->actor, $this->tenant, $account->id, $this->app_->id);
        $this->assertTrue($this->connectionOf($account)->for_sending);
        $this->assertSame(3, $account->connections()->count());
    }

    public function test_choosing_an_access_token(): void
    {
        $account = $this->account($this->actor, $this->tenant, $this->app_);
        $connection = $this->connectionOf($account);
        $token = $this->channels->addToken($this->actor, $this->tenant, $this->app_->id, self::ACCESS_TOKEN);
        $choose = fn (?int $id) => $this->channels->chooseToken($this->actor, $this->tenant, $connection->id, $id);
        $facts = ['account_id' => $account->id, 'app_id' => $this->app_->id];

        $this->assertNull($choose(null));
        $before = $this->lastEvent();
        $choose($token->id);
        $this->assertOneEvent($before, 'whatsapp_connection.token_changed', $this->tenant->id,
            [...$facts, 'fingerprint' => Vault::fingerprint(self::ACCESS_TOKEN)]);
        $before = $this->lastEvent();
        $choose(null);
        $this->assertOneEvent($before, 'whatsapp_connection.token_changed', $this->tenant->id, $facts);
        $this->assertChannelRefused(fn () => $choose(0), 'This access token belongs to another app.', 'token_id');
    }

    public function test_a_number_from_start_to_end(): void
    {
        $account = $this->connectedAccount($this->actor, $this->tenant, $this->app_);
        $this->metaLists($account, '123456789012345');
        $before = $this->lastEvent();
        $number = $this->channels->addNumber($this->actor, $this->tenant, 'Support', '123456789012345', $account->id, 'Asia/Riyadh');
        $this->assertSame(['whatsapp_cloud', 'active', false, true, $account->id],
            [$number->provider, $number->status, $number->sending_enabled, $number->account_in_use, $number->whatsapp_account_id]);
        $this->assertOneEvent($before, 'channel_number.added', $this->tenant->id, ['account_id' => $account->id]);

        $second = $this->connectedAccount($this->actor, $this->tenant, $this->app_, 'Second');
        $change = fn (array $with = []) => $this->channels->changeNumber(...[
            'actor' => $this->actor, 'tenant' => $this->tenant, 'numberId' => $number->id, 'name' => $number->display_name,
            'accountId' => $number->whatsapp_account_id, 'timezone' => $number->timezone, ...$with,
        ]);
        $this->assertNull($change());
        $before = $this->lastEvent();
        $move = fn () => $change(['name' => 'Sales', 'timezone' => 'Africa/Cairo', 'accountId' => $second->id]);
        $this->assertChannelRefused($move, 'Meta does not list this number for the account. Test the connection to read the list again.');
        $this->metaLists($second, $number->external_id);
        $move();
        $this->assertOneEvent($before, 'channel_number.changed', $this->tenant->id,
            ['renamed' => true, 'account_id' => $second->id, 'timezone' => true]);
        $this->assertTrue($number->refresh()->account_in_use); // It follows its new account.
        $this->assertChannelRefused(fn () => $change(['timezone' => 'Asia/Atlantis']), 'Unknown time zone.', 'timezone');

        foreach ([
            ['pause', 'paused', 'channel_number.paused'], ['resume', 'active', 'channel_number.resumed'],
            ['pause', 'paused', 'channel_number.paused'], ['disconnect', 'disconnected', 'channel_number.disconnected'],
            ['connectAgain', 'active', 'channel_number.connected'],
        ] as [$act, $status, $action]) {
            $before = $this->lastEvent();
            $this->channels->{$act}($this->actor, $this->tenant, $number->id);
            $this->assertSame($status, $number->refresh()->status);
            $this->assertOneEvent($before, $action, $this->tenant->id, []);
        }
        foreach (['resume', 'connectAgain'] as $act) {
            $this->assertChannelRefused(fn () => $this->channels->{$act}($this->actor, $this->tenant, $number->id), 'The number is Active now.');
        }
    }

    /** N2, FR-1437: what belongs to somebody else answers as what does not exist. */
    public function test_nobody_else_acts_on_an_organisations_things(): void
    {
        $token = $this->channels->addToken($this->actor, $this->tenant, $this->app_->id, 'token');
        $account = $this->account($this->actor, $this->tenant, $this->app_, token: $token->id);
        $number = $this->number($this->actor, $this->tenant, $account);
        $connection = $this->connectionOf($account);
        $rows = fn (): array => [
            WhatsappAccount::orderBy('id')->get()->toArray(), WhatsappConnection::orderBy('id')->get()->toArray(),
            ChannelNumber::orderBy('id')->get()->toArray(), VaultSecret::orderBy('id')->get()->toArray(),
        ];
        $member = User::factory()->create();
        $this->addMember($this->tenant, $member, 'agent');
        $before = $rows();

        foreach ([[$member, $this->tenant], [$this->stranger, $this->tenant], [$this->stranger, $this->other], [$this->superAdmin(), $this->other]] as [$who, $where]) {
            foreach ([
                fn () => $this->channels->changeAccount($who, $where, $account->id, 'X', $account->waba_id),
                fn () => $this->channels->connect($who, $where, $account->id, $this->app_->id),
                fn () => $this->channels->chooseToken($who, $where, $connection->id, null),
                fn () => $this->channels->chooseSending($who, $where, $connection->id),
                fn () => $this->channels->endConnection($who, $where, $connection->id),
                fn () => $this->channels->addNumber($who, $where, 'X', $this->metaId(), $account->id, 'Asia/Riyadh'),
                fn () => $this->channels->changeNumber($who, $where, $number->id, 'X', $account->id, 'Asia/Riyadh'),
                fn () => $this->channels->switchSending($who, $where, $number->id, true),
                fn () => $this->channels->connectAccount($who, $where, $account->id, $account->waba_id),
                fn () => app(MetaQuestionService::class)->test($who, $where, $connection->id),
                fn () => app(MetaQuestionService::class)->subscribe($who, $where, $connection->id),
                fn () => app(MetaQuestionService::class)->register($who, $where, $number->id, '123456'),
                fn () => $this->channels->pause($who, $where, $number->id),
                fn () => $this->channels->resume($who, $where, $number->id),
                fn () => $this->channels->disconnect($who, $where, $number->id),
                fn () => $this->channels->connectAgain($who, $where, $number->id),
            ] as $act) {
                $this->assertChannelRefused($act, self::NOT_HERE);
            }
        }
        // A number may not go under another organisation's account either.
        $theirs = $this->account($this->stranger, $this->other, $this->app_($this->other, $this->stranger));
        $this->assertChannelRefused(fn () => $this->channels->changeNumber(
            $this->actor, $this->tenant, $number->id, 'X', $theirs->id, 'Asia/Riyadh'), self::NOT_HERE);
        $this->assertSame(array_map('count', $before)[2], ChannelNumber::count());
        $this->assertSame($before[2], $rows()[2]);
    }

    /** FR-1512, FR-1513, FR-1515: sending is for a number of an account that Meta confirmed. Off always works. */
    public function test_sending_is_switched(): void
    {
        $account = $this->account($this->actor, $this->tenant, $this->app_);
        $number = $this->number($this->actor, $this->tenant, $account);
        $switch = fn (bool $on) => $this->channels->switchSending($this->actor, $this->tenant, $number->id, $on);
        $sentence = 'Connect the account and the number first.';
        $this->assertNull($switch(false));
        $superAdmin = $this->superAdmin();
        $this->channels->suspendAccount($superAdmin, $account);
        $this->assertChannelRefused(fn () => $switch(true), $sentence);
        $this->channels->resumeAccount($superAdmin, $account);
        foreach ([true, false] as $on) {
            $before = $this->lastEvent();
            $switch($on);
            $this->assertSame($on, $number->refresh()->sending_enabled);
            $this->assertOneEvent($before, 'channel_number.sending_switched', $this->tenant->id, ['enabled' => $on]);
            $this->assertNull($switch($on));
        }
        $this->channels->disconnect($this->actor, $this->tenant, $number->id);
        $this->assertChannelRefused(fn () => $switch(true), 'The number is Disconnected now.');
        // What Meta says about its quality and its limit stands elsewhere, and is nobody's here.
        $this->assertFalse(Schema::hasColumn('channel_accounts', 'quality_rating'));
    }

    /** Q5: whatever changes what Meta would answer asks at once, and a second reason beside a waiting question adds none. */
    public function test_what_asks_meta_at_once(): void
    {
        $secrets = app(SecretService::class);
        $token = $this->channels->addToken($this->actor, $this->tenant, $this->app_->id, 'token-1');
        $other = $this->channels->addToken($this->actor, $this->tenant, $this->app_->id, 'token-2');
        $account = $this->account($this->actor, $this->tenant, $this->app_);
        $connection = $this->connectionOf($account);
        $second = $this->app_($this->tenant, $this->actor, 'Second app');
        $secondToken = $this->channels->addToken($this->actor, $this->tenant, $second->id, 'token-3');
        $open = fn (): array => MetaQuestion::where('tenant_id', $this->tenant->id)->whereNull('answered_at')->orderBy('id')->get()
            ->map(fn (MetaQuestion $q): array => [$q->connection_id, $q->kind])->all();
        $this->assertSame([], $open());
        $newest = fn (): int => (int) WhatsappConnection::max('id');
        foreach ([
            'a token is chosen' => [fn () => $this->channels->chooseToken($this->actor, $this->tenant, $connection->id, $token->id), ['connection']],
            'another one' => [fn () => $this->channels->chooseToken($this->actor, $this->tenant, $connection->id, $other->id), ['connection']],
            'it gets a new value' => [fn () => $secrets->set($this->actor, $this->tenant, $other, 'token-4'), ['connection']],
            'one that nothing uses does' => [fn () => $secrets->set($this->actor, $this->tenant, $token, 'token-5'), []],
            'the app secret is replaced' => [fn () => $secrets->set($this->actor, $this->tenant, $this->app_, 'secret-2', false), ['connection']],
            'the ID is corrected' => [fn () => $this->channels->changeAccount($this->actor, $this->tenant, $account->id, 'Main', $this->metaId()), ['connection']],
            'only the name' => [fn () => $this->channels->changeAccount($this->actor, $this->tenant, $account->id, 'New', $account->refresh()->waba_id), []],
            'the token is taken away' => [fn () => $this->channels->chooseToken($this->actor, $this->tenant, $connection->id, null), []],
        ] as $what => [$act, $kinds]) {
            $act();
            $this->assertSame(array_map(fn (string $kind): array => [$connection->id, $kind], $kinds), $open(), $what);
            $act = match ($what) { // Asked twice: the one that waits is enough.
                'another one' => fn () => $secrets->set($this->actor, $this->tenant, $other, 'token-9'),
                default => fn () => null,
            };
            $act();
            $this->assertCount(count($kinds), $open(), $what);
            MetaQuestion::whereNull('answered_at')->get()->each(fn (MetaQuestion $q) => $this->metaAnswered($q->id, 'ok'));
        }
        // A second app of a connected account: Meta must also be asked to deliver through it.
        $this->channels->connect($this->actor, $this->tenant, $account->id, $second->id, $secondToken->id);
        $this->assertSame([[$newest(), 'connection']], $open());
        $this->channels->chooseToken($this->actor, $this->tenant, $connection->id, $other->id);
        $this->connectIt($this->actor, $account->refresh());
        MetaQuestion::whereNull('answered_at')->get()->each(fn (MetaQuestion $q) => $this->metaAnswered($q->id, 'ok'));
        $this->channels->endConnection($this->actor, $this->tenant, $newest());
        $this->channels->connect($this->actor, $this->tenant, $account->id, $second->id, $secondToken->id);
        $this->assertSame([[$newest(), 'connection'], [$newest(), 'subscribe']], $open());
    }
}
