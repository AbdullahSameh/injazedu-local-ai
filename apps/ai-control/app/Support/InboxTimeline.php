<?php

namespace App\Support;

use App\Models\Tenant;
use App\Models\User;
use App\Services\InboxRules;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * What stands in a conversation (CM-M3 FR-1611…FR-1614; specs/024 contracts/inbox-page.md C1…C6). The order comes from the database's view
 * `conversation_timeline`. The contents are read with one question for each kind of item, however many there are (P5). It only reads.
 */
final class InboxTimeline
{
    public const PAGE = 50;

    /** C5. The page is opened by who presses the link, and nothing of it is fetched here. */
    private const MAP = 'https://www.google.com/maps/search/?api=1&query=';

    /** Two kinds of row are no line of their own: a reaction, and what a stop of everything says besides its first word. */
    private const IS_A_LINE = "NOT (t.item = 'message' AND EXISTS (SELECT FROM messages m WHERE m.tenant_id = t.tenant_id AND m.id = t.item_id AND m.kind = 'reaction'))
        AND NOT (t.item = 'event' AND EXISTS (
            SELECT FROM conversation_events e
            WHERE e.tenant_id = t.tenant_id AND e.id = t.item_id AND e.kind = 'consent_recorded' AND e.payload->>'purpose' <> 'service' AND EXISTS (
                SELECT FROM conversation_events s
                WHERE s.tenant_id = e.tenant_id AND s.conversation_id = e.conversation_id AND s.occurred_at = e.occurred_at AND s.kind = e.kind
                    AND s.payload->>'action' = e.payload->>'action' AND s.payload->>'purpose' = 'service')))";

    /** @var list<InboxItem> the oldest first */
    public readonly array $items;

    public readonly bool $hasEarlier;

    /** The last message of the customer in this conversation that is among them: what the page says was shown (Together R1). */
    public readonly ?int $last;

    /** @var array<int, string> */
    private array $people;

    /** @var array<int, string> the messages on the page by their number, ours too, and their keys */
    private array $keys = [];

    public function __construct(private readonly Tenant $tenant, private readonly User $person, private readonly InboxCustomer $customer, int $most)
    {
        [$rows, $this->hasEarlier] = $this->order($most);
        $found = ['message' => [], 'reply' => [], 'note' => [], 'event' => []];
        foreach ($rows as $row) {
            $found[$row->item][] = $row->item_id;
        }
        $messages = $this->messages($found['message']);
        $replies = $this->replies($found['reply']);
        $notes = $this->notes($found['note']);
        $events = $this->events($found['event']);
        $answered = $this->answered([...array_column($messages, 'reply_to_message_id'), ...array_column($replies, 'reply_to_message_id')]);
        $reactions = $this->reactions(array_values(array_unique(array_column($rows, 'conversation_id'))));
        $this->people = InboxWords::people($tenant, [
            ...array_column($replies, 'author_user_id'), ...array_column($notes, 'author_user_id'), ...array_column($answered, 'author_user_id'),
            ...array_column($events, 'actor_user_id'), ...array_column($events, 'given_to'),
        ]);
        foreach ($messages as $id => $message) {
            $this->keys[$id] = "message-{$id}";
        }
        foreach ($replies as $id => $reply) {
            $this->keys[$reply->sent_as ?? 0] = "reply-{$id}";
        }
        $items = [];
        $last = [];
        foreach ($rows as $row) {
            $id = $row->item_id;
            $about = ['key' => "{$row->item}-{$id}", 'conversation' => $row->conversation_id, 'at' => Carbon::parse($row->at)->timezone($tenant->timezone)];
            $items[] = match ($row->item) {
                'message' => $this->message($about, $messages[$id], $answered, $reactions[$id] ?? null),
                'reply' => $this->reply($about, $replies[$id], $answered, $reactions[$replies[$id]->sent_as ?? 0] ?? null),
                'note' => new InboxItem(...$about, form: 'note', writer: $this->writer($notes[$id]->author_user_id), text: $notes[$id]->body ?? InboxWords::gone()),
                'event' => new InboxItem(...$about, form: 'event', word: $this->event($events[$id]), saysWhen: $events[$id]->kind === 'consent_recorded'),
            };
            if ($row->item === 'message' && $row->conversation_id === $customer->conversation && $messages[$id]->origin === 'customer') {
                $last[] = $id;
            }
        }
        $this->items = $items;
        $this->last = $last === [] ? null : max($last);
    }

