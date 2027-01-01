<?php

namespace App\Services;

use App\Models\ChannelNumber;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Support\InboxList;
use App\Support\Permission;
use Illuminate\Support\Facades\DB;

/** What somebody does in a conversation (CM-M3 FR-1621…FR-1624; specs/024 contracts/working-together.md T, Z). Each act runs through `InboxRules`. */
final readonly class InboxService
{
    public function __construct(private ReplyService $replies) {}

    /**
     * T2, T4: the same request is one reply, however often it comes. Whose conversation it is, the database asks after that.
     *
     * @param  string  $request  made in the browser when the text was begun
     * @param  int|null  $answers  the message that it answers
     */
    public function reply(User $actor, Tenant $tenant, int $conversationId, string $request, string $text, ?int $answers = null): OutboundMessage
    {
        $content = $this->replies->contentOf($tenant, $this->numberOf($tenant, $conversationId), ['kind' => ReplyService::TEXT, 'text' => $text]);
        if (mb_strlen($content['body']) > ReplyService::MOST_CHARACTERS) {
            throw InboxRefused::because('too_long');
        }
        $reply = InboxRules::actInAnyones($actor, $tenant, $conversationId, Permission::InboxReply, fn (LockedConversation $here): OutboundMessage => $this->replies->reply(
            $actor, $tenant, $here->id, $here->may(Permission::InboxAssign), $request, $content, $answers,
        ));

        // The answer to the first press got lost, and the text was changed before the second. What is stored is the first one.
        return [$reply->body, $reply->reply_to_message_id] === [$content['body'], $answers] ? $reply : throw InboxRefused::because('sent_before');
    }

    /**
     * Z1, Z2.
     *
     * @param  int|null  $drawn  the last message of the customer that the page has drawn. Nobody resolves what they could not see.
     */
    public function setState(User $actor, Tenant $tenant, int $conversationId, string $state, ?int $drawn): void
    {
        InboxRules::act($actor, $tenant, $conversationId, Permission::InboxReply, fn (LockedConversation $here): array => isset(InboxList::STATES[$state])
            ? DB::select('SELECT set_conversation_status(?, ?, ?, ?, ?)', [$tenant->getKey(), $here->id, $state, $actor->getKey(), $drawn])
            : throw InboxRefused::because('not_allowed'));
    }

    /** T5: the conversation of the same customer that is not resolved. There is at most one. */
    public function openOneOf(Tenant $tenant, int $conversationId): ?int
    {
        $thread = DB::table('conversations')->where('tenant_id', $tenant->getKey())->where('id', $conversationId)->value('thread_id');

        return DB::table('conversations')->where('tenant_id', $tenant->getKey())->where('thread_id', $thread)->where('status', '<>', 'resolved')->value('id');
    }

    private function numberOf(Tenant $tenant, int $conversationId): ChannelNumber
    {
        $thread = DB::table('conversations')->where('tenant_id', $tenant->getKey())->where('id', $conversationId)->select('thread_id');
        $number = DB::table('channel_threads')->where('tenant_id', $tenant->getKey())->whereIn('id', $thread)->select('channel_account_id');

        return ChannelNumber::query()->where('tenant_id', $tenant->getKey())->whereIn('id', $number)->first() ?? throw InboxRefused::because('conversation_not_found');
    }
}
