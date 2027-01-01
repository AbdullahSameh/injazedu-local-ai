<?php

namespace App\Support;

use App\Models\ChannelNumber;
use App\Models\InboxLabel;
use App\Models\Tenant;
use App\Models\User;
use Illuminate\Support\Carbon;
use Illuminate\Support\Collection;
use Illuminate\Support\Facades\DB;

/**
 * The list of the inbox (CM-M3 FR-1603…FR-1606; specs/024 contracts/inbox-page.md F). It only reads, and asks the same number of questions for ten
 * conversations and for a thousand (P5). Who has a conversation and since when a customer waits come from the database's views (N4).
 *
 * What is not in its lists counts as not chosen: a label or number of another organisation is as if it did not exist.
 */
final class InboxList
{
    public const PAGE = 30;

    public const TABS = ['mine' => 'Mine', 'unassigned' => 'Unassigned', 'all' => 'All'];

    public const STATES = ['open' => 'Open', 'pending' => 'Pending customer', 'resolved' => 'Resolved'];

    /** The latest message of a conversation that is not resolved is the latest one of its thread. */
    private const LATEST_FIRST = 'greatest(t.last_inbound_at, t.last_outbound_at) DESC NULLS LAST, c.id DESC';

    private const ORDER = [
        'open' => 'w.waits_since ASC NULLS LAST, '.self::LATEST_FIRST,
        'pending' => self::LATEST_FIRST,
        'resolved' => 'c.resolved_at DESC, c.id DESC',
    ];

    public readonly string $tab;

    public readonly string $state;

    public readonly ?int $label;

    public readonly ?int $number;

    /** @var Collection<int, string> the names of the labels to choose from, by their number */
    public readonly Collection $labels;

    /** @var Collection<int, ChannelNumber> the organisation's numbers, also former ones: their conversations are still here */
    public readonly Collection $numbers;

    public function __construct(
        private readonly Tenant $tenant, private readonly User $person, ?string $tab = null, ?string $state = null, ?string $label = null, ?string $number = null,
    ) {
        $first = $person->can(Permission::InboxAssign->value) ? 'all' : 'mine';
        $this->tab = isset(self::TABS[$tab ?? '']) ? $tab : $first;
        $this->state = isset(self::STATES[$state ?? '']) ? $state : 'open';
        $this->labels = InboxLabel::query()->where('tenant_id', $tenant->getKey())
            ->where(fn ($query) => $query->whereNull('archived_at')->orWhere('id', self::id($label)))
            ->orderBy('name')->orderBy('id')->pluck('name', 'id');
        $this->numbers = ChannelNumber::query()->where('tenant_id', $tenant->getKey())->orderBy('id')->get(['id', 'display_name', 'status'])->keyBy('id');
        $this->label = $this->labels->has(self::id($label) ?? 0) ? self::id($label) : null;
        $this->number = $this->numbers->has(self::id($number) ?? 0) ? self::id($number) : null;
    }

    /** A number out of an address. Whatever else stands there is none. */
    public static function id(?string $given): ?int
    {
        return preg_match('/^[1-9][0-9]{0,17}$/D', $given ?? '') === 1 ? (int) $given : null;
    }

    /** F2: with one number, nobody has to choose. */
    public function hasSeveralNumbers(): bool
    {
        return $this->numbers->count() > 1;
    }

    /** @return array<string, int> F1: for each tab, how many conversations it shows with these filters */
    public function counts(): array
    {
        [$where, $values] = $this->where();
        $counts = DB::selectOne("SELECT count(*) FILTER (WHERE h.holder_user_id = ?) AS mine, count(*) FILTER (WHERE h.holder_user_id IS NULL) AS unassigned,
            count(*) AS \"all\" {$where}", [$this->person->getKey(), ...$values]);

        return array_map(fn (string $tab): int => $counts->{$tab}, array_combine(array_keys(self::TABS), array_keys(self::TABS)));
    }

    /** @return list<InboxRow> F3 */
    public function rows(int $most): array
    {
        [$where, $values] = $this->where();
        if ($this->tab === 'mine') {
            $where .= ' AND h.holder_user_id = ?';
            $values[] = $this->person->getKey();
        }
        if ($this->tab === 'unassigned') {
            $where .= ' AND h.holder_user_id IS NULL';
        }

        return $this->read(array_column(DB::select("SELECT c.id {$where} ORDER BY ".self::ORDER[$this->state].' LIMIT ?', [...$values, $most]), 'id'));
    }

    /** One conversation of this organisation, in whatever tab and state it is. */
    public function one(?string $conversation): ?InboxRow
    {
        $id = self::id($conversation);

        return $id === null ? null : $this->read([$id])[0] ?? null;
    }

    /** F7: nobody has ever written. */
    public function isNew(): bool
    {
        return ! DB::table('conversations')->where('tenant_id', $this->tenant->getKey())->exists();
    }

    public function isConnected(): bool
    {
        return $this->numbers->contains(fn (ChannelNumber $number): bool => $number->status !== 'disconnected');
    }

    /** @return array{string, list<int|string>} the tables and the filters, without the tab */
    private function where(): array
    {
        $waiting = $this->state === 'open' ? 'LEFT JOIN conversation_waiting w ON w.tenant_id = c.tenant_id AND w.conversation_id = c.id' : '';
        $sql = "FROM conversations c
            JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
            JOIN conversation_holder h ON h.tenant_id = c.tenant_id AND h.conversation_id = c.id
            {$waiting} WHERE c.tenant_id = ? AND c.status = ?";
        $values = [$this->tenant->getKey(), $this->state];
        if ($this->label !== null) {
            $sql .= ' AND EXISTS (SELECT FROM conversation_labels x WHERE x.tenant_id = c.tenant_id AND x.conversation_id = c.id AND x.label_id = ?)';
            $values[] = $this->label;
        }
        if ($this->number !== null) {
            $sql .= ' AND t.channel_account_id = ?';
            $values[] = $this->number;
        }

        return [$sql, $values];
    }

