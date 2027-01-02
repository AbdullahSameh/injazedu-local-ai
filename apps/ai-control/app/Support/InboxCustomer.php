<?php

namespace App\Support;

use App\Models\Tenant;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * Whose conversation it is, and what the page says above and beside it (CM-M3 FR-1615, FR-1643; specs/024 contracts/inbox-page.md C8, K). It only reads.
 * A contact belongs to one number of the organisation. What somebody stopped belongs to the person, and comes from 023's one definition.
 */
final readonly class InboxCustomer
{
    private function __construct(
        public int $conversation,
        public string $name,
        /** As WhatsApp gave it, with its `+`. */
        public ?string $phone,
        /** The organisation's number that they wrote to. */
        public string $number,
        public Carbon $since,
        /** One of `InboxList::STATES`. */
        public string $state,
        /** Who resolved it and when, for a resolved one. */
        public ?string $resolved,
        /** Who has it, or "Nobody". A resolved one has nobody, and says nothing. */
        public ?string $holder,
        public ?int $holderId,
        /** @var list<object{name: string, color: string}> */
        public array $labels,
        /** @var list<array{what: string, how: string}> */
        public array $stops,
        /** @var list<int> the conversations before this one, the latest first */
        public array $former,
        /** EC-12: the latest conversation of another customer who had the same phone number. */
        public ?int $twin,
        public ?string $twinName,
    ) {}

    /** Null if this organisation has no such conversation. */
    public static function of(Tenant $tenant, int $conversation): ?self
    {
        $row = DB::selectOne("
            SELECT c.id, c.status, c.resolved_at, t.channel_account_id AS channel, a.display_name AS number, i.contact_id, p.display_name, p.created_at, phone.value AS phone,
                h.holder_user_id AS holder, twin.conversation AS twin, twin.contact_id AS twin_contact, twin.display_name AS twin_name,
                (SELECT e.actor_user_id FROM conversation_events e
                 WHERE e.tenant_id = c.tenant_id AND e.conversation_id = c.id AND e.kind = 'status_changed' AND e.payload->>'to' = 'resolved'
                 ORDER BY e.occurred_at DESC, e.id DESC LIMIT 1) AS resolver,
                (SELECT json_agg(json_build_object('name', l.name, 'color', l.color) ORDER BY l.name, l.id)
                 FROM conversation_labels x JOIN labels l ON l.tenant_id = x.tenant_id AND l.id = x.label_id
                 WHERE x.tenant_id = c.tenant_id AND x.conversation_id = c.id) AS labels,
                (SELECT json_agg(o.id ORDER BY o.id DESC)
                 FROM contact_identities f
                 JOIN channel_threads b ON b.tenant_id = f.tenant_id AND b.contact_identity_id = f.id AND b.channel_account_id = t.channel_account_id
                 JOIN conversations o ON o.tenant_id = b.tenant_id AND o.thread_id = b.id AND o.id < c.id
                 WHERE f.tenant_id = c.tenant_id AND f.contact_id = i.contact_id) AS former
            FROM conversations c
            JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
            JOIN channel_accounts a ON a.tenant_id = t.tenant_id AND a.id = t.channel_account_id
            JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
            JOIN contacts p ON p.tenant_id = i.tenant_id AND p.id = i.contact_id
            JOIN conversation_holder h ON h.tenant_id = c.tenant_id AND h.conversation_id = c.id
            LEFT JOIN LATERAL (
                SELECT n.value FROM contact_identities n
                WHERE n.tenant_id = c.tenant_id AND n.contact_id = i.contact_id AND n.kind IN ('wa_id', 'phone') AND n.retired_at IS NULL
                ORDER BY n.last_seen_at DESC, n.id DESC LIMIT 1
            ) phone ON true
            LEFT JOIN LATERAL (
                -- On one number of ours only one of them can have it now. On two numbers it is one person, who is a contact of each.
                SELECT o.id AS conversation, q.id AS contact_id, q.display_name
                FROM contact_identities mine
                JOIN contact_identities theirs ON theirs.tenant_id = mine.tenant_id AND theirs.value_hash = mine.value_hash
                    AND theirs.channel_account_id = mine.channel_account_id AND theirs.kind IN ('wa_id', 'phone') AND theirs.contact_id <> mine.contact_id
                JOIN contacts q ON q.tenant_id = theirs.tenant_id AND q.id = theirs.contact_id
                JOIN contact_identities g ON g.tenant_id = q.tenant_id AND g.contact_id = q.id
                JOIN channel_threads b ON b.tenant_id = g.tenant_id AND b.contact_identity_id = g.id
                JOIN conversations o ON o.tenant_id = b.tenant_id AND o.thread_id = b.id
                WHERE mine.tenant_id = c.tenant_id AND mine.contact_id = i.contact_id AND mine.kind IN ('wa_id', 'phone')
                ORDER BY o.id DESC LIMIT 1
            ) twin ON true
            WHERE c.tenant_id = ? AND c.id = ?", [$tenant->getKey(), $conversation]);
        if ($row === null) {
            return null;
        }
        $stops = self::stopsOf($tenant, $row->contact_id, $row->channel);
        $people = InboxWords::people($tenant, [$row->holder, $row->resolver, ...array_column($stops, 'recorded_by_user_id')]);
        $isResolved = $row->status === 'resolved';

        return new self(
            conversation: $row->id,
            name: ShownText::name($row->display_name, $row->phone, $row->contact_id),
            phone: $row->phone === null ? null : ShownText::phone($row->phone),
            number: $row->number,
            since: Carbon::parse($row->created_at),
            state: $row->status,
            resolved: ! $isResolved || $row->resolver === null ? null
                : __('Resolved by :name, :date', ['name' => $people[$row->resolver], 'date' => InboxWords::moment($tenant, Carbon::parse($row->resolved_at))]),
            holder: $isResolved ? null : ($people[$row->holder ?? 0] ?? __('Nobody')),
            holderId: $row->holder,
            labels: json_decode($row->labels ?? '[]'),
            stops: array_map(fn (object $stop): array => [
                'what' => __(InboxWords::CONSENTS["opt_out.{$stop->purpose}"]),
                'how' => InboxWords::how($tenant, $stop->source, Carbon::parse($stop->occurred_at), $people[$stop->recorded_by_user_id ?? 0] ?? null),
            ], $stops),
            former: json_decode($row->former ?? '[]'),
            twin: $row->twin,
            twinName: $row->twin === null ? null : ShownText::name($row->twin_name, null, $row->twin_contact),
        );
    }

    /**
     * Together O1: what counts is the state. Its history says who said it, and how. A stop of everything has the stop of offers in it.
     *
     * @return list<object{purpose: string, occurred_at: string, source: string, recorded_by_user_id: int|null}>
     */
    private static function stopsOf(Tenant $tenant, int $contact, int $channel): array
    {
        $stops = DB::select("
            SELECT DISTINCT ON (s.purpose) s.purpose, s.occurred_at, h.source, h.recorded_by_user_id
            FROM contact_consent_state(?, ?, ?) s
            JOIN contact_consent_history(?, ?, ?) h ON h.purpose = s.purpose AND h.action = s.action AND h.occurred_at = s.occurred_at
            WHERE s.action = 'opt_out' AND s.purpose IN ('service', 'marketing')
            ORDER BY s.purpose DESC, h.id DESC", [$tenant->getKey(), $contact, $channel, $tenant->getKey(), $contact, $channel]);

        return array_slice($stops, 0, 1);
    }
}
