<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\ChannelToken;
use App\Models\MetaApp;
use App\Models\Tenant;
use App\Models\User;
use App\Models\VaultSecret;
use App\Models\WebhookAddress;
use App\Models\WhatsappConnection;
use App\Support\Audit;
use App\Support\Vault;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Support\Facades\DB;
use SensitiveParameter;

/**
 * Setting, replacing and revoking the three kinds of secret (PF-M4b FR-1412…FR-1420, specs/022 contracts/vault.md S, E). The
 * subject says the kind: an app has an app secret, an address a verify token, and a token's place an access token.
 *
 * The value goes from the form to `Vault` through here, and nowhere else. Each act is one transaction with one audit event, which
 * names the secret by its fingerprint.
 */
final class SecretService
{
    /** E1: how long the former app secret still counts for receiving. */
    public const FORMER_COUNTS_DAYS = 7;

    public function __construct(private readonly MetaQuestionService $questions) {}

    /**
     * Set a value, or replace the current one (E1, E2). `$leaked` ends the former values at once; an app secret is not replaced
     * without an answer to it (EC-6). The value already in use is refused, unless a service has said that it cannot open it
     * (A8): after a lost key the same value repairs it. Meta is asked about the new value at once (CM-M2 Q5), and says when an
     * access token ends (FR-1554).
     */
    public function set(
        User $actor,
        ?Tenant $tenant,
        MetaApp|ChannelToken $subject,
        #[SensitiveParameter] string $typed,
        ?bool $leaked = null,
    ): VaultSecret {
        $value = self::cleaned($typed);

        return ChannelRules::act(function () use ($actor, $tenant, $subject, $value, $leaked): VaultSecret {
            $this->begin($actor, $tenant, $subject);
            $former = $this->current($subject);
            if ($former !== null && $leaked === null && $subject instanceof MetaApp) {
                throw new ChannelRefused(__('Somebody has set a value in the meantime. Close this form and choose "Replace".'), 'value');
            }
            $leaked ??= false;
            $same = $former?->fingerprint === Vault::fingerprint($value);
            if ($same && ($leaked || $former->checks()->where('opens', false)->doesntExist())) {
                throw new ChannelRefused(__('This is the value already in use. Nothing was changed.'), 'value');
            }
            $secret = $this->replace($actor, $subject, $former, $value, $leaked, $same);
            $this->askAbout($actor, $subject);
            $this->record($former ? 'secret.replaced' : 'secret.set', $actor, $subject, $secret, $former
                ? ['former' => $former->fingerprint, 'leaked' => $leaked]
                : []);

            return $secret;
        });
    }

    /** S7, EC-8: a new verify token. It is returned once, for the person, and the former one stops at once. */
    public function makeVerifyToken(User $actor, ?Tenant $tenant, WebhookAddress $address): string
    {
        $token = Vault::newVerifyToken();
        ChannelRules::act(function () use ($actor, $tenant, $address, $token): void {
            $this->begin($actor, $tenant, $address);
            $former = $this->current($address);
            $secret = $this->replace($actor, $address, $former, $token);
            $this->record($former ? 'secret.replaced' : 'secret.set', $actor, $address, $secret, $former
                ? ['former' => $former->fingerprint]
                : []);
        });

        return $token;
    }