    /**
     * C1: the last ones of this conversation. Only who asks for earlier ones gets those of the former conversations too.
     *
     * @return array{list<object{conversation_id: int, item: string, item_id: int, at: string}>, bool} the oldest first, and whether there are more
     */
    private function order(int $most): array
    {
        $rows = $this->latest([$this->customer->conversation], $most + 1);
        if (count($rows) > $most) {
            return [array_reverse(array_slice($rows, 0, $most)), true];
        }
        $room = $most - max(count($rows), self::PAGE);
        if ($this->customer->former === [] || $room < 1) {
            return [array_reverse($rows), $this->customer->former !== []];
        }
        $former = $this->latest($this->customer->former, $room + 1);

        return [array_reverse([...$rows, ...array_slice($former, 0, $room)]), count($former) > $room];
    }

    /** @param list<int> $conversations */
    private function latest(array $conversations, int $most): array
    {
        return DB::select('SELECT t.conversation_id, t.item, t.item_id, t.at FROM conversation_timeline t
            WHERE t.tenant_id = ? AND t.conversation_id = ANY (?::bigint[]) AND '.self::IS_A_LINE.'
            ORDER BY t.conversation_id DESC, t.at DESC, t.item DESC, t.item_id DESC LIMIT ?', [$this->tenant->getKey(), self::list($conversations), $most]);
    }

    /**
     * @param  list<int>  $ids
     * @return array<int, object>
     */
    private function messages(array $ids): array
    {
        return $this->byId($ids, 'SELECT m.id, m.origin, m.kind, m.text, m.unsupported_type, m.reply_to_message_id, file.*
            FROM messages m LEFT JOIN LATERAL (
                SELECT a.id AS attachment, a.mime_type, a.file_name, a.size_bytes, a.download_state, a.storage_key, a.sensitive_kind FROM message_attachments a
                WHERE a.tenant_id = m.tenant_id AND a.message_id = m.id ORDER BY a.id LIMIT 1
            ) file ON true
            WHERE m.tenant_id = ? AND m.id = ANY (?::bigint[])');
    }

    /**
     * @param  list<int>  $ids
     * @return array<int, object>
     */
    private function replies(array $ids): array
    {
        return $this->byId($ids, 'SELECT o.id, o.author_user_id, o.kind, o.body, o.body_purged_at, o.template_params, o.media_storage_key, o.media_mime_type,
                o.media_file_name, o.media_size_bytes,
                o.reply_to_message_id, '.ReplyResult::COLUMNS.', f.name AS template, f.components, s.id AS sent_as
            FROM outbound_messages o
            LEFT JOIN message_templates f ON f.tenant_id = o.tenant_id AND f.id = o.message_template_id
            LEFT JOIN messages s ON s.tenant_id = o.tenant_id AND s.channel_account_id = o.channel_account_id AND s.provider_message_id = o.provider_message_id
                AND s.outbound_message_id = o.id
            WHERE o.tenant_id = ? AND o.id = ANY (?::bigint[])');
    }

    /**
     * @param  list<int>  $ids
     * @return array<int, object>
     */
    private function notes(array $ids): array
    {
        return $this->byId($ids, 'SELECT n.id, n.author_user_id, n.body FROM conversation_notes n WHERE n.tenant_id = ? AND n.id = ANY (?::bigint[])');
    }

    /**
     * @param  list<int>  $ids
     * @return array<int, object>
     */
    private function events(array $ids): array
    {
        return $this->byId($ids, "SELECT e.id, e.kind, e.actor_user_id, e.occurred_at, (e.payload->>'to') AS becomes,
                CASE WHEN e.kind = 'assigned' THEN (e.payload->>'to')::bigint END AS given_to, l.name AS label,
                (e.payload->>'action') || '.' || (e.payload->>'purpose') AS consent, k.source
            FROM conversation_events e
            LEFT JOIN labels l ON l.tenant_id = e.tenant_id AND l.id = (e.payload->>'label_id')::bigint
            LEFT JOIN contact_consents k ON k.tenant_id = e.tenant_id AND k.id = (e.payload->>'consent_id')::bigint
            WHERE e.tenant_id = ? AND e.id = ANY (?::bigint[])");
    }

    /**
     * C3: the messages that are answered, of either side.
     *
     * @param  array<int|null>  $ids
     * @return array<int, object>
     */
    private function answered(array $ids): array
    {
        return $this->byId(array_values(array_unique(array_filter($ids))), 'SELECT m.id, m.origin, m.outbound_message_id, o.author_user_id,
                coalesce(o.kind, m.kind) AS kind, coalesce(o.body, m.text) AS text, coalesce(m.unsupported_type, f.name, o.media_mime_type) AS what
            FROM messages m
            LEFT JOIN outbound_messages o ON o.tenant_id = m.tenant_id AND o.id = m.outbound_message_id
            LEFT JOIN message_templates f ON f.tenant_id = o.tenant_id AND f.id = o.message_template_id
            WHERE m.tenant_id = ? AND m.id = ANY (?::bigint[])');
    }

    /**
     * The latest reaction to each message. It is stored in the conversation of its message (020 C7).
     *
     * @param  list<int>  $conversations
     * @return array<int, string> by the message
     */
    private function reactions(array $conversations): array
    {
        $rows = $conversations === [] ? [] : DB::select("SELECT DISTINCT ON (m.reply_to_message_id) m.reply_to_message_id AS id, m.text FROM messages m
            WHERE m.tenant_id = ? AND m.conversation_id = ANY (?::bigint[]) AND m.kind = 'reaction' AND m.reply_to_message_id IS NOT NULL
            ORDER BY m.reply_to_message_id, m.provider_ts DESC, m.id DESC", [$this->tenant->getKey(), self::list($conversations)]);

        return array_filter(array_map(ShownText::line(...), array_filter(array_column($rows, 'text', 'id'))));
    }

    /**
     * @param  list<int>  $ids
     * @return array<int, object>
     */
    private function byId(array $ids, string $question): array
    {
        return $ids === [] ? [] : array_column(DB::select($question, [$this->tenant->getKey(), self::list($ids)]), null, 'id');
    }

    /** @param list<int> $ids */
    private static function list(array $ids): string
    {
        return '{'.implode(',', $ids).'}';
    }

    /**
     * @param  array{key: string, conversation: int, at: Carbon}  $about
     * @param  array<int, object>  $answered
     */
    private function message(array $about, object $row, array $answered, ?string $reaction): InboxItem
    {
        $isTheirs = $row->origin === 'customer';
        $text = $row->text === null ? null : ShownText::text($row->text);

        return new InboxItem(...$about, ...$this->answer($row, $answered),
            form: $isTheirs ? 'customer' : 'reply',
            writer: $isTheirs ? AuditNames::isolated($this->customer->name).':' : __('Automatic message'),
            word: InboxWords::kind($row->kind, $text, $row->unsupported_type),
            text: match (true) {
                in_array($row->kind, ['button', 'unsupported'], true) => null,
                $row->kind === 'text' && $text === null => InboxWords::gone(),
                default => $text,
            },
            file: $row->attachment === null ? null : ItemFile::ofCustomer($this->tenant, $row,
                InboxRules::mayOpenMarked($this->person, $about['conversation'] === $this->customer->conversation ? $this->customer->holderId : null)),
            map: $row->kind === 'location' ? self::map($text ?? '') : null,
            reaction: $reaction,
        );
    }

    /**
     * @param  array{key: string, conversation: int, at: Carbon}  $about
     * @param  array<int, object>  $answered
     */
    private function reply(array $about, object $row, array $answered, ?string $reaction): InboxItem
    {
        $text = $row->kind === 'template'
            ? TemplateValues::finished(json_decode($row->components, true), json_decode($row->template_params ?? 'null', true))
            : $row->body;
        $result = ReplyResult::from($row);

        return new InboxItem(...$about, ...$this->answer($row, $answered),
            form: 'reply',
            writer: $this->writer($row->author_user_id),
            word: InboxWords::kind($row->kind, null, $row->template ?? $row->media_mime_type),
            text: $row->body_purged_at !== null ? InboxWords::gone() : ($text === null ? null : ShownText::text($text)),
            file: $row->media_storage_key === null ? null : ItemFile::ofReply($this->tenant, $row, $result->state),
            reaction: $reaction,
            state: $result->state,
            reason: $result->reason,
            since: $this->since($result->since, $about['at']),
            author: $row->author_user_id,
            isOnlyText: $row->kind === 'text' && $row->body !== null,
        );
    }

    /** FR-1628. Most come to their state in the minute in which they were written, and another day is named. */
    private function since(?Carbon $since, Carbon $written): ?string
    {
        $since = $since?->copy()->timezone($this->tenant->timezone);

        return match (true) {
            $since === null, $since->format('Y-m-d H:i') === $written->format('Y-m-d H:i') => null,
            $since->isSameDay($written) => $since->format('H:i'),
            default => InboxWords::moment($this->tenant, $since),
        };
    }

    private function writer(?int $author): string
    {
        return match ($author) {
            null => __('Automatic message'),
            $this->person->getKey() => __('You:'),
            default => $this->people[$author].':',
        };
    }

    /**
     * C3.
     *
     * @param  array<int, object>  $answered
     * @return array{answers: ?string, answersKey: ?string}
     */
    private function answer(object $row, array $answered): array
    {
        $to = $answered[$row->reply_to_message_id ?? 0] ?? null;
        if ($to === null) {
            return ['answers' => null, 'answersKey' => null];
        }
        $writer = $to->origin === 'customer' ? AuditNames::isolated($this->customer->name).':' : $this->writer($to->author_user_id);

        return ['answers' => $writer.' '.ShownText::line(InboxWords::message($to->kind, $to->text, $to->what)), 'answersKey' => $this->keys[$to->id] ?? null];
    }

    private function event(object $row): string
    {
        $name = $this->people[$row->actor_user_id ?? 0] ?? null;
        if ($row->kind === 'consent_recorded') {
            return __(InboxWords::CONSENTS[$row->consent]).' · '.InboxWords::how($this->tenant, $row->source ?? '', Carbon::parse($row->occurred_at), $name);
        }
        $kind = match (true) {
            $row->kind !== 'assigned' => $row->kind,
            $row->given_to === null => 'freed',
            $row->given_to === $row->actor_user_id => 'taken',
            default => 'given',
        };

        return __(InboxWords::EVENTS[$kind], array_filter([
            'name' => $name,
            'other' => $this->people[$row->given_to ?? 0] ?? null,
            'label' => $row->label === null ? null : AuditNames::isolated($row->label),
            'state' => $kind === 'status_changed' ? __(InboxList::STATES[$row->becomes]) : null,
        ]));
    }

    /** The worker writes the coordinates into the last line (023 Receive P3). */
    private static function map(string $text): ?string
    {
        $number = '(-?\d{1,3}(?:\.\d+)?)';
        $isPlace = preg_match("/(?:^|\n){$number}, {$number}\$/D", $text, $at) === 1 && abs((float) $at[1]) <= 90 && abs((float) $at[2]) <= 180;

        return $isPlace ? self::MAP.urlencode("{$at[1]},{$at[2]}") : null;
    }
}
