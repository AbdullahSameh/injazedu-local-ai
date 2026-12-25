<?php

namespace App\Support;

use App\Models\LabelSample;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * What a person who labels sees of one sampled burst (DE-M1a T1128, FR-1114, FR-1115; contracts/labelling.md B), and the
 * only reader of message text for the labelling screens. It reads the stored numbers of that burst, from two tables, and
 * the columns of B1 alone. No item, incident, classification, judgement, alert or stratum is within its reach.
 *
 * A person is a role and nothing more: the sender's id tells "Writer" from "Member" and does not leave this class.
 */
final class LabelBurst
{
    /**
     * @param  list<array{role: string, minutes: ?int, note: ?string, text: ?string}>  $earlier
     * @param  list<array{role: string, minutes: ?int, note: ?string, text: ?string}>  $repliedTo
     * @param  list<array{role: string, minutes: ?int, note: ?string, text: ?string}>  $messages
     */
    private function __construct(
        public readonly array $earlier,
        public readonly array $repliedTo,
        public readonly array $messages,
    ) {}

    public static function of(LabelSample $sample): self
    {
        [$earlier, $repliedTo, $burst] = [$sample->earlierIds(), $sample->repliedToIds(), $sample->messageIds()];
        $rows = DB::table('telegram_messages as m')
            ->leftJoin('telegram_users as u', 'u.id', '=', 'm.telegram_user_id')
            ->whereIn('m.id', [...$earlier, ...$repliedTo, ...$burst])
            ->get(['m.id', 'm.telegram_user_id', 'm.sent_at', 'm.original_text', 'm.media_kind', 'm.is_from_moderator', 'm.text_purged_at', 'u.is_bot'])
            ->keyBy('id');
        $first = $rows[$burst[0]];
        $shown = fn (array $ids, bool $dated): array => array_values(array_map(
            fn (int $id): array => self::message($rows[$id], $first, $dated),
            array_filter($ids, fn (int $id): bool => isset($rows[$id])),
        ));

        return new self($shown($earlier, true), $shown($repliedTo, true), $shown($burst, false));
    }

    /** @return array{role: string, minutes: ?int, note: ?string, text: ?string} */
    private static function message(object $row, object $first, bool $dated): array
    {
        return [
            'role' => match (true) {
                $row->telegram_user_id !== null && $row->telegram_user_id === $first->telegram_user_id => __('Writer'),
                $row->is_from_moderator => __('Moderator'),
                (bool) $row->is_bot => __('Bot'),
                default => __('Member'),
            },
            // B4: minutes before the burst, never a date or a clock. A reply to something written meanwhile is 0.
            'minutes' => $dated ? max(0, intdiv(Carbon::parse($first->sent_at)->getTimestamp() - Carbon::parse($row->sent_at)->getTimestamp(), 60)) : null,
            'note' => self::note($row),
            'text' => $row->original_text,
        ];
    }

    private static function note(object $row): ?string
    {
        if ($row->original_text === null && ($row->text_purged_at !== null || $row->media_kind === null)) {
            return __('Text removed');
        }

        return match ($row->media_kind) {
            null => null,
            'photo' => __('Photo (not shown)'),
            'video', 'video_note', 'animation' => __('Video (not shown)'),
            'voice' => __('Voice note (not shown)'),
            'document' => __('File (not shown)'),
            'sticker' => __('Sticker (not shown)'),
            default => __('Attachment (not shown)'),
        };
    }
}
