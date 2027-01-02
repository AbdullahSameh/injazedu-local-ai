<?php

namespace App\Services;

use App\Models\ChannelRow;
use App\Models\Tenant;
use App\Models\User;
use App\Support\DatabaseError;
use App\Support\InboxWords;
use App\Support\Permission;
use Closure;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use PDOException;

/**
 * How every act of the inbox runs (CM-M3, specs/024 contracts/working-together.md H3, S1–S3): in one transaction, the conversation is locked,
 * the person's permissions are read again, and then whose it is. A button that is hidden is never the reason why something is safe (N5).
 */
final class InboxRules
{
    /** H3: a conversation that is theirs or nobody's, and for who may assign every one. The page draws by it, and each act asks it again under the lock. */
    public static function isTheirTurn(?int $holderId, int $personId, bool $mayAssign): bool
    {
        return $holderId === null || $holderId === $personId || $mayAssign;
    }

    /** Files M3: a marked document opens for who has its conversation, and for who holds the permission. The page draws by it, and the address asks it again. */
    public static function mayOpenMarked(User $person, ?int $holderId): bool
    {
        return $holderId === $person->getKey() || $person->can(Permission::InboxMarkedDocuments->value);
    }

    /**
     * An act in a conversation in which it is their turn.
     *
     * @template T
     *
     * @param  Closure(LockedConversation): T  $act
     * @return T
     */
    public static function act(User $actor, Tenant $tenant, int $conversationId, Permission $permission, Closure $act): mixed
    {
        return self::actInAnyones($actor, $tenant, $conversationId, $permission, function (LockedConversation $conversation) use ($tenant, $act): mixed {
            if (! $conversation->isTheirTurn()) {
                throw self::alreadyAssigned($tenant, $conversation->id);
            }

            return $act($conversation);
        });
    }

    /**
     * Without asking whose it is. Three acts need it: a mark on a document (FR-1636); a reply, because a request that comes twice gets the stored
     * reply first, and `reply_to_conversation` asks the same question after that (T2); and cancelling, where it counts whose reply it is (C1).
     *
     * @template T
     *
     * @param  Closure(LockedConversation): T  $act
     * @return T
     */
    public static function actInAnyones(User $actor, Tenant $tenant, int $conversationId, Permission $permission, Closure $act): mixed
    {
        try {
            return DB::transaction(function () use ($actor, $tenant, $conversationId, $permission, $act): mixed {
                $here = DB::table('conversations')->where('tenant_id', $tenant->getKey())->where('id', $conversationId);
                if ($here->lockForUpdate()->value('id') === null) {
                    throw InboxRefused::because('conversation_not_found');
                }
                $permissions = self::permissions($actor, $tenant, $permission);

                return $act(new LockedConversation($conversationId, self::holder($tenant, $conversationId), $actor->getKey(), $permissions));
            });
        } catch (PDOException $e) {
            throw self::refusalOf($e, $tenant, $conversationId); // Without the database's error as the previous one.
        }
    }

    /**
     * An act on the organisation's labels and quick replies.
     *
     * @template T
     *
     * @param  Closure(): T  $act
     * @return T
     */
    public static function manage(User $actor, Tenant $tenant, Closure $act): mixed
    {
        try {
            return DB::transaction(function () use ($actor, $tenant, $act): mixed {
                self::permissions($actor, $tenant, Permission::InboxManage);

                return $act();
            });
        } catch (PDOException $e) {
            throw self::refusalOf($e, $tenant);
        }
    }

    /**
     * S2: locked, and only if it is this organisation's. One of another organisation gets the same answer as one that does not exist.
     *
     * @template T of ChannelRow
     *
     * @param  class-string<T>  $model
     * @return T
     */
    public static function row(string $model, Tenant $tenant, int $id): ChannelRow
    {
        return $model::query()->where('tenant_id', $tenant->getKey())->whereKey($id)->lockForUpdate()->first()
            ?? throw InboxRefused::because('not_allowed');
    }

    /** @return list<string> all that the person holds here now, and this one among them */
    private static function permissions(User $actor, Tenant $tenant, Permission $needed): array
    {
        $held = $actor->capabilitiesNow($tenant);

        return in_array($needed->value, $held, true) ? $held : throw InboxRefused::because('not_allowed');
    }

    /** H1: the one definition. */
    private static function holder(Tenant $tenant, int $conversationId): ?int
    {
        return DB::table('conversation_holder')->where('tenant_id', $tenant->getKey())->where('conversation_id', $conversationId)->value('holder_user_id');
    }

    /** With the name of who has it now. It can have become free a moment ago, and then there is nobody to name. */
    private static function alreadyAssigned(Tenant $tenant, int $conversationId): InboxRefused
    {
        $holder = self::holder($tenant, $conversationId);

        return $holder === null ? InboxRefused::because(InboxWords::NOT_SAVED)
            : InboxRefused::because('already_assigned', ['name' => InboxWords::person($tenant, $holder)]);
    }

    /** S3: a code of ours has its sentence. Everything else is a fault, which the log gets without its text. */
    private static function refusalOf(PDOException $e, Tenant $tenant, int $conversationId = 0): InboxRefused
    {
        $rule = DatabaseError::ruleOf($e);
        if ($rule === 'already_assigned') {
            return self::alreadyAssigned($tenant, $conversationId);
        }
        if (isset(InboxWords::REFUSALS[$rule ?? ''])) {
            return InboxRefused::because($rule);
        }
        Log::error('An act in the inbox was not saved.', ['sqlstate' => (string) $e->getCode(), 'rule' => $rule]);

        return InboxRefused::because(InboxWords::NOT_SAVED);
    }
}
