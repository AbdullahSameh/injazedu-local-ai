<?php

namespace Tests\Feature\Concerns;

use App\Models\AuditEvent;
use App\Models\ChannelNumber;
use App\Models\MetaApp;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Services\ChannelRefused;
use App\Services\ChannelService;
use App\Services\MetaAppService;
use Filament\Actions\Testing\TestAction;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Livewire\Features\SupportTesting\Testable;

/**
 * Apps, accounts and numbers through the real services, and what was sealed for whom (PF-M4b).
 *
 * The panel's login can add a sealed value and never read one, so a test takes it from the statement that adds it. The two key
 * pairs are made from fixed texts, as in Python's `tests/support/channel_rows.py`, and `php_seed` has registered their public
 * halves. They protect nothing real.
 */
trait SeedsChannels
{
    use WritesForOthers;

    protected const APP_SECRET = 'planted-app-secret-4711';

    protected const ACCESS_TOKEN = 'planted-access-token-4712';

    /** @var list<array{secret: int, key: int, sealed: string}> */
    private array $sealed = [];

    protected function watchTheVault(): void
    {
        DB::listen(function ($query): void {
            if (str_starts_with($query->sql, 'INSERT INTO vault_sealed')) {
                [$secret, $key, $hex] = $query->bindings;
                $this->sealed[] = ['secret' => $secret, 'key' => $key, 'sealed' => $hex];
            }
        });
    }

    /** @return array<string, string> what each reader can open of one secret */
    protected function openedOf(int $secretId): array
    {
        $readers = DB::table('vault_keys')->pluck('reader', 'id');
        $opened = [];
        foreach ($this->sealed as $row) {
            if ($row['secret'] !== $secretId) {
                continue;
            }
            foreach (['ingress', 'worker'] as $reader) {
                $value = sodium_crypto_box_seal_open(sodium_hex2bin($row['sealed']), $this->testKeyPair($reader));
                if ($value !== false) {
                    $this->assertSame($readers[$row['key']], $reader);
                    $opened[$reader] = $value;
                }
            }
        }

        return $opened;
    }

    private function testKeyPair(string $reader): string
    {
        $private = hash('sha256', "pf-m4b test {$reader}", true);

        return sodium_crypto_box_keypair_from_secretkey_and_publickey($private, sodium_crypto_scalarmult_base($private));
    }

    /** What a person may do is read once per request, so a test that goes on as somebody else needs a new one. */
    protected function nextRequest(): void
    {
        $this->app->instance('request', Request::create('/'));
    }

    /**
     * Open an action's form, type and press the button. As in a browser, what was typed travels in the same request as the
     * click: Filament's own helper sends it in one before, and the page has emptied the secret by then (S2).
     *
     * @param  array<string, mixed>  $data
     */
    protected function submit(Testable $page, string $action, array $data = [], array $arguments = []): Testable
    {
        $page->mountAction(TestAction::make($action)->arguments($arguments));
        if (isset($data['app_id'], $data['token_id'])) { // Choosing the app empties the choice of a token.
            $page->set('mountedActions.0.data.app_id', $data['app_id']);
            unset($data['app_id']);
        }
        if (isset($data['account'], $data['external_id'])) { // Choosing the account empties the choice of a number.
            $page->set('mountedActions.0.data.account', $data['account']);
            unset($data['account']);
        }
        $typed = [];
        foreach ($data as $field => $value) {
            $typed["mountedActions.0.data.{$field}"] = $value;
        }

        return $page->update(calls: [['path' => '', 'method' => 'callMountedAction', 'params' => []]], updates: $typed);
    }

    /** What is said beside a field of the open form. */
    protected function assertRefusedAt(Testable $page, string $field, string $sentence): void
    {
        $this->assertSame([$sentence], $page->errors()->get("mountedActions.0.data.{$field}"));
    }

    /** The action does not find the row that the browser names. */
    protected function assertRowNotFound(Testable $page, string $action, array $arguments, array $data = []): void
    {
        $page->call('mountAction', $action, $arguments);
        if ($page->instance() !== null) {
            $typed = [];
            foreach ($data as $field => $value) {
                $typed["mountedActions.0.data.{$field}"] = $value;
            }
            $page->update(calls: [['path' => '', 'method' => 'callMountedAction', 'params' => []]], updates: $typed);
        }
        $this->assertNull($page->instance(), "{$action} went through");
        $page->assertNotFound();
    }

    /** An ID of Meta's shape. */
    protected function metaId(): string
    {
        return (string) random_int(10 ** 14, 10 ** 15 - 1);
    }

    protected function managerOf(Tenant $tenant): User
    {
        $user = User::factory()->create();
        $this->addMember($tenant, $user, 'admin');

        return $user;
    }

    protected function superAdmin(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $user;
    }

    /** An app of an organisation, or of the platform when it is null. */
    protected function app_(?Tenant $owner, ?User $actor = null, string $name = 'Our app'): MetaApp
    {
        $actor ??= $owner ? $this->managerOf($owner) : $this->superAdmin();

        return app(MetaAppService::class)->add($actor, $owner, $name, $this->metaId(), self::APP_SECRET.$this->metaId())[0];
    }