    /** E3: nothing takes its place. */
    public function revoke(User $actor, ?Tenant $tenant, MetaApp|WebhookAddress|ChannelToken $subject): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $subject): AuditEvent {
            $this->begin($actor, $tenant, $subject);
            $current = $this->current($subject) ?? throw new ChannelRefused(__('There is no value to revoke.'));
            $this->end($actor, $this->of($subject), 'revoked');

            return $this->record('secret.revoked', $actor, $subject, $current);
        });
    }

    /** E4: the former app secret stops counting now, before its 7 days. */
    public function endFormer(User $actor, ?Tenant $tenant, MetaApp $app): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $app): AuditEvent {
            $this->begin($actor, $tenant, $app);
            $former = $this->of($app)->whereNotNull('valid_until')->first();
            if ($former === null) {
                throw new ChannelRefused(__('There is no former secret any more.'));
            }
            $this->end($actor, VaultSecret::query()->whereKey($former->getKey()), 'replaced');

            return $this->record('secret.former_ended', $actor, $app, $former);
        });
    }

    /**
     * The first value of something that was made in this same act. That act has checked the person and writes the event
     * (contracts/channels-panel.md A2), so this must run inside its transaction.
     */
    public function first(
        User $actor,
        MetaApp|WebhookAddress $subject,
        #[SensitiveParameter] string $value,
    ): VaultSecret {
        return $this->replace($actor, $subject, null, $value);
    }

    /** S4. */
    public static function cleaned(#[SensitiveParameter] string $typed): string
    {
        return Vault::clean($typed)
            ?? throw new ChannelRefused(__('The value is empty, too long, or has a space inside.'), 'value');
    }

    private function begin(User $actor, ?Tenant $tenant, MetaApp|WebhookAddress|ChannelToken $subject): void
    {
        ChannelRules::requireOwner($actor, $tenant, self::ownerId($subject));
        ChannelRules::locked(self::appOf($subject));
    }

    private function replace(
        User $actor,
        MetaApp|WebhookAddress|ChannelToken $subject,
        ?VaultSecret $former,
        #[SensitiveParameter] string $value,
        bool $leaked = false,
        bool $same = false,
    ): VaultSecret {
        [$kind, $column] = self::kindOf($subject);
        Vault::requireKeys($kind);
        if ($former !== null) {
            if ($same) {
                // The value that a service cannot open, entered again: only that copy ends, and a former one keeps its days.
                $this->end($actor, VaultSecret::query()->whereKey($former->getKey()), 'replaced');
            } elseif ($kind === Vault::APP_SECRET && ! $leaked) {
                $this->end($actor, $this->of($subject)->whereNotNull('valid_until'), 'replaced');
                VaultSecret::query()->whereKey($former->getKey())
                    ->update(['valid_until' => DB::raw("now() + interval '".self::FORMER_COUNTS_DAYS." days'")]);
            } else {
                $this->end($actor, $this->of($subject), $leaked ? 'leaked' : 'replaced');
            }
        }
        $secret = new VaultSecret;
        $secret->tenant_id = self::ownerId($subject);
        $secret->kind = $kind;
        $secret->{$column} = $subject->getKey();
        $secret->fingerprint = Vault::fingerprint($value);
        $secret->set_by_user_id = $actor->getKey();
        $secret->saveOrFail();
        Vault::store($secret, $value);

        return $secret;
    }

    /** Every open connection that uses the value, of a platform app in every organisation. */
    private function askAbout(User $actor, MetaApp|ChannelToken $subject): void
    {
        $column = $subject instanceof MetaApp ? 'app_id' : 'token_id';
        foreach (WhatsappConnection::query()->where($column, $subject->getKey())->whereNull('ended_at')->orderBy('id')->get() as $connection) {
            $this->questions->add($actor, $connection);
        }
    }

    private function end(User $actor, Builder $secrets, string $reason): void
    {
        $secrets->update(['ended_at' => DB::raw('now()'), 'end_reason' => $reason, 'ended_by_user_id' => $actor->getKey()]);
    }

    /** What is not over, the former one included. */
    private function of(MetaApp|WebhookAddress|ChannelToken $subject): Builder
    {
        [$kind, $column] = self::kindOf($subject);

        return VaultSecret::query()->where('kind', $kind)->where($column, $subject->getKey())->whereNull('ended_at');
    }

    private function current(MetaApp|WebhookAddress|ChannelToken $subject): ?VaultSecret
    {
        return $this->of($subject)->whereNull('valid_until')->first();
    }

    /** @param array<string, mixed> $more */
    private function record(string $action, User $actor, MetaApp|WebhookAddress|ChannelToken $subject, VaultSecret $secret, array $more = []): AuditEvent
    {
        return Audit::record($action, self::ownerId($subject), $actor, 'user', 'vault_secret', $secret->getKey(), [
            'kind' => $secret->kind, 'app_id' => self::appOf($subject)->getKey(), 'fingerprint' => $secret->fingerprint, ...$more,
        ]);
    }

    /** @return array{0: string, 1: string} the kind of secret, and the column that points at the subject */
    private static function kindOf(MetaApp|WebhookAddress|ChannelToken $subject): array
    {
        return match (true) {
            $subject instanceof MetaApp => [Vault::APP_SECRET, 'app_id'],
            $subject instanceof WebhookAddress => [Vault::VERIFY_TOKEN, 'address_id'],
            default => [Vault::ACCESS_TOKEN, 'token_id'],
        };
    }

    private static function ownerId(MetaApp|WebhookAddress|ChannelToken $subject): ?int
    {
        return match (true) {
            $subject instanceof MetaApp => $subject->owner_tenant_id,
            $subject instanceof WebhookAddress => $subject->ownerId(),
            default => $subject->tenant_id,
        };
    }

    private static function appOf(MetaApp|WebhookAddress|ChannelToken $subject): MetaApp
    {
        return $subject instanceof MetaApp ? $subject : $subject->app;
    }
}
