<?php

namespace App\Support;

use App\Models\ChannelNumber;
use App\Models\OutboundMessage;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * What became of a reply, in words (CM-M2 FR-1543, FR-1545; specs/023 contracts/channels-panel.md R9, W3, W4). The worker stores
 * states and codes, and this chooses their words. It holds nothing of what was written, and not to whom.
 */
final readonly class ReplyResult
{
    /** The rules of `policy_v2`, in the words that 020 approved (P1…P14). */
    public const RULES = [
        'WINDOW' => 'The 24-hour window is closed. Choose an approved template, or wait until the customer writes.',
        'TEMPLATE_VALID' => 'This template cannot be used now: it is not approved, is paused, or a value is missing.',
        'TEMPLATE_PURPOSE' => 'This template is for another purpose. Marketing templates are for marketing only.',
        'OPT_IN' => 'The customer has not agreed to receive this kind of message.',
        'OPT_OUT' => 'The customer asked not to receive this kind of message.',
        'STOPPED' => 'The customer asked us to stop. You can reply only after they write again.',
        'PAIR_RATE' => 'Sending a little later: messages to this customer are too close together.',
        'THROUGHPUT' => 'Sending a little later: the number is busy.',
        'PORTFOLIO_LIMIT' => "Today's limit for starting new conversations is almost reached. The message will be sent when there is room.",
        'QUALITY' => "Marketing messages are paused, because WhatsApp lowered this number's quality rating.",
        'AI_MODE' => 'Automatic messages are not switched on here.',
        'ACCOUNT' => 'Sending from this number is switched off or paused.',
        'META_BLOCKED' => 'WhatsApp has blocked this account or number. Nothing is sent until that ends.',
    ];

    public const STATES = [
        'queued' => 'Waiting to be sent',
        'sending' => 'Being sent',
        'sent' => 'Sent',
        'delivered' => 'Delivered',
        'read' => 'Read',
        'refused' => 'Refused',
        'unknown' => 'Not confirmed: it may have arrived. It is not sent again.',
        'cancelled' => 'Cancelled',
    ];

    public const COLORS = [
        'queued' => 'gray', 'sending' => 'gray', 'sent' => 'info', 'delivered' => 'success', 'read' => 'success', 'refused' => 'danger',
        'unknown' => 'warning', 'cancelled' => 'gray',
    ];

    /** R9: then the page looks again soon. */
    private const SOON_FOR_S = 60;

    private function __construct(
        public string $state,
        /** Why it was refused, or what it waits for. */
        public ?string $reason,
        /** @var array<string, Carbon> what has happened, and when */
        public array $times,
        public bool $isOnItsWay,
    ) {}

    public static function of(ChannelNumber $number, int $id): ?self
    {
        $reply = OutboundMessage::query()->where('tenant_id', $number->tenant_id)->where('channel_account_id', $number->getKey())
            ->find($id, ['id', 'tenant_id', 'send_state', 'delivery_state', 'error_code', 'waiting_rule', 'created_at', 'finished_at']);
        if ($reply === null) {
            return null;
        }
        $state = self::state($reply->send_state, $reply->delivery_state);

        return new self($state, self::reasonOf($reply, $state), self::timesOf($reply, $state),
            in_array($state, ['queued', 'sending', 'sent'], true) && $reply->created_at->diffInSeconds(now()) < self::SOON_FOR_S);
    }

    /** A rule's sentence. */
    public static function rule(string $code): string
    {
        return isset(self::RULES[$code]) ? __(self::RULES[$code]) : MetaWords::refused($code);
    }

    /** One of `STATES`, out of what is stored: whether WhatsApp took it, and what it said about it afterwards. */
    public static function state(string $sending, string $delivery): string
    {
        return match (true) {
            in_array($sending, ['rejected', 'blocked'], true), $delivery === 'failed' => 'refused',
            $sending !== 'accepted' => $sending,
            $delivery === 'none' => 'sent',
            default => $delivery,
        };
    }

    private static function reasonOf(OutboundMessage $reply, string $state): ?string
    {
        $code = $state === 'refused' ? $reply->error_code ?? 'other' : $reply->waiting_rule;

        return match (true) {
            $code === null => null,
            $code === 'OPT_OUT' && self::hasStopped($reply) => self::rule('STOPPED'),
            default => self::rule($code),
        };
    }

    /** P5 has two sentences: for everything, and for one kind of message. */
    private static function hasStopped(OutboundMessage $reply): bool
    {
        return (bool) DB::scalar("SELECT (facts->>'stopped')::boolean FROM policy_decisions WHERE tenant_id = ? AND outbound_message_id = ? ORDER BY id DESC LIMIT 1",
            [$reply->tenant_id, $reply->getKey()]);
    }

    /** @return array<string, Carbon> */
    private static function timesOf(OutboundMessage $reply, string $state): array
    {
        $said = DB::table('message_status_events')->where('tenant_id', $reply->tenant_id)->where('outbound_message_id', $reply->getKey())
            ->groupBy('status')->selectRaw('status, min(provider_ts) AS at')->pluck('at', 'status')->map(fn (string $at): Carbon => Carbon::parse($at))->all();
        $ours = match (true) {
            $reply->finished_at === null => [],
            $reply->send_state === 'accepted' => ['sent' => $reply->finished_at],
            default => $state === 'refused' ? ['refused' => $reply->finished_at] : [],
        };
        $times = [...$ours, ...array_diff_key($said, ['failed' => true]), ...(isset($said['failed']) ? ['refused' => $said['failed']] : [])];

        return array_filter(array_replace(array_fill_keys(array_keys(self::STATES), null), $times));
    }
}