    protected function account(User $actor, Tenant $tenant, MetaApp $app, string $name = 'Main account', ?int $token = null): WhatsappAccount
    {
        return app(ChannelService::class)->addAccount($actor, $tenant, $name, $this->metaId(), $app->id, $token);
    }

    /** One of Meta's list (CM-M2 FR-1505). Only a connected account takes a number (D-CM-79). */
    protected function number(User $actor, Tenant $tenant, WhatsappAccount $account, string $name = 'Support', ?string $id = null): ChannelNumber
    {
        if (! $account->refresh()->isConnected()) {
            $this->connectIt($actor, $account);
        }

        return app(ChannelService::class)->addNumber($actor, $tenant, $name, $this->metaLists($account, $id), $account->id, 'Asia/Riyadh');
    }

    /** What the worker stores when Meta has answered about an account (CM-M2, 023 contracts/asking-meta.md A). */
    protected function metaAnswers(WhatsappAccount $account, array $more = [], int $ago = 0, ?WhatsappConnection $through = null): void
    {
        $through ??= $account->connections()->whereNull('ended_at')->where('for_sending', true)->sole();
        $this->writeRow('meta_connection_state', [
            'tenant_id' => $account->tenant_id, 'connection_id' => $through->id,
            'secret_id' => VaultSecret::where('token_id', $through->token_id)->current()->value('id'),
            'waba_id' => $account->refresh()->waba_id, 'code' => 'ok', 'answered_at' => $at = $this->ago($ago), 'tried_at' => $at,
            'tried_code' => $more['code'] ?? 'ok', 'name' => 'Name in Meta', 'subscribed' => true, ...$more,
        ], 'tenant_id, connection_id');
    }

    /** Meta's list has this number, registered and in good order. Returns its ID. */
    protected function metaLists(WhatsappAccount $account, ?string $id = null, array $more = []): string
    {
        $this->writeRow('meta_numbers', [
            'tenant_id' => $account->tenant_id, 'whatsapp_account_id' => $account->id, 'external_id' => $id ??= $this->metaId(),
            'display_phone' => '+966 50 000 0000', 'verified_name' => 'Verified name', 'status' => 'CONNECTED', 'host_platform' => 'CLOUD_API',
            'quality' => 'GREEN', 'unlimited' => false, 'people_limit' => 1000, 'registered' => true, 'listed' => true, ...$more,
        ], 'tenant_id, whatsapp_account_id, external_id');

        return $id;
    }

    /** The worker has taken the question, and closed it. */
    protected function metaAnswered(int $question, string $code, int $ago = 0, array $details = []): void
    {
        $this->changeRow('meta_questions', $question, [
            'taken_at' => $this->ago($ago), 'answered_at' => $this->ago($ago), 'code' => $code, 'details' => $details,
            'sealed_pin' => null, 'pin_key_id' => null,
        ]);
    }

    /** The whole way: an access token, Meta's good answer, and a person who connects the account. */
    protected function connectIt(User $actor, WhatsappAccount $account): WhatsappAccount
    {
        $tenant = Tenant::findOrFail($account->tenant_id);
        $channels = app(ChannelService::class);
        $connection = $account->connections()->whereNull('ended_at')->where('for_sending', true)->sole();
        if ($connection->token_id === null) {
            $token = $channels->addToken($actor, $tenant, $connection->app_id, self::ACCESS_TOKEN.$this->metaId());
            $channels->chooseToken($actor, $tenant, $connection->id, $token->id);
        }
        $this->metaAnswers($account);
        $channels->connectAccount($actor, $tenant, $account->id, $account->waba_id);

        return $account->refresh();
    }

    protected function connectedAccount(User $actor, Tenant $tenant, MetaApp $app, string $name = 'Main account'): WhatsappAccount
    {
        return $this->connectIt($actor, $this->account($actor, $tenant, $app, $name));
    }

    /** The act is refused with this sentence, and leaves no event. */
    protected function assertChannelRefused(callable $act, string $sentence, ?string $field = null): void
    {
        $before = AuditEvent::count();
        try {
            $act();
            $this->fail("Not refused: {$sentence}");
        } catch (ChannelRefused $e) {
            $this->assertSame($sentence, $e->getMessage());
            if ($field !== null) {
                $this->assertSame($field, $e->field);
            }
            $this->assertNull($e->getPrevious());
        }
        $this->assertSame($before, AuditEvent::count());
    }

    /** The newest event, and that it is the only new one since `$before`. */
    protected function assertOneEvent(int $before, string $action, ?int $tenantId, array $metadata): AuditEvent
    {
        $events = AuditEvent::query()->where('id', '>', $before)->orderBy('id')->get();
        $this->assertSame([$action], $events->pluck('action')->all());
        $this->assertSame($tenantId, $events[0]->tenant_id);
        $this->assertEquals($metadata, $events[0]->metadata);

        return $events[0];
    }

    protected function lastEvent(): int
    {
        return (int) AuditEvent::max('id');
    }
}
