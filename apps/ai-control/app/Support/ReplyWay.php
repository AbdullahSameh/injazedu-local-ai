<?php

namespace App\Support;

use App\Models\Tenant;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * Whether a reply to this customer could leave now, and which (CM-M3 FR-1625…FR-1627; specs/024 contracts/inbox-page.md E5, working-together.md T7).
 * The page draws by it, and `InboxService` asks it again. A reply that passes here is asked by the sender's rules once more before it leaves
 * (`policy_v2`), and the codes are the names of those rules.
 */
final readonly class ReplyWay
{
    private function __construct(
        /** What prevents every reply, whoever has the conversation. */
        public ?string $closed,
        /** Within the 24 hours something else than a template may leave. */
        public bool $isOpen,
        /** When they end. */
        public ?Carbon $closesAt,
        private ?string $noTemplate,
        private ?string $noOffer,
    ) {}

    /** Null if this organisation has no such conversation. */
    public static function of(Tenant $tenant, int $conversation): ?self
    {
        $row = DB::selectOne("
            SELECT w.status AS organisation, a.status, a.sending_enabled, r.account_in_use, r.account_confirmed, r.number_confirmed, r.account_blocked, r.number_blocked,
                v.is_open, v.closes_at, n.quality, offers.action AS offers, everything.action AS everything,
                EXISTS (SELECT FROM messages m
                        WHERE m.tenant_id = c.tenant_id AND m.conversation_id = c.id AND m.direction = 'in' AND m.kind <> 'reaction') AS customer_wrote,
                EXISTS (SELECT FROM messages m JOIN conversations o ON o.tenant_id = m.tenant_id AND o.id = m.conversation_id
                        WHERE m.tenant_id = c.tenant_id AND o.thread_id = c.thread_id AND m.direction = 'in' AND m.kind <> 'reaction'
                            AND m.provider_ts > everything.occurred_at) AS wrote_since
            FROM conversations c
            JOIN tenants w ON w.id = c.tenant_id
            JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
            JOIN channel_thread_window v ON v.tenant_id = t.tenant_id AND v.thread_id = t.id
            JOIN channel_accounts a ON a.tenant_id = t.tenant_id AND a.id = t.channel_account_id
            JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
            LEFT JOIN channel_readiness r ON r.tenant_id = a.tenant_id AND r.channel_account_id = a.id
            LEFT JOIN meta_numbers n ON n.tenant_id = a.tenant_id AND n.whatsapp_account_id = a.whatsapp_account_id AND n.external_id = a.external_id
            LEFT JOIN LATERAL contact_consent_state(c.tenant_id, i.contact_id, a.id) offers ON offers.purpose = 'marketing'
            LEFT JOIN LATERAL contact_consent_state(c.tenant_id, i.contact_id, a.id) everything ON everything.purpose = 'service'
            WHERE c.tenant_id = ? AND c.id = ?", [$tenant->getKey(), $conversation]);
        if ($row === null) {
            return null;
        }
        $hasStopped = $row->everything === 'opt_out';

        return new self(
            closed: match (true) {
                $row->organisation !== 'active' => 'suspended',
                // After a stop only a free answer to what they wrote since may leave (020 R2). When its time is over, they have to write again.
                default => self::ofNumber($row, $row) ?? ($hasStopped && ! ($row->wrote_since && $row->is_open) ? 'STOPPED' : null),
            },
            isOpen: $row->is_open,
            closesAt: $row->closes_at === null ? null : Carbon::parse($row->closes_at),
            noTemplate: match (true) {
                $hasStopped => 'STOPPED',
                $row->is_open, $row->customer_wrote, $row->everything === 'opt_in' => null,
                default => 'OPT_IN',
            },
            noOffer: match (true) {
                $row->offers === 'opt_out' => 'OPT_OUT',
                $row->offers !== 'opt_in' => 'OPT_IN',
                default => $row->quality === 'RED' ? 'QUALITY' : null,
            },
        );
    }

    /**
     * 023 A7: why nothing can leave from a number now.
     *
     * @param  object{status: string, sending_enabled: bool}  $number
     * @param  object|null  $ready  its row of `channel_readiness`
     */
    public static function ofNumber(object $number, ?object $ready): ?string
    {
        return match (true) {
            $ready === null || $number->status !== 'active' || ! $number->sending_enabled
                || ! $ready->account_in_use || ! $ready->account_confirmed || ! $ready->number_confirmed => 'ACCOUNT',
            $ready->account_blocked || $ready->number_blocked => 'META_BLOCKED',
            default => null,
        };
    }

    /**
     * @param  string  $kind  of the reply, as it is stored
     * @param  string  $purpose  "marketing" for an offer
     */
    public function whyNot(string $kind, string $purpose = 'service'): ?string
    {
        return $this->closed ?? match (true) {
            $kind !== 'template' => $this->isOpen ? null : 'WINDOW',
            default => $this->noTemplate ?? ($purpose === 'marketing' ? $this->noOffer : null),
        };
    }
}
