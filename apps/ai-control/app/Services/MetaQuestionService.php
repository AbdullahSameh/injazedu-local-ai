<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\ChannelNumber;
use App\Models\MetaNumber;
use App\Models\MetaQuestion;
use App\Models\Tenant;
use App\Models\User;
use App\Models\WhatsappConnection;
use App\Support\Audit;
use App\Support\ChannelStatus;
use App\Support\Vault;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;
use SensitiveParameter;

/**
 * What a person wants to know from Meta, or wants Meta to do (CM-M2 FR-1501, FR-1502, FR-1507, FR-1509…FR-1511; specs/023
 * contracts/asking-meta.md Q, C, R). It only adds a row to `meta_questions`. The worker asks, and the page shows the answer.
 */
final class MetaQuestionService
{
    /** Q6. */
    public const WAIT_S = 10;

    /** R3: Meta blocks a number for 72 hours after ten tries. */
    public const MOST_TRIES = 10;

    public const TRIES_COUNT_FOR_H = 72;

    /** FR-1501: does Meta accept the token, and does it reach the account? It also reads Meta's list of numbers. */
    public function test(User $actor, Tenant $tenant, int $connectionId): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $connectionId): AuditEvent {
            $connection = ChannelRules::openConnection($actor, $tenant, $connectionId);
            $this->waitAMoment($connection, MetaQuestion::CONNECTION);
            $this->add($actor, $connection, MetaQuestion::CONNECTION);

            return $this->record('whatsapp_account.tested', $actor, $tenant, 'whatsapp_account', $connection->whatsapp_account_id,
                ['app_id' => $connection->app_id]);
        });
    }

    /** FR-1547: they are read every hour and at news, and now. */
    public function readTemplates(User $actor, Tenant $tenant, int $connectionId): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $connectionId): AuditEvent {
            $connection = ChannelRules::openConnection($actor, $tenant, $connectionId);
            $this->waitAMoment($connection, MetaQuestion::TEMPLATES);
            $this->add($actor, $connection, MetaQuestion::TEMPLATES);

            return $this->record('message_templates.asked', $actor, $tenant, 'whatsapp_account', $connection->whatsapp_account_id);
        });
    }

    /** C5: Meta does not list our app any more, and a person wants the messages again. */
    public function subscribe(User $actor, Tenant $tenant, int $connectionId): AuditEvent
    {
        return ChannelRules::act(function () use ($actor, $tenant, $connectionId): AuditEvent {
            $connection = ChannelRules::openConnection($actor, $tenant, $connectionId);
            if (! $connection->account->in_use) {
                throw new ChannelRefused(__('Connect the account and the number first.'));
            }
            $this->waitAMoment($connection, MetaQuestion::SUBSCRIBE);
            $this->add($actor, $connection, MetaQuestion::SUBSCRIBE);

            return $this->record('whatsapp_account.subscribed', $actor, $tenant, 'whatsapp_account', $connection->whatsapp_account_id);
        });
    }

    /** R1–R3: the PIN goes in sealed, for the one call that the worker makes with it. */
    public function register(User $actor, Tenant $tenant, int $numberId, #[SensitiveParameter] string $typed): AuditEvent
    {
        $pin = Vault::clean($typed);
        if ($pin === null || preg_match('/\A[0-9]{6}\z/', $pin) !== 1) {
            throw new ChannelRefused(__('The PIN has 6 digits.'), 'value');
        }

        return ChannelRules::act(function () use ($actor, $tenant, $numberId, $pin): AuditEvent {
            // The account first, as everywhere (022 A9).
            $accountId = (int) ChannelNumber::query()->where('tenant_id', $tenant->getKey())->whereKey($numberId)->value('whatsapp_account_id');
            $account = ChannelRules::account($actor, $tenant, $accountId);
            $number = ChannelRules::number($actor, $tenant, $numberId);
            $connection = ChannelRules::openOf($account)->where('for_sending', true)->first();
            if ($connection === null || ! $account->in_use || $number->confirmed_at === null || $number->status === 'disconnected') {
                throw new ChannelRefused(__('Connect the account and the number first.'));
            }
            if (MetaNumber::query()->where('tenant_id', $tenant->getKey())->where('whatsapp_account_id', $accountId)
                ->where('external_id', $number->external_id)->where('registered', true)->exists()) {
                throw new ChannelRefused(__('The number is registered.'));
            }
            $tries = self::tries($tenant->getKey(), $numberId);
            if ($tries['left'] === 0) {
                throw new ChannelRefused(__('Meta allows 10 tries in 72 hours, and they are used up. Try again :time.', [
                    'time' => ChannelStatus::time($tries['again']),
                ]));
            }
            $sealed = Vault::sealPin($pin);
            DB::insert(
                'INSERT INTO meta_questions (tenant_id, connection_id, channel_account_id, kind, asked_by_user_id, pin_key_id, sealed_pin)'
                ." VALUES (?, ?, ?, ?, ?, ?, decode(?, 'hex'))",
                [$tenant->getKey(), $connection->getKey(), $numberId, MetaQuestion::REGISTER, $actor->getKey(), $sealed['key'], $sealed['sealed']],
            );

            return $this->record('channel_number.registration_asked', $actor, $tenant, 'channel_number', $numberId);
        });
    }

    /**
     * FR-1511: a try is a question that the worker has taken, whatever became of it.
     *
     * @return array{left: int, again: ?Carbon} how many are left, and when the next one is free if none is
     */
    public static function tries(int $tenantId, int $numberId): array
    {
        $taken = MetaQuestion::query()->where('tenant_id', $tenantId)->where('channel_account_id', $numberId)
            ->where('kind', MetaQuestion::REGISTER)
            ->whereRaw('taken_at > now() - make_interval(hours => ?)', [self::TRIES_COUNT_FOR_H])
            ->orderByDesc('taken_at')->limit(self::MOST_TRIES)->get();
        $left = self::MOST_TRIES - $taken->count();

        return ['left' => $left, 'again' => $left === 0 ? $taken->last()->taken_at->addHours(self::TRIES_COUNT_FOR_H) : null];
    }

    /**
     * Q5: something that a person has changed is a reason to ask. It belongs to that act's transaction and has no entry of its
     * own in the history. If a person's question waits already, that one is enough: an answer for a former value is dropped and
     * asked again (Q3).
     */
    public function add(User $actor, WhatsappConnection $connection, string $kind = MetaQuestion::CONNECTION): void
    {
        if ($connection->token_id === null) {
            return;
        }
        DB::table('meta_questions')->insertOrIgnore([
            'tenant_id' => $connection->tenant_id, 'connection_id' => $connection->getKey(), 'kind' => $kind,
            'asked_by_user_id' => $actor->getKey(),
        ]);
    }

    /** Q6. The account is locked, so of two people who press at once the second one waits, and then reads this. */
    private function waitAMoment(WhatsappConnection $connection, string $kind): void
    {
        $busy = MetaQuestion::query()->where('tenant_id', $connection->tenant_id)->where('connection_id', $connection->getKey())
            ->where('kind', $kind)
            ->where(fn ($query) => $query->where(fn ($query) => $query->whereNull('answered_at')->whereNotNull('asked_by_user_id'))
                ->orWhereRaw('answered_at > now() - make_interval(secs => ?)', [self::WAIT_S]))
            ->exists();
        if ($busy) {
            throw new ChannelRefused(__('Wait 10 seconds before the next question.'));
        }
    }

    /** @param array<string, mixed> $metadata */
    private function record(string $action, User $actor, Tenant $tenant, string $subject, int $subjectId, array $metadata = []): AuditEvent
    {
        return Audit::record($action, $tenant->getKey(), $actor, 'user', $subject, $subjectId, $metadata);
    }
}
