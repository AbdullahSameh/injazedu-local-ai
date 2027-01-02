<?php

namespace App\Services;

use App\Models\ChannelNumber;
use App\Models\MessageTemplate;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Support\Audit;
use App\Support\InboxList;
use App\Support\InboxWords;
use App\Support\Permission;
use App\Support\ReplyWay;
use Illuminate\Database\Query\Builder;
use Illuminate\Support\Arr;
use Illuminate\Support\Collection;
use Illuminate\Support\Facades\DB;

/** What somebody does in a conversation (CM-M3 FR-1617…FR-1627, FR-1630; specs/024 contracts/working-together.md T, G, Z, C). Each act runs through `InboxRules`. */
final readonly class InboxService
{
    public function __construct(private ReplyService $replies) {}

    /**
     * T2, T4: the same request is one reply, however often it comes. Whose conversation it is, the database asks after that.
     *
     * @param  string  $request  made in the browser when the text was begun
     * @param  string  $text  beside a file it is its caption, and may be empty
     * @param  int|null  $answers  the message that it answers
     * @param  string|null  $file  as `ReplyFiles::uploaded()` takes it
     */
    public function reply(User $actor, Tenant $tenant, int $conversationId, string $request, string $text, ?int $answers = null, ?string $file = null): OutboundMessage
    {
        if (mb_strlen(trim($text)) > ($file === null ? ReplyService::MOST_CHARACTERS : ReplyService::MOST_BESIDE_A_FILE)) {
            throw InboxRefused::because($file === null ? 'too_long' : 'caption_too_long');
        }
        $content = $this->contentOf($tenant, $conversationId, ['kind' => $file === null ? ReplyService::TEXT : ReplyService::FILE, 'text' => $text], $file);

        return $this->store($actor, $tenant, $conversationId, $request, $content, $answers);
    }

    /**
     * T6, T7: an approved template with all its values.
     *
     * @param  array<string, mixed>  $values  what was typed, by the names of `TemplateValues::fields()`
     * @param  string|null  $file  the picture or document at its top, if it has one
     */
    public function replyWithTemplate(User $actor, Tenant $tenant, int $conversationId, string $request, int $template, array $values, ?string $file = null): OutboundMessage
    {
        $content = $this->contentOf($tenant, $conversationId, ['kind' => ReplyService::TEMPLATE, 'template' => $template, 'values' => $values], $file);

        return $this->store($actor, $tenant, $conversationId, $request, $content);
    }

    /** Before anything is locked, because a file can be large. One whose reply is then refused is tidied after two days (Files U4). */
    private function contentOf(Tenant $tenant, int $conversationId, array $message, ?string $file): array
    {
        $number = $this->numberOf($tenant, $conversationId);
        try {
            return $this->replies->contentOf($tenant, $number, ['file' => $file === null ? null : ReplyFiles::uploaded($file)] + $message);
        } catch (ChannelRefused $e) { // Otherwise the template changed since the page offered it, or a value is missing.
            throw $e->field === 'file' ? InboxRefused::ofFile($e) : InboxRefused::because('TEMPLATE_VALID');
        }
    }

    /**
     * T7: the templates that could leave for this customer now.
     *
     * @return Collection<int, MessageTemplate>
     */
    public function templates(Tenant $tenant, int $conversationId): Collection
    {
        $way = ReplyWay::of($tenant, $conversationId) ?? throw InboxRefused::because('conversation_not_found');

        return $this->replies->templates($this->numberOf($tenant, $conversationId))
            ->filter(fn (MessageTemplate $template): bool => $way->whyNot(ReplyService::TEMPLATE, $template->purpose()) === null);
    }

    /** @param array{kind: string, purpose?: string, body?: ?string, template?: int, params?: string, file?: ?array{key: string, name: string}} $content */
    private function store(User $actor, Tenant $tenant, int $conversationId, string $request, array $content, ?int $answers = null): OutboundMessage
    {
        $reply = InboxRules::actInAnyones($actor, $tenant, $conversationId, Permission::InboxReply, function (LockedConversation $here) use ($actor, $tenant, $request, $content, $answers): OutboundMessage {
            $isStored = OutboundMessage::query()->where('tenant_id', $tenant->getKey())->where('client_request_id', $request)->exists();
            // E5: what stands in place of the field. Whose conversation it is comes before the 24 hours, and the database asks that.
            $way = $isStored ? null : ReplyWay::of($tenant, $here->id);
            $why = $here->isTheirTurn() ? $way?->whyNot($content['kind'], $content['purpose'] ?? 'service') : $way?->closed;
            if ($why !== null) {
                throw InboxRefused::because($why);
            }

            return $this->replies->reply($actor, $tenant, $here->id, $here->may(Permission::InboxAssign), $request, $content, $answers);
        });

        // The answer to the first press got lost, and something was changed before the second. What is stored is the first one.
        $isSame = [$reply->body, $reply->message_template_id, $reply->reply_to_message_id, $reply->media_storage_key, $reply->media_file_name]
            === [$content['body'] ?? null, $content['template'] ?? null, $answers, $content['file']['key'] ?? null, $content['file']['name'] ?? null]
            && array_diff_assoc(...array_map(fn (?string $params): array => Arr::dot(json_decode($params ?? '[]', true)), [$content['params'] ?? null, $reply->template_params])) === [];

        return $isSame ? $reply : throw InboxRefused::because('sent_before');
    }

    /** T1: nobody has it, or they have it already. */
    public function take(User $actor, Tenant $tenant, int $conversationId): void
    {
        InboxRules::act($actor, $tenant, $conversationId, Permission::InboxReply, fn (LockedConversation $here): array => DB::select(
            'SELECT take_conversation(?, ?, ?)', [$tenant->getKey(), $here->id, $actor->getKey()]));
    }

    /** G1, G2. @param int|null $to one of `colleagues()` as they are now, or nobody */
    public function assign(User $actor, Tenant $tenant, int $conversationId, ?int $to): void
    {
        InboxRules::act($actor, $tenant, $conversationId, Permission::InboxAssign, fn (LockedConversation $here): array => $to === null || isset($this->colleagues($tenant)[$to])
            ? DB::select('SELECT assign_conversation(?, ?, ?, ?)', [$tenant->getKey(), $here->id, $to, $actor->getKey()])
            : throw InboxRefused::because('cannot_have_it'));
    }

    /**
     * G1: who can have a conversation, which is who can reply in it. Members only: a super admin who is none is not named to the organisation.
     *
     * @return array<int, string> names by the person, in their order
     */
    public function colleagues(Tenant $tenant): array
    {
        $who = fn (string $table): Builder => DB::table($table)->where('tenant_id', $tenant->getKey())->select('user_id');

        return User::query()->whereIn('id', $who('tenant_memberships')->where('status', 'active'))
            ->whereIn('id', $who('tenant_member_capabilities')->where('capability_key', Permission::InboxReply->value))
            ->orderBy('name')->orderBy('id')->pluck('name', 'id')->all();
    }

    /** C1, C2. Whose reply it is, and whether the person may, the database asks in the same step. Here only: is it a reply of this conversation? */
    public function cancel(User $actor, Tenant $tenant, int $conversationId, int $reply): void
    {
        InboxRules::actInAnyones($actor, $tenant, $conversationId, Permission::InboxView, function (LockedConversation $here) use ($actor, $tenant, $reply): void {
            if (! OutboundMessage::query()->where('tenant_id', $tenant->getKey())->where('conversation_id', $here->id)->whereKey($reply)->exists()) {
                throw InboxRefused::because('message_not_here');
            }
            if (! DB::scalar('SELECT cancel_outbound(?, ?, ?)', [$tenant->getKey(), $reply, $actor->getKey()])) {
                throw InboxRefused::because('too_late');
            }
        });
    }

    /**
     * Files M1, M6: whoever may reply marks a customer's file, in anybody's conversation. To change a mark or take it away needs its own permission.
     *
     * @param  string|null  $kind  one of `InboxWords::MARKS`, or null: no mark
     */
    public function mark(User $actor, Tenant $tenant, int $conversationId, int $file, ?string $kind): void
    {
        InboxRules::actInAnyones($actor, $tenant, $conversationId, Permission::InboxView, function (LockedConversation $here) use ($actor, $tenant, $file, $kind): void {
            // Former conversations stand on the same page, so the file may be of another one. It is locked too: somebody may mark it from there.
            $row = DB::selectOne("SELECT a.sensitive_kind FROM message_attachments a JOIN messages m ON m.tenant_id = a.tenant_id AND m.id = a.message_id
                WHERE a.tenant_id = ? AND a.id = ? AND m.direction = 'in' FOR UPDATE OF a", [$tenant->getKey(), $file])
                ?? throw InboxRefused::because('document_not_found');
            if ($row->sensitive_kind === $kind) {
                return;
            }
            $isKnown = $kind === null || isset(InboxWords::MARKS[$kind]);
            if (! $isKnown || ! $here->may($row->sensitive_kind === null ? Permission::InboxReply : Permission::InboxMarkedDocuments)) {
                throw InboxRefused::because('not_allowed');
            }
            DB::select('SELECT mark_document(?, ?, ?, ?)', [$tenant->getKey(), $file, $kind, $actor->getKey()]);
            [$action, $about] = $kind === null ? ['document.mark_cleared', []] : ['document.marked', ['document_kind' => $kind]];
            Audit::record($action, $tenant->getKey(), $actor, 'user', 'attachment', $file, $about);
        });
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
