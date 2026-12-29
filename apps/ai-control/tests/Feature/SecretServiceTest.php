<?php

namespace Tests\Feature;

use App\Models\ChannelToken;
use App\Models\MetaApp;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Services\ChannelService;
use App\Services\SecretService;
use App\Support\Vault;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * PF-M4b T1423 (FR-1417…FR-1420; specs/022 contracts/vault.md E1–E4, channels-panel.md A8, A9): what each change does to the
 * former values. That the sealed values of ended secrets are erased is the worker's part (`test_vault_upkeep.py`).
 */
class SecretServiceTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsChannelStatus;
    use UsesTenancyFixtures;

    private SecretService $secrets;

    private Tenant $tenant;

    private User $actor;

    private MetaApp $app_;

    protected function setUp(): void
    {
        parent::setUp();
        $this->watchTheVault();
        $this->secrets = app(SecretService::class);
        $this->tenant = $this->tenant();
        $this->actor = $this->managerOf($this->tenant);
        $this->app_ = $this->app_($this->tenant, $this->actor);
    }

    /** @return list<array{0: string, 1: bool, 2: ?string}> fingerprint, still valid beside the current one, why it ended */
    private function history(string $column, int $id): array
    {
        return VaultSecret::where($column, $id)->orderBy('id')->get()
            ->map(fn (VaultSecret $s): array => [$s->fingerprint, $s->valid_until !== null && $s->ended_at === null, $s->end_reason])->all();
    }

    private function appSecret(string $value, ?bool $leaked = false): VaultSecret
    {
        return $this->secrets->set($this->actor, $this->tenant, $this->app_, $value, $leaked);
    }

    public function test_a_normal_change_keeps_the_former_app_secret_for_seven_days(): void
    {
        $first = VaultSecret::where('app_id', $this->app_->id)->firstOrFail();
        $before = $this->lastEvent();
        $second = $this->appSecret('value-2');

        $this->assertSame([[$first->fingerprint, true, null], [$second->fingerprint, false, null]], $this->history('app_id', $this->app_->id));
        $this->assertTrue((bool) DB::scalar(
            "SELECT valid_until = now() + interval '7 days' FROM vault_secrets WHERE id = ?", [$first->id],
        ));
        $event = $this->assertOneEvent($before, 'secret.replaced', $this->tenant->id, [
            'kind' => 'app_secret', 'app_id' => $this->app_->id, 'former' => $first->fingerprint,
            'fingerprint' => $second->fingerprint, 'leaked' => false,
        ]);
        $this->assertSame([$this->actor->id, 'vault_secret', $second->id], [$event->actor_user_id, $event->subject_type, $event->subject_id]);

        // A second change within the 7 days: there is one former value, the newest.
        $third = $this->appSecret('value-3');
        $this->assertSame([
            [$first->fingerprint, false, 'replaced'], [$second->fingerprint, true, null], [$third->fingerprint, false, null],
        ], $this->history('app_id', $this->app_->id));
    }

    public function test_a_leak_ends_the_current_and_the_former_one_at_once(): void
    {
        $this->appSecret('value-2');
        $before = $this->lastEvent();
        $third = $this->appSecret('value-3', leaked: true);
        $this->assertSame(['leaked', 'leaked', null], array_column($this->history('app_id', $this->app_->id), 2));
        $this->assertSame(1, VaultSecret::where('app_id', $this->app_->id)->whereNull('ended_at')->count());
        $this->assertOneEvent($before, 'secret.replaced', $this->tenant->id, [
            'kind' => 'app_secret', 'app_id' => $this->app_->id, 'former' => Vault::fingerprint('value-2'),
            'fingerprint' => $third->fingerprint, 'leaked' => true,
        ]);
    }

    public function test_the_former_one_can_be_ended_now(): void
    {
        $sentence = 'There is no former secret any more.';
        $this->assertChannelRefused(fn () => $this->secrets->endFormer($this->actor, $this->tenant, $this->app_), $sentence);
        $second = $this->appSecret('value-2');
        $first = VaultSecret::where('app_id', $this->app_->id)->orderBy('id')->firstOrFail();
        $before = $this->lastEvent();
        $this->secrets->endFormer($this->actor, $this->tenant, $this->app_);
        $this->assertSame([[$first->fingerprint, false, 'replaced'], [$second->fingerprint, false, null]], $this->history('app_id', $this->app_->id));
        $this->assertOneEvent($before, 'secret.former_ended', $this->tenant->id, [
            'kind' => 'app_secret', 'app_id' => $this->app_->id, 'fingerprint' => $first->fingerprint,
        ]);
        $this->assertChannelRefused(fn () => $this->secrets->endFormer($this->actor, $this->tenant, $this->app_), $sentence);
    }

    public function test_a_revocation_leaves_nothing_and_a_new_value_can_be_set(): void
    {
        $second = $this->appSecret('value-2');
        $before = $this->lastEvent();
        $this->secrets->revoke($this->actor, $this->tenant, $this->app_);
        $this->assertSame(['revoked', 'revoked'], array_column($this->history('app_id', $this->app_->id), 2));
        $this->assertOneEvent($before, 'secret.revoked', $this->tenant->id, [
            'kind' => 'app_secret', 'app_id' => $this->app_->id, 'fingerprint' => $second->fingerprint,
        ]);
        $this->assertChannelRefused(
            fn () => $this->secrets->revoke($this->actor, $this->tenant, $this->app_), 'There is no value to revoke.',
        );
        $before = $this->lastEvent();
        $third = $this->appSecret('value-2'); // The same value is not "in use" any more.
        $this->assertOneEvent($before, 'secret.set', $this->tenant->id, [
            'kind' => 'app_secret', 'app_id' => $this->app_->id, 'fingerprint' => $third->fingerprint,
        ]);
    }

    /** EC-6 (review P7): whether the former one leaked must be answered when there is one. */
    public function test_an_app_secret_is_not_replaced_without_an_answer(): void
    {
        $sentence = 'Somebody has set a value in the meantime. Close this form and choose "Replace".';
        $history = $this->history('app_id', $this->app_->id);
        $this->assertChannelRefused(fn () => $this->appSecret('value-2', null), $sentence, 'value');
        $this->assertChannelRefused(fn () => $this->secrets->set($this->actor, $this->tenant, $this->app_, 'value-2'), $sentence, 'value');
        $this->assertSame($history, $this->history('app_id', $this->app_->id));
        $this->secrets->revoke($this->actor, $this->tenant, $this->app_);
        $this->appSecret('value-2', null); // There is none now.
        $this->assertSame(1, VaultSecret::where('app_id', $this->app_->id)->current()->count());
    }

    public function test_the_value_in_use_changes_nothing(): void
    {
        $this->appSecret('value-2');
        $history = $this->history('app_id', $this->app_->id);
        foreach ([false, true] as $leaked) {
            $this->assertChannelRefused(
                fn () => $this->appSecret(" value-2\n", $leaked), 'This is the value already in use. Nothing was changed.', 'value',
            );
        }
        $this->assertSame($history, $this->history('app_id', $this->app_->id));
    }

    /** A8, K4: after a key was lost, the same value is what the person has. It repairs, and a former secret keeps its days. */
    public function test_a_value_that_cannot_be_opened_is_entered_again(): void
    {
        $this->emptyChannelStatus();
        $first = VaultSecret::where('app_id', $this->app_->id)->firstOrFail();
        $lost = $this->appSecret('value-2');
        $this->vaultCheck($lost->id, 'ingress');
        $this->vaultCheck($lost->id, 'worker', opens: false);

        $this->assertChannelRefused(
            fn () => $this->appSecret('value-2', leaked: true), 'This is the value already in use. Nothing was changed.', 'value',
        );
        $before = $this->lastEvent();
        $again = $this->appSecret('value-2');
        $this->assertSame([[$first->fingerprint, true, null], [$lost->fingerprint, false, 'replaced'], [$lost->fingerprint, false, null]],
            $this->history('app_id', $this->app_->id));
        $this->assertSame(2, DB::table('vault_secrets')->where('app_id', $this->app_->id)->whereNull('ended_at')->count());
        $this->assertOneEvent($before, 'secret.replaced', $this->tenant->id, [
            'kind' => 'app_secret', 'app_id' => $this->app_->id, 'former' => $lost->fingerprint,
            'fingerprint' => $again->fingerprint, 'leaked' => false,
        ]);
        // Repaired, or not known yet: the same value changes nothing, as before.
        $this->assertChannelRefused(
            fn () => $this->appSecret('value-2'), 'This is the value already in use. Nothing was changed.', 'value',
        );

        $token = app(ChannelService::class)->addToken($this->actor, $this->tenant, $this->app_->id, 'token-1', null);
        $this->vaultCheck(VaultSecret::where('token_id', $token->id)->value('id'), 'worker', opens: false);
        $this->secrets->set($this->actor, $this->tenant, $token, 'token-1');
        $this->assertSame([[Vault::fingerprint('token-1'), false, 'replaced'], [Vault::fingerprint('token-1'), false, null]],
            $this->history('token_id', $token->id));
    }

    public function test_an_access_token_is_replaced_at_once_and_has_an_end_date(): void
    {
        $before = $this->lastEvent();
        $token = app(ChannelService::class)->addToken($this->actor, $this->tenant, $this->app_->id, 'token-1', '2027-02-01');
        $this->assertOneEvent($before, 'secret.set', $this->tenant->id, [
            'kind' => 'access_token', 'app_id' => $this->app_->id, 'fingerprint' => Vault::fingerprint('token-1'),
        ]);
        $this->secrets->set($this->actor, $this->tenant, $token, 'token-2');
        $this->assertSame([[Vault::fingerprint('token-1'), false, 'replaced'], [Vault::fingerprint('token-2'), false, null]],
            $this->history('token_id', $token->id));
        $this->assertSame(['2027-02-01', null], VaultSecret::where('token_id', $token->id)->orderBy('id')->get()
            ->map(fn (VaultSecret $s) => $s->expires_on?->toDateString())->all());
        $this->assertChannelRefused(
            fn () => $this->secrets->set($this->actor, $this->tenant, $token, 'token-3', expiresOn: 'soon'), 'Choose a date.', 'expires_on',
        );
        $this->secrets->revoke($this->actor, $this->tenant, $token);
        $this->assertSame(0, VaultSecret::where('token_id', $token->id)->whereNull('ended_at')->count());
    }

    public function test_the_panel_makes_the_verify_token(): void
    {
        $address = $this->app_->mainAddress;
        $first = VaultSecret::where('address_id', $address->id)->firstOrFail();
        $before = $this->lastEvent();
        $token = $this->secrets->makeVerifyToken($this->actor, $this->tenant, $address);
        $this->assertMatchesRegularExpression('/\A[0-9a-f]{48}\z/', $token);
        $this->assertNotSame($token, $this->secrets->makeVerifyToken($this->actor, $this->tenant, $address));
        $history = $this->history('address_id', $address->id);
        $this->assertSame([[$first->fingerprint, false, 'replaced'], [Vault::fingerprint($token), false, 'replaced']], array_slice($history, 0, 2));
        $this->assertSame([false, null], array_slice($history[2], 1));
        $this->assertSame(2, \App\Models\AuditEvent::where('id', '>', $before)->where('action', 'secret.replaced')->count());

        $this->secrets->revoke($this->actor, $this->tenant, $address);
        $before = $this->lastEvent();
        $token = $this->secrets->makeVerifyToken($this->actor, $this->tenant, $address);
        $this->assertOneEvent($before, 'secret.set', $this->tenant->id, [
            'kind' => 'verify_token', 'app_id' => $this->app_->id, 'fingerprint' => Vault::fingerprint($token),
        ]);
    }

    public function test_nobody_else_touches_a_secret(): void
    {
        $other = $this->tenant('leakage-two');
        $stranger = $this->managerOf($other);
        $member = User::factory()->create();
        $this->addMember($this->tenant, $member, 'agent');
        $token = app(ChannelService::class)->addToken($this->actor, $this->tenant, $this->app_->id, 'token-1');
        $platform = $this->app_(null);
        $rows = VaultSecret::query()->orderBy('id')->get()->toArray();

        // A member without the permission, a stranger on their own page and on ours, and our manager on somebody else's thing.
        $tries = [
            [$member, $this->tenant, $this->app_], [$stranger, $other, $this->app_], [$stranger, $this->tenant, $this->app_],
            [$stranger, $other, $token], [$stranger, $other, $this->app_->mainAddress], [$this->actor, $this->tenant, $platform],
            [$this->actor, $this->tenant, $platform->mainAddress], [$this->superAdmin(), $other, $this->app_], [$this->superAdmin(), null, $this->app_],
        ];
        foreach ($tries as [$actor, $tenant, $subject]) {
            $this->assertChannelRefused(fn () => $this->secrets->revoke($actor, $tenant, $subject), 'You cannot manage channels here.');
            if ($subject instanceof MetaApp || $subject instanceof ChannelToken) {
                $this->assertChannelRefused(fn () => $this->secrets->set($actor, $tenant, $subject, 'x'), 'You cannot manage channels here.');
            } else {
                $this->assertChannelRefused(fn () => $this->secrets->makeVerifyToken($actor, $tenant, $subject), 'You cannot manage channels here.');
            }
        }
        $this->assertChannelRefused(fn () => $this->secrets->revoke($this->actor, null, $platform), 'Only a super admin can do this.');
        $this->assertSame($rows, VaultSecret::query()->orderBy('id')->get()->toArray());

        // A super admin may, on the right page.
        $this->secrets->revoke($this->superAdmin(), $this->tenant, $token);
        $before = $this->lastEvent();
        $this->secrets->revoke($this->superAdmin(), null, $platform);
        $this->assertOneEvent($before, 'secret.revoked', null, [
            'kind' => 'app_secret', 'app_id' => $platform->id, 'fingerprint' => VaultSecret::where('app_id', $platform->id)->value('fingerprint'),
        ]);
    }

    /** A9. That the second waits is Postgres's: the app's row is locked first. */
    public function test_the_app_is_locked_first(): void
    {
        $statements = [];
        DB::listen(function ($query) use (&$statements): void {
            $statements[] = $query->sql;
        });
        $this->appSecret('value-2');
        $lock = array_find_key($statements, fn (string $sql): bool => str_contains($sql, 'for no key update'));
        $read = array_find_key($statements, fn (string $sql): bool => str_contains($sql, '"vault_secrets"'));
        $this->assertNotNull($lock);
        $this->assertLessThan($read, $lock);
    }
}