    /**
     * @param  list<int>  $ids
     * @return list<InboxRow> in the order of the numbers
     */
    private function read(array $ids): array
    {
        $tenant = $this->tenant->getKey();
        $found = $ids === [] ? [] : DB::select("
            SELECT c.id, c.status, t.channel_account_id AS number, i.contact_id, p.display_name, phone.value AS phone, h.holder_user_id, w.waits_since,
                last.origin, last.kind, last.text, last.what, last.author, reply.send_state, reply.delivery_state, reply.waiting_rule,
                c.id IN (SELECT n.conversation_id FROM conversations_new_for(?, ?) n) AS is_new,
                (SELECT json_agg(json_build_object('name', l.name, 'color', l.color) ORDER BY l.name, l.id)
                 FROM conversation_labels x JOIN labels l ON l.tenant_id = x.tenant_id AND l.id = x.label_id
                 WHERE x.tenant_id = c.tenant_id AND x.conversation_id = c.id) AS labels
            FROM conversations c
            JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
            JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
            JOIN contacts p ON p.tenant_id = i.tenant_id AND p.id = i.contact_id
            JOIN conversation_holder h ON h.tenant_id = c.tenant_id AND h.conversation_id = c.id
            LEFT JOIN conversation_waiting w ON w.tenant_id = c.tenant_id AND w.conversation_id = c.id
            LEFT JOIN LATERAL (
                SELECT a.value FROM contact_identities a
                WHERE a.tenant_id = c.tenant_id AND a.contact_id = i.contact_id AND a.kind IN ('wa_id', 'phone') AND a.retired_at IS NULL
                ORDER BY a.last_seen_at DESC, a.id DESC LIMIT 1
            ) phone ON true
            LEFT JOIN LATERAL (
                (SELECT m.provider_ts AS at, m.origin, m.kind, left(m.text, 500) AS text, m.unsupported_type AS what, NULL::bigint AS author
                 FROM messages m
                 WHERE m.tenant_id = c.tenant_id AND m.conversation_id = c.id AND m.outbound_message_id IS NULL AND m.kind <> 'reaction'
                 ORDER BY m.provider_ts DESC, m.id DESC LIMIT 1)
                UNION ALL
                (SELECT o.created_at, o.origin, o.kind, left(o.body, 500), coalesce(f.name, o.media_mime_type), o.author_user_id
                 FROM outbound_messages o LEFT JOIN message_templates f ON f.tenant_id = o.tenant_id AND f.id = o.message_template_id
                 WHERE o.tenant_id = c.tenant_id AND o.conversation_id = c.id AND o.send_state <> 'cancelled'
                 ORDER BY o.id DESC LIMIT 1)
                ORDER BY at DESC LIMIT 1
            ) last ON true
            LEFT JOIN LATERAL (
                SELECT o.send_state, o.delivery_state, o.waiting_rule FROM outbound_messages o
                WHERE o.tenant_id = c.tenant_id AND o.conversation_id = c.id AND o.origin = 'agent' AND o.send_state <> 'cancelled'
                ORDER BY o.id DESC LIMIT 1
            ) reply ON true
            WHERE c.tenant_id = ? AND c.id = ANY (?::bigint[])", [$tenant, $this->person->getKey(), $tenant, '{'.implode(',', $ids).'}']);
        $people = InboxWords::people($this->tenant, [...array_column($found, 'holder_user_id'), ...array_column($found, 'author')]);
        $rows = [];
        foreach ($found as $row) {
            $rows[$row->id] = $this->row($row, $people);
        }

        return array_values(array_filter(array_map(fn (int $id): ?InboxRow => $rows[$id] ?? null, $ids)));
    }

    /** @param array<int, string> $people */
    private function row(object $row, array $people): InboxRow
    {
        $isResolved = $row->status === 'resolved';

        return new InboxRow(
            id: $row->id,
            name: ShownText::name($row->display_name, $row->phone, $row->contact_id),
            isNew: $row->is_new,
            writer: match (true) {
                $row->origin === null, $row->origin === 'customer' => null,
                $row->author === null => __('Automatic message').':',
                $row->author === $this->person->getKey() => __('You:'),
                default => $people[$row->author].':',
            },
            line: $row->kind === null ? '' : ShownText::line(InboxWords::message($row->kind, $row->text, $row->what)),
            isOpen: $row->status === 'open',
            waitsSince: $row->waits_since === null ? null : Carbon::parse($row->waits_since),
            holder: $isResolved ? null : ($people[$row->holder_user_id ?? 0] ?? __('Nobody')),
            labels: json_decode($row->labels ?? '[]'),
            number: $this->hasSeveralNumbers() ? $this->numbers[$row->number]->display_name : null,
            sign: self::sign($row),
        );
    }

    /** F4. A reply that is on its way needs nobody. One that a rule holds back may need somebody. */
    private static function sign(object $row): ?string
    {
        $state = $row->send_state === null ? null : ReplyResult::state($row->send_state, $row->delivery_state);

        return in_array($state, ['refused', 'unknown'], true) || ($state === 'queued' && $row->waiting_rule !== null) ? $state : null;
    }
}
